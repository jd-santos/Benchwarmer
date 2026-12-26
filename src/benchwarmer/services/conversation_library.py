"""Read normalized conversations for browsing and keyword search.

Every read uses retained normalized revisions. Nothing here derives titles,
summaries, or other generated content; absent source facts stay absent.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import datetime as dt
from typing import Any, Literal, cast

from sqlalchemy import String, cast as sql_cast, func, select, text as sql_text
from sqlalchemy.orm import Session

from benchwarmer.models.source import ConversationRevision, Source
from benchwarmer.search_index import searchable_fields, title_text
from benchwarmer.topics import TopicSuggestion, suggest_topics

MAX_MATCHES_PER_CONVERSATION = 3
SNIPPET_RADIUS = 60
PREVIEW_LENGTH = 160

ConversationSort = Literal[
    "activity_desc", "activity_asc", "messages_desc", "messages_asc"
]
ConversationGroup = Literal["none", "source"]


class ConversationNotFound(LookupError):
    """Raised when a conversation or a requested revision does not exist."""


@dataclass(frozen=True)
class SourceRef:
    """The configured source that captured a conversation."""

    id: str
    kind: str
    display_name: str


@dataclass(frozen=True)
class SearchHit:
    """One keyword match anchored to its source event and block."""

    event_id: str | None
    block_id: str | None
    field: str
    snippet: str


@dataclass(frozen=True)
class ConversationSummary:
    """List-level facts about the latest retained revision of a conversation."""

    id: str
    source: SourceRef
    native_id: str
    revision: str
    captured_at: dt.datetime
    title: str | None
    preview: str | None
    started_at: dt.datetime | None
    last_activity_at: dt.datetime | None
    event_count: int
    message_count: int
    observed_user_turn_count: int
    branch_count: int
    relationship_counts: dict[str, int]
    coverage: dict[str, str]
    match_count: int
    matches: tuple[SearchHit, ...]
    topic_suggestions: tuple[TopicSuggestion, ...] | None = None


@dataclass(frozen=True)
class ConversationPage:
    """One bounded page of conversation summaries."""

    items: tuple[ConversationSummary, ...]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class Branch:
    """One root-to-leaf path through a conversation's event tree.

    ``is_original`` marks the path that follows the earliest-captured child at
    every fork. ``divergent_event_id`` is the first event after the last fork.
    ``models`` lists models the source recorded for events on this path; it is
    empty when the source captured none. Every path here is captured history;
    Benchwarmer trials will be recorded separately.
    """

    id: str
    leaf_event_id: str
    event_ids: tuple[str, ...]
    fork_event_id: str | None
    divergent_event_id: str | None
    is_original: bool
    models: tuple[str, ...]


@dataclass(frozen=True)
class RevisionRef:
    """One retained normalized revision of a conversation."""

    revision: str
    captured_at: dt.datetime


@dataclass(frozen=True)
class ResolvedRelationship:
    """A captured relationship and the library conversation it names, if any."""

    kind: str
    target_source_kind: str
    target_source_scope_id: str
    target_native_id: str
    target_conversation_id: str | None
    extensions: dict[str, Any]


@dataclass(frozen=True)
class IncomingRelationship:
    """Another conversation whose captured relationship names this one."""

    kind: str
    conversation_id: str


@dataclass(frozen=True)
class ConversationDetail:
    """A full normalized revision with derived navigation structure."""

    summary: ConversationSummary
    is_latest: bool
    revisions: tuple[RevisionRef, ...]
    events: tuple[dict[str, Any], ...]
    artifacts: tuple[dict[str, Any], ...]
    metadata: tuple[dict[str, Any], ...]
    relationships: tuple[ResolvedRelationship, ...]
    referenced_by: tuple[IncomingRelationship, ...]
    branches: tuple[Branch, ...]


def _latest_revisions(
    session: Session,
    *,
    needle: str | None = None,
    source_id: str | None = None,
    source_kind: str | None = None,
) -> list[tuple[ConversationRevision, Source]]:
    ranked = select(
        ConversationRevision.id,
        func.row_number()
        .over(
            partition_by=(
                ConversationRevision.source_id,
                ConversationRevision.native_id,
            ),
            order_by=(
                ConversationRevision.captured_at.desc(),
                ConversationRevision.created_at.desc(),
                ConversationRevision.id.desc(),
            ),
        )
        .label("rank"),
    ).subquery()
    statement = (
        select(ConversationRevision, Source)
        .join(ranked, ranked.c.id == ConversationRevision.id)
        .join(Source, Source.id == ConversationRevision.source_id)
        .where(ranked.c.rank == 1)
    )
    if source_id is not None:
        statement = statement.where(Source.id == source_id)
    if source_kind is not None:
        statement = statement.where(Source.kind == source_kind)
    if needle is not None:
        # MATCH cannot represent NUL; index a required segment and verify the full
        # literal below. Strings shorter than three code points have no trigram.
        segment = max(needle.split("\0"), key=len)
        if len(segment) >= 3:
            statement = statement.where(
                sql_text("""
                    conversation_revisions.id IN (
                        SELECT revision_id FROM conversation_search
                        JOIN conversation_search_keys ON search_id = conversation_search.rowid
                        WHERE conversation_search MATCH :phrase
                    )
                """).bindparams(phrase='"' + segment.replace('"', '""') + '"')
            )
    rows = session.execute(statement).all()
    return [(row[0], row[1]) for row in rows]


def _events(document: dict[str, Any]) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], document["events"])


def _preview(events: list[dict[str, Any]]) -> str | None:
    for event in events:
        if event["kind"] != "message" or event["role"] != "user":
            continue
        for block in event["content"]:
            if block["kind"] == "text" and isinstance(block["text"], str):
                text = " ".join(block["text"].split())
                if text:
                    return text[:PREVIEW_LENGTH]
    return None


def _event_models(document: dict[str, Any] | None) -> dict[str, str]:
    """Map native event ids to models recorded in imported usage observations."""
    models: dict[str, str] = {}
    if document is None:
        return models
    for entry in document["metadata"]:
        if entry["name"] != "usage_observations" or not isinstance(
            entry["value"], list
        ):
            continue
        for observation in entry["value"]:
            if not isinstance(observation, dict):
                continue
            native_id, model = observation.get("entry_id"), observation.get("model")
            if isinstance(native_id, str) and isinstance(model, str) and model:
                models[native_id] = model
    return models


def _branches(
    events: list[dict[str, Any]], document: dict[str, Any] | None = None
) -> tuple[Branch, ...]:
    """Return root-to-leaf paths in leaf order; validation guarantees a forest."""
    by_id = {event["id"]: event for event in events}
    children: dict[str, list[dict[str, Any]]] = {event["id"]: [] for event in events}
    for event in events:
        if event["parent_id"] is not None:
            children[event["parent_id"]].append(event)
    first_child = {
        parent: min(items, key=lambda item: item["ordinal"])["id"]
        for parent, items in children.items()
        if items
    }
    event_models = _event_models(document)
    branches: list[Branch] = []
    for event in events:
        if children[event["id"]]:
            continue
        path: list[str] = []
        fork: str | None = None
        divergent: str | None = None
        original = True
        current: dict[str, Any] | None = event
        while current is not None:
            path.append(current["id"])
            parent_id = current["parent_id"]
            if parent_id is not None and len(children[parent_id]) > 1:
                if fork is None:
                    fork, divergent = parent_id, current["id"]
                if first_child[parent_id] != current["id"]:
                    original = False
            current = by_id[parent_id] if parent_id is not None else None
        path.reverse()
        models = tuple(
            dict.fromkeys(
                event_models[by_id[item]["native_id"]]
                for item in path
                if by_id[item]["native_id"] in event_models
            )
        )
        branches.append(
            Branch(
                id=event["id"],
                leaf_event_id=event["id"],
                event_ids=tuple(path),
                fork_event_id=fork,
                divergent_event_id=divergent,
                is_original=original,
                models=models,
            )
        )
    return tuple(branches)


def _parse_timestamp(value: str) -> dt.datetime:
    # The conversation contract guarantees timezone-qualified ISO timestamps.
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(dt.UTC)


def _snippet(text: str, start: int, length: int) -> str:
    left = max(0, start - SNIPPET_RADIUS)
    right = min(len(text), start + length + SNIPPET_RADIUS)
    snippet = " ".join(text[left:right].split())
    if left > 0:
        snippet = "…" + snippet
    if right < len(text):
        snippet = snippet + "…"
    return snippet


def _search(
    document: dict[str, Any], title: str | None, needle: str
) -> tuple[int, tuple[SearchHit, ...]]:
    count = 0
    hits: list[SearchHit] = []

    def scan(text: str, field: str, event_id: str | None, block_id: str | None) -> None:
        nonlocal count
        folded = text.casefold()
        position = folded.find(needle)
        while position != -1:
            count += 1
            if len(hits) < MAX_MATCHES_PER_CONVERSATION:
                hits.append(
                    SearchHit(
                        event_id=event_id,
                        block_id=block_id,
                        field=field,
                        snippet=_snippet(text, position, len(needle)),
                    )
                )
            position = folded.find(needle, position + len(needle))

    for field in searchable_fields(document, title):
        scan(*field)
    return count, tuple(hits)


def _summary(
    revision: ConversationRevision,
    source: Source,
    *,
    needle: str | None = None,
) -> ConversationSummary | None:
    document = revision.document
    events = _events(document)
    title = title_text(document)
    match_count, matches = (
        _search(document, title, needle) if needle is not None else (0, ())
    )
    # Index candidates can include matches that span two indexed fields.
    if needle is not None and match_count == 0:
        return None
    timestamps = sorted(
        _parse_timestamp(event["occurred_at"])
        for event in events
        if event["occurred_at"] is not None
    )
    relationship_counts: dict[str, int] = {}
    for relationship in document["relationships"]:
        kind = relationship["kind"]
        relationship_counts[kind] = relationship_counts.get(kind, 0) + 1
    return ConversationSummary(
        id=document["id"],
        source=SourceRef(
            id=source.id, kind=source.kind, display_name=source.display_name
        ),
        native_id=revision.native_id,
        revision=revision.revision,
        captured_at=revision.captured_at,
        title=title,
        preview=_preview(events),
        started_at=timestamps[0] if timestamps else None,
        last_activity_at=timestamps[-1] if timestamps else None,
        event_count=len(events),
        message_count=sum(1 for event in events if event["kind"] == "message"),
        observed_user_turn_count=sum(
            1
            for event in events
            if event["kind"] == "message" and event["role"] == "user"
        ),
        branch_count=len(_branches(events)),
        relationship_counts=relationship_counts,
        coverage=dict(document["coverage"]),
        match_count=match_count,
        matches=matches,
    )


def _activity_key(summary: ConversationSummary) -> tuple[bool, dt.datetime, str]:
    # Unknown activity sorts after known activity rather than borrowing the
    # capture time, which would misstate when the work happened.
    known = summary.last_activity_at is not None
    return (known, summary.last_activity_at or summary.captured_at, summary.id)


def _order_summaries(
    summaries: list[ConversationSummary],
    sort: ConversationSort,
    group: ConversationGroup,
) -> None:
    # Default activity order also breaks ties for other sorts. Stable passes
    # preserve it for missing dates and keep each source together across pages.
    summaries.sort(key=_activity_key, reverse=True)
    if sort == "activity_asc":
        summaries.sort(
            key=lambda item: (item.last_activity_at is None, item.last_activity_at)
        )
    elif sort in ("messages_desc", "messages_asc"):
        summaries.sort(
            key=lambda item: item.message_count, reverse=sort == "messages_desc"
        )
    if group == "source":
        summaries.sort(
            key=lambda item: (item.source.display_name.casefold(), item.source.id)
        )


def _topic_suggestions(
    document: dict[str, Any], title: str | None
) -> tuple[TopicSuggestion, ...]:
    return suggest_topics(
        title,
        (
            (event["id"], block["id"], block["text"])
            for event in _events(document)
            if event["kind"] == "message" and event["role"] == "user"
            for block in event["content"]
            if block["kind"] == "text" and isinstance(block["text"], str)
        ),
    )


def list_conversations(
    session: Session,
    *,
    query: str | None = None,
    source_id: str | None = None,
    source_kind: str | None = None,
    active_since: dt.date | None = None,
    sort: ConversationSort = "activity_desc",
    group: ConversationGroup = "none",
    include_topics: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ConversationPage:
    """Filter and order all matching latest revisions before taking a page."""
    needle = query.strip().casefold() if query is not None else None
    if needle == "":
        needle = None
    summaries: list[ConversationSummary] = []
    topic_inputs: dict[str, dict[str, Any]] = {}
    for revision, source in _latest_revisions(
        session, needle=needle, source_id=source_id, source_kind=source_kind
    ):
        summary = _summary(revision, source, needle=needle)
        if summary is None:
            continue
        if active_since is not None and (
            summary.last_activity_at is None
            or summary.last_activity_at.date() < active_since
        ):
            continue
        summaries.append(summary)
        if include_topics:
            topic_inputs[summary.id] = revision.document

    _order_summaries(summaries, sort, group)
    items = summaries[offset : offset + limit]
    if include_topics:
        items = [
            replace(
                item,
                topic_suggestions=_topic_suggestions(topic_inputs[item.id], item.title),
            )
            for item in items
        ]
    return ConversationPage(
        items=tuple(items),
        total=len(summaries),
        limit=limit,
        offset=offset,
    )


def _conversation_ids_by_target(
    session: Session, targets: set[tuple[str, str, str]]
) -> dict[tuple[str, str, str], str]:
    resolved: dict[tuple[str, str, str], str] = {}
    for kind, scope_id, native_id in targets:
        row = session.execute(
            select(ConversationRevision.document)
            .join(Source, Source.id == ConversationRevision.source_id)
            .where(
                Source.kind == kind,
                Source.scope_id == scope_id,
                ConversationRevision.native_id == native_id,
            )
            .limit(1)
        ).first()
        if row is not None:
            resolved[(kind, scope_id, native_id)] = row[0]["id"]
    return resolved


def _referenced_by(
    session: Session, source: Source, native_id: str
) -> tuple[IncomingRelationship, ...]:
    """Find latest revisions whose relationships name this conversation."""
    # The text prefilter only narrows candidates; matches are confirmed below.
    needle = f'"{native_id}"'
    candidates = session.execute(
        select(ConversationRevision.id).where(
            sql_cast(ConversationRevision.document, String).contains(needle)
        )
    ).all()
    candidate_ids = {row[0] for row in candidates}
    incoming: list[IncomingRelationship] = []
    for revision, _ in _latest_revisions(session):
        if revision.id not in candidate_ids:
            continue
        for relationship in revision.document["relationships"]:
            if (
                relationship["target_source_kind"] == source.kind
                and relationship["target_source_scope_id"] == source.scope_id
                and relationship["target_native_id"] == native_id
            ):
                incoming.append(
                    IncomingRelationship(
                        kind=relationship["kind"],
                        conversation_id=revision.document["id"],
                    )
                )
    incoming.sort(key=lambda item: (item.kind, item.conversation_id))
    return tuple(incoming)


def get_conversation(
    session: Session, conversation_id: str, *, revision: str | None = None
) -> ConversationDetail:
    """Return the latest or a requested revision of one conversation."""
    latest = {row[0].document["id"]: row for row in _latest_revisions(session)}.get(
        conversation_id
    )
    if latest is None:
        raise ConversationNotFound(conversation_id)
    latest_revision, source = latest
    history = session.execute(
        select(ConversationRevision)
        .where(
            ConversationRevision.source_id == latest_revision.source_id,
            ConversationRevision.native_id == latest_revision.native_id,
        )
        .order_by(
            ConversationRevision.captured_at.desc(),
            ConversationRevision.created_at.desc(),
            ConversationRevision.id.desc(),
        )
    ).scalars()
    history_rows = list(history)
    selected = latest_revision
    if revision is not None:
        matching = [row for row in history_rows if row.revision == revision]
        if not matching:
            raise ConversationNotFound(conversation_id)
        selected = matching[0]

    document = selected.document
    events = _events(document)
    relationships = document["relationships"]
    targets = {
        (
            item["target_source_kind"],
            item["target_source_scope_id"],
            item["target_native_id"],
        )
        for item in relationships
    }
    resolved = _conversation_ids_by_target(session, targets)
    summary = _summary(selected, source)
    assert summary is not None  # No search predicate on detail reads.
    return ConversationDetail(
        summary=summary,
        is_latest=selected.id == latest_revision.id,
        revisions=tuple(
            RevisionRef(revision=row.revision, captured_at=row.captured_at)
            for row in history_rows
        ),
        events=tuple(events),
        artifacts=tuple(document["artifacts"]),
        metadata=tuple(document["metadata"]),
        relationships=tuple(
            ResolvedRelationship(
                kind=item["kind"],
                target_source_kind=item["target_source_kind"],
                target_source_scope_id=item["target_source_scope_id"],
                target_native_id=item["target_native_id"],
                target_conversation_id=resolved.get(
                    (
                        item["target_source_kind"],
                        item["target_source_scope_id"],
                        item["target_native_id"],
                    )
                ),
                extensions=item["extensions"],
            )
            for item in relationships
        ),
        referenced_by=_referenced_by(session, source, latest_revision.native_id),
        branches=_branches(events, document),
    )

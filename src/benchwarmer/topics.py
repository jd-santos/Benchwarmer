"""Suggest specific topics from literal aliases, without model calls or writes."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import re
from typing import Literal
import unicodedata


@dataclass(frozen=True)
class TopicRule:
    id: str
    label: str
    aliases: tuple[str, ...]


# Keep IDs stable as labels and aliases evolve. These are topics, not areas,
# work types, or project memberships. Bump the version when the rules change.
TOPIC_RULES_VERSION = 1
TOPIC_RULES = (
    TopicRule(
        "warhammer-40k",
        "Warhammer 40K",
        ("Warhammer 40K", "Warhammer 40000", "Warhammer 40,000", "WH40K"),
    ),
    TopicRule("basketball", "Basketball", ("basketball", "NBA", "WNBA")),
    TopicRule("elden-ring", "Elden Ring", ("Elden Ring", "Shadow of the Erdtree")),
    TopicRule(
        "obsidian", "Obsidian", ("Obsidian vault", "Obsidian notes", "Obsidian.md")
    ),
)


@dataclass(frozen=True)
class TopicSuggestion:
    topic_id: str
    label: str
    rules_version: int
    matched_alias: str
    field: Literal["title", "user_text"]
    event_id: str | None
    block_id: str | None


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def _compile(alias: str) -> re.Pattern[str]:
    words = _normalize(alias).split()
    return re.compile(r"(?<!\w)" + r"[\s\-]+".join(map(re.escape, words)) + r"(?!\w)")


_COMPILED = tuple(
    (rule, tuple((alias, _compile(alias)) for alias in rule.aliases))
    for rule in TOPIC_RULES
)


def suggest_topics(
    title: str | None,
    user_blocks: Iterable[tuple[str, str, str]],
) -> tuple[TopicSuggestion, ...]:
    """Return one evidence anchor per topic, preferring titles over user text."""
    pending = list(_COMPILED)
    suggestions: list[TopicSuggestion] = []

    def scan(text: str, event_id: str | None, block_id: str | None) -> None:
        normalized = _normalize(text)
        for rule, aliases in pending.copy():
            for alias, pattern in aliases:
                if pattern.search(normalized):
                    suggestions.append(
                        TopicSuggestion(
                            topic_id=rule.id,
                            label=rule.label,
                            rules_version=TOPIC_RULES_VERSION,
                            matched_alias=alias,
                            field="title" if event_id is None else "user_text",
                            event_id=event_id,
                            block_id=block_id,
                        )
                    )
                    pending.remove((rule, aliases))
                    break

    if title is not None:
        scan(title, None, None)
    for event_id, block_id, text in user_blocks:
        if not pending:
            break
        scan(text, event_id, block_id)
    return tuple(suggestions)

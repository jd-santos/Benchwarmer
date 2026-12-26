"""Versioned SQLite search projection for normalized revision documents."""

from collections.abc import Iterator
import json
from typing import Any

SEARCHABLE_BLOCK_KINDS = frozenset({"text", "reasoning", "tool_call", "tool_result"})


def title_text(document: dict[str, Any]) -> str | None:
    for entry in document["metadata"]:
        if entry["name"] == "title" and isinstance(entry["value"], str):
            value = entry["value"].strip()
            if value:
                return value
    return None


def searchable_fields(
    document: dict[str, Any], title: str | None
) -> Iterator[tuple[str, str, str | None, str | None]]:
    if title is not None:
        yield title, "title", None, None
    for event in document["events"]:
        for block in event["content"]:
            if block["kind"] in SEARCHABLE_BLOCK_KINDS and isinstance(
                block["text"], str
            ):
                yield block["text"], block["kind"], event["id"], block["id"]


def search_index_body_v1(serialized: str) -> str:
    """Fold the fields indexed by migration 0010. Supersede with a new migration."""
    try:
        document = json.loads(serialized)
    except json.JSONDecodeError as error:
        raise ValueError("cannot index an invalid revision document") from error
    return "\n".join(
        text.casefold()
        for text, *_ in searchable_fields(document, title_text(document))
    )

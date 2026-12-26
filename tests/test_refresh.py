"""Exercise host-local refresh as an operator would run it."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select

from benchwarmer.adapters.file_conversations import FileConversationError
from benchwarmer.adapters.pi import reader as pi_reader
from benchwarmer.api.app import create_app
from benchwarmer.config import BenchwarmerSettings
from benchwarmer.db import create_engine, create_session_factory
from benchwarmer.models import ConversationRevision, NativeSession, Source

_REPO = Path(__file__).resolve().parents[1]


def test_refresh_reprocesses_unchanged_pi_bytes_with_native_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "private"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=_REPO,
        env=os.environ | {"BENCHWARMER_DATA_ROOT": str(root)},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    log = tmp_path / "history.jsonl"
    rows = (
        {"type": "session", "version": 3, "id": "demo"},
        {
            "type": "message",
            "id": "user",
            "parentId": None,
            "message": {"role": "user", "content": "Compare WH40K and basketball"},
        },
        {
            "type": "message",
            "id": "reply",
            "parentId": "user",
            "message": {"role": "assistant", "content": "Do not tag Obsidian vault"},
        },
        {"type": "session_info", "id": "name", "parentId": "reply", "name": "Initial"},
        {
            "type": "compaction",
            "id": "compact",
            "parentId": "name",
            "firstKeptEntryId": "reply",
            "summary": "Scoped recap.",
        },
        {
            "type": "branch_summary",
            "id": "branch",
            "parentId": "user",
            "fromId": "compact",
            "summary": "Other branch.",
        },
        {
            "type": "session_info",
            "id": "rename",
            "parentId": "branch",
            "name": " Elden Ring ",
        },
    )
    log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    settings = BenchwarmerSettings(data_root=root)
    engine = create_engine(settings)
    parse = pi_reader.parse_pi_session

    def legacy_parse(raw: bytes):
        item = parse(raw)
        events = tuple(
            dict(event, extensions={"pi_entry_type": row["type"]})
            for event, row in zip(item.events, rows[1:], strict=True)
        )
        return replace(item, metadata=(), events=events)

    try:
        with create_session_factory(engine)() as session:
            session.add(
                Source(id="pi", kind="pi", scope_id="fixture", display_name="Pi")
            )
            session.commit()

            def refresh(batch: str):
                return pi_reader.import_captured_pi(
                    settings, session, source_id="pi", path=log, batch_id=batch
                )

            with monkeypatch.context() as legacy:
                legacy.setattr(pi_reader, "ADAPTER_VERSION", "1")
                legacy.setattr(pi_reader, "parse_pi_session", legacy_parse)
                assert refresh("old").snapshots == 1
            upgraded = refresh("new")
            assert (upgraded.revisions, upgraded.snapshots) == (1, 0)
            assert refresh("repeat").batch_id == "new"
    finally:
        engine.dispose()

    client = TestClient(create_app(settings))
    base = "/api/v1/conversations"
    response = client.get(base)
    assert response.status_code == 200
    summary = response.json()["items"][0]
    assert summary["topic_suggestions"] is None
    assert summary["title"] == "Elden Ring"
    assert summary["observed_user_turn_count"] == 1  # Shared root counts once.
    assert client.get(base, params={"q": "Elden Ring"}).json()["total"] == 1
    with_topics = client.get(base, params={"include_topics": True}).json()["items"][0]
    suggestions = {item["topic_id"]: item for item in with_topics["topic_suggestions"]}
    assert set(suggestions) == {"elden-ring", "basketball", "warhammer-40k"}
    assert suggestions["elden-ring"]["field"] == "title"
    assert suggestions["basketball"]["field"] == "user_text"
    detail = client.get(f"{base}/{summary['id']}").json()
    assert len(detail["revisions"]) == 2
    by_native = {item["native_id"]: item for item in detail["events"]}
    assert suggestions["basketball"]["event_id"] == by_native["user"]["id"]
    assert (
        suggestions["basketball"]["block_id"] == by_native["user"]["content"][0]["id"]
    )
    assert by_native["compact"]["extensions"]["pi_summary"] == {
        "text": "Scoped recap.",
        "first_kept_native_id": "reply",
    }
    assert by_native["branch"]["extensions"]["pi_summary"] == {
        "text": "Other branch.",
        "from_native_id": "compact",
    }


def test_refresh_from_the_command_line(tmp_path: Path) -> None:
    home = tmp_path / "home"
    sessions = home / ".pi/agent/sessions"
    sessions.mkdir(parents=True)
    data_root = tmp_path / "private"
    log = sessions / "session.jsonl"
    log.write_text(
        '{"type":"session","version":3,"id":"fixture-session"}\n'
        '{"type":"message","id":"first","parentId":null,"message":{"role":"user","content":"Fixture only"}}\n',
        encoding="utf-8",
    )
    env = os.environ | {
        "HOME": str(home),
        "BENCHWARMER_DATA_ROOT": str(data_root),
        "BENCHWARMER_IMPORT_ROOTS": str(sessions),
    }

    def invoke(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", *args],
            cwd=_REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def refresh(*args: str, kind: str = "pi") -> subprocess.CompletedProcess[str]:
        return invoke("benchwarmer.refresh", kind, "--source", "local-pi", *args)

    not_ready = refresh("--register", "Local Pi")
    assert not_ready.returncode == 1
    assert "alembic upgrade head" in not_ready.stderr
    assert not data_root.exists()
    migrated = invoke("alembic", "upgrade", "head")
    assert migrated.returncode == 0, migrated.stderr

    unknown = refresh()
    assert unknown.returncode == 1
    assert "--register" in unknown.stderr

    outside = tmp_path / "outside.jsonl"
    outside.touch()
    rejected = refresh("--register", "Local Pi", "--path", str(outside))
    assert rejected.returncode == 1
    assert "outside the configured import roots" in rejected.stderr
    assert str(outside) not in rejected.stderr

    first = refresh("--register", "Local Pi")
    assert first.returncode == 0, first.stderr
    assert first.stdout == (
        "succeeded: 1 conversations observed, 1 new revisions, 1 new snapshots\n"
    )
    repeated = refresh()
    assert repeated.returncode == 0, repeated.stderr
    assert repeated.stdout == (
        "unchanged: 0 conversations observed, 0 new revisions, 0 new snapshots\n"
    )

    # Touching a file is not a new capture if its bytes are identical.
    stamp = log.stat().st_mtime_ns
    os.utime(log, ns=(stamp, stamp + 1_000_000_000))
    touched = refresh()
    assert touched.returncode == 0, touched.stderr
    assert touched.stdout == repeated.stdout

    wrong_kind = refresh("--path", str(log), kind="chatgpt")
    assert wrong_kind.returncode == 1
    assert "different kind" in wrong_kind.stderr

    with log.open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                {
                    "type": "message",
                    "id": "next",
                    "parentId": "first",
                    "message": {"role": "user", "content": "Follow up"},
                }
            )
            + "\n"
        )
    after = log.stat()
    updated = refresh()
    assert updated.returncode == 0, updated.stderr
    assert updated.stdout == first.stdout
    again = refresh()
    assert again.returncode == 0, again.stderr
    assert again.stdout == repeated.stdout

    # Same-length edits with the old mtime must not hit a metadata-only cache.
    log.write_bytes(log.read_bytes().replace(b"Follow up", b"Next step"))
    os.utime(log, ns=(after.st_atime_ns, after.st_mtime_ns))
    assert log.stat().st_size == after.st_size
    assert log.stat().st_mtime_ns == after.st_mtime_ns
    edited = refresh()
    assert edited.returncode == 0, edited.stderr
    assert edited.stdout == first.stdout

    engine = create_engine(BenchwarmerSettings(data_root=data_root))
    try:
        with create_session_factory(engine)() as session:
            assert session.scalar(select(func.count()).select_from(Source)) == 1
            assert session.scalar(select(func.count()).select_from(NativeSession)) == 1
            assert (
                session.scalar(select(func.count()).select_from(ConversationRevision))
                == 3
            )
    finally:
        engine.dispose()

    # A user-supplied export uses a separate source in the same library.
    export_path = sessions / "conversations.json"
    export_path.write_text(
        json.dumps(
            [
                {
                    "id": "fixture-chatgpt",
                    "title": "Synthetic export",
                    "current_node": "root",
                    "mapping": {"root": {"parent": None, "message": None}},
                }
            ]
        ),
        encoding="utf-8",
    )
    chat_args = (
        "benchwarmer.refresh",
        "chatgpt",
        "--source",
        "local-chatgpt",
        "--path",
        str(export_path),
    )
    imported = invoke(*chat_args, "--register", "ChatGPT")
    assert imported.returncode == 0, imported.stderr
    assert imported.stdout.startswith("succeeded: 1 conversations observed")
    repeated_export = invoke(*chat_args)
    assert repeated_export.returncode == 0, repeated_export.stderr
    assert repeated_export.stdout == repeated.stdout

    export_stat = export_path.stat()
    export_path.write_bytes(
        export_path.read_bytes().replace(b"Synthetic export", b"Different export")
    )
    os.utime(export_path, ns=(export_stat.st_atime_ns, export_stat.st_mtime_ns))
    assert export_path.stat().st_size == export_stat.st_size
    assert export_path.stat().st_mtime_ns == export_stat.st_mtime_ns
    edited_export = invoke(*chat_args)
    assert edited_export.returncode == 0, edited_export.stderr
    assert edited_export.stdout == first.stdout


@pytest.mark.parametrize(
    ("limit", "value", "message"),
    [
        ("_HOST_SESSION_LIMIT", 1, "session count limit"),
        ("_HOST_TOTAL_LIMIT", 70, "total size limits"),
    ],
)
def test_pi_refresh_rejects_oversized_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    value: int,
    message: str,
) -> None:
    root = tmp_path.resolve()
    for name in ("one", "two"):
        (root / f"{name}.jsonl").write_text(
            f'{{"type":"session","version":3,"id":"{name}"}}\n', encoding="utf-8"
        )
    monkeypatch.setattr(pi_reader, limit, value)
    settings = BenchwarmerSettings(data_root=root / "private")
    engine = create_engine(settings)
    try:
        with (
            create_session_factory(engine)() as session,
            pytest.raises(FileConversationError, match=message),
        ):
            pi_reader.import_captured_pi(
                settings, session, source_id="fixture", path=root, batch_id="fixture"
            )
        assert not any(settings.snapshots_dir.iterdir())
    finally:
        engine.dispose()

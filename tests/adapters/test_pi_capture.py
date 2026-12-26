import hashlib
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from benchwarmer.adapters.pi.capture import PiCaptureError, capture_pi_file
from benchwarmer.adapters.pi.reader import parse_pi_session


HEADER = b'{"type":"session","version":3,"id":"fixture-session"}\n'
ENTRY = b'{"type":"message","id":"fixture-entry","parentId":null}\n'


def test_pi_title_clear_and_missing_metadata() -> None:
    named = HEADER + (
        b'{"type":"session_info","id":"title","parentId":null,"name":"Named"}\n'
    )
    cleared = named + (
        b'{"type":"session_info","id":"clear","parentId":"title","name":"  "}\n'
    )
    legacy = b'{"version":1,"runId":"fixture","recordType":"message","role":"user"}\n'
    assert dict(parse_pi_session(named).metadata)["title"] == "Named"
    for raw in (HEADER, cleared, legacy):
        assert "title" not in dict(parse_pi_session(raw).metadata)


def test_capture_passes_native_bytes_to_existing_parser(tmp_path):
    root = tmp_path.resolve()
    name = Path("workspace/history.jsonl")
    path = root / name
    path.parent.mkdir()
    path.write_bytes(HEADER)

    first = capture_pi_file(root, name, max_bytes=len(HEADER))
    assert capture_pi_file(root, name, max_bytes=len(HEADER)) == first
    assert first.raw == HEADER
    assert first.sha256 == hashlib.sha256(HEADER).hexdigest()
    assert parse_pi_session(first.raw).native_id == "fixture-session"
    assert "fixture-session" not in repr(first)

    with path.open("ab") as stream:
        stream.write(ENTRY)
    updated = capture_pi_file(root, name, max_bytes=len(HEADER + ENTRY))
    assert updated.raw == HEADER + ENTRY
    assert updated.sha256 != first.sha256
    assert parse_pi_session(updated.raw).native_id == "fixture-session"


@pytest.mark.parametrize(
    "name", ["../history.jsonl", "/history.jsonl", "history.txt", "", "token.jsonl"]
)
def test_capture_rejects_unusable_paths(tmp_path, name):
    with pytest.raises(PiCaptureError, match="path is unusable"):
        capture_pi_file(tmp_path.resolve(), Path(name), max_bytes=1024)


def test_capture_rejects_links_and_nonregular_files(tmp_path):
    base = tmp_path.resolve()
    root = base / "root"
    root.mkdir()
    outside = base / "history.jsonl"
    outside.write_bytes(HEADER)
    (root / "link.jsonl").symlink_to(outside)
    (root / "linked-dir").symlink_to(base, target_is_directory=True)
    (base / "linked-root").symlink_to(root, target_is_directory=True)
    os.mkfifo(root / "pipe.jsonl")

    for name in ("link.jsonl", "linked-dir/history.jsonl", "pipe.jsonl"):
        with pytest.raises(PiCaptureError):
            capture_pi_file(root, Path(name), max_bytes=1024)
    with pytest.raises(PiCaptureError):
        capture_pi_file(base / "linked-root", Path("pipe.jsonl"), max_bytes=1024)


def test_capture_checks_limit_and_rejects_incomplete_files(tmp_path):
    root = tmp_path.resolve()
    name = Path("history.jsonl")
    path = root / name
    path.write_bytes(HEADER)
    with pytest.raises(PiCaptureError, match="byte limit"):
        capture_pi_file(root, name, max_bytes=len(HEADER) - 1)
    with pytest.raises(ValueError, match="must be positive"):
        capture_pi_file(root, name, max_bytes=0)
    for partial in (b"", HEADER.rstrip(b"\n")):
        path.write_bytes(partial)
        with pytest.raises(PiCaptureError, match="incomplete"):
            capture_pi_file(root, name, max_bytes=1024)


def test_capture_rejects_replacement_during_read(tmp_path):
    root = tmp_path.resolve()
    name = Path("history.jsonl")
    path = root / name
    path.write_bytes(HEADER)
    replacement = root / "replacement.jsonl"
    replacement.write_bytes(HEADER)
    fdopen = os.fdopen

    def replace_after_open(*args, **kwargs):
        stream = fdopen(*args, **kwargs)
        replacement.replace(path)
        return stream

    with (
        patch("benchwarmer.adapters.pi.capture.os.fdopen", replace_after_open),
        pytest.raises(PiCaptureError, match="changed"),
    ):
        capture_pi_file(root, name, max_bytes=1024)


def test_capture_rejects_fifo_swapped_in_before_open(tmp_path):
    root = tmp_path.resolve()
    name = Path("history.jsonl")
    (root / name).write_bytes(HEADER)
    fifo = root / "replacement.jsonl"
    os.mkfifo(fifo)
    original_open = os.open

    def swap_before_open(path, flags, *, dir_fd=None):
        if path == name.name:
            assert flags & os.O_NONBLOCK
            fifo.replace(root / name)
        return original_open(path, flags, dir_fd=dir_fd)

    with (
        patch("benchwarmer.adapters.pi.capture.os.open", swap_before_open),
        patch("benchwarmer.adapters.pi.capture.os.fdopen") as stream,
        pytest.raises(PiCaptureError, match="changed"),
    ):
        capture_pi_file(root, name, max_bytes=1024)
    stream.assert_not_called()


def test_capture_read_failure_does_not_expose_path(tmp_path):
    with pytest.raises(PiCaptureError, match="^Pi capture file could not be read$"):
        capture_pi_file(tmp_path.resolve(), Path("missing.jsonl"), max_bytes=1024)

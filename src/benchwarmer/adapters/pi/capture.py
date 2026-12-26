"""Capture one configured Pi JSONL file for manual collection."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import stat


class PiCaptureError(RuntimeError):
    """A bounded capture failure safe to show without source details."""


@dataclass(frozen=True)
class PiCapture:
    raw: bytes = field(repr=False)
    sha256: str


def _signature(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def capture_pi_file(root: Path, relative_path: Path, *, max_bytes: int) -> PiCapture:
    """Capture a stable regular file below an explicitly configured absolute root.

    Pass the canonical, operator-controlled root chosen at setup. A nonblocking
    open and descriptor check reject a swapped-in special file before reading
    payload bytes. The collector must still validate the payload with the
    shared Pi parser before accepting it for import.
    """
    if max_bytes <= 0:
        raise ValueError("Pi capture byte limit must be positive")
    if (
        root.anchor != "/"
        or root == Path("/")
        or ".." in root.parts
        or relative_path.is_absolute()
        or not relative_path.parts
        or ".." in relative_path.parts
        or relative_path.suffix != ".jsonl"
        or any(
            part.lower().startswith(".env")
            or any(word in part.lower() for word in ("credentials", "secrets", "token"))
            for part in (*root.parts, *relative_path.parts)
        )
    ):
        raise PiCaptureError("Pi capture path is unusable")

    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with ExitStack() as stack:
            parent = os.open(root.anchor, directory_flags)
            stack.callback(os.close, parent)
            for part in (*root.parts[1:], *relative_path.parts[:-1]):
                parent = os.open(part, directory_flags, dir_fd=parent)
                stack.callback(os.close, parent)

            name = relative_path.name
            observed = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(observed.st_mode):
                raise PiCaptureError("Pi capture requires a regular file")
            fd = os.open(name, file_flags, dir_fd=parent)
            stack.callback(os.close, fd)
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or _signature(observed) != _signature(
                before
            ):
                raise PiCaptureError("Pi capture file changed during read")
            if before.st_size > max_bytes:
                raise PiCaptureError("Pi capture exceeds the byte limit")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(before.st_size)
            after = os.fstat(fd)
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if (
                len(raw) != before.st_size
                or _signature(before) != _signature(after)
                or _signature(before) != _signature(current)
            ):
                raise PiCaptureError("Pi capture file changed during read")
    except (OSError, ValueError, OverflowError):
        raise PiCaptureError("Pi capture file could not be read") from None

    if not raw.endswith(b"\n"):
        raise PiCaptureError("Pi capture is incomplete")
    return PiCapture(raw=raw, sha256=hashlib.sha256(raw).hexdigest())

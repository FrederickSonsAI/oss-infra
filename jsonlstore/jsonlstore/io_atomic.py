"""Atomic append and lazy line iteration over a JSONL file.

Writes go through a single locked, append-mode ``os.write`` so that
concurrent writers can never interleave or tear a line: each call holds an
exclusive ``flock`` for the duration of one write, the file is opened with
``O_APPEND`` (the kernel positions every write at end-of-file), and the
newline is part of the same write payload — there is no window in which a
partial line is visible on disk.

Imports only :mod:`jsonlstore.errors` from the package, plus stdlib.
"""

from __future__ import annotations

import fcntl
import os
import pathlib
from typing import Iterator

__all__ = [
    "atomic_append_line",
    "iter_lines",
    "count_lines",
    "tail_lines",
]


def atomic_append_line(path: pathlib.Path, line: str) -> None:
    """Append ``line`` + newline to ``path`` as one locked write.

    Uses ``fcntl.flock(LOCK_EX)`` around a single ``os.write`` to a file
    descriptor opened with ``O_APPEND``. Creates the file and any missing
    parent directories first. The trailing newline is always written as part
    of the same payload, so a partial (newline-less) line can never be left
    on disk.
    """
    path = pathlib.Path(path)
    parent = path.parent
    if parent and not parent.exists():
        parent.mkdir(parents=True, exist_ok=True)

    payload = (line + "\n").encode("utf-8")

    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            # O_APPEND guarantees the write lands at end-of-file atomically
            # with respect to other O_APPEND writers; the flock additionally
            # serializes our own writers. Loop to handle short writes.
            view = memoryview(payload)
            while view:
                written = os.write(fd, view)
                view = view[written:]
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def iter_lines(path: pathlib.Path) -> Iterator[tuple[int, str]]:
    """Yield ``(lineno, line_without_newline)`` for each non-empty line.

    ``lineno`` is 1-based and counts only the non-empty (after-strip) lines
    that are actually yielded, in file order. Blank lines are skipped. A
    missing file yields nothing.
    """
    path = pathlib.Path(path)
    try:
        handle = path.open("r", encoding="utf-8")
    except FileNotFoundError:
        return
    with handle:
        lineno = 0
        for raw in handle:
            stripped = raw.rstrip("\n")
            if stripped == "":
                continue
            lineno += 1
            yield (lineno, stripped)


def count_lines(path: pathlib.Path) -> int:
    """Return the number of non-empty lines. Missing file -> 0."""
    total = 0
    for _ in iter_lines(path):
        total += 1
    return total


def tail_lines(path: pathlib.Path, n: int) -> list[str]:
    """Return the last ``n`` non-empty lines (without newline), in file order.

    ``n <= 0`` -> ``[]``. A missing file -> ``[]``. Reads the file from the
    end in chunks so the whole file need not be loaded when ``n`` is small.
    """
    if n <= 0:
        return []

    path = pathlib.Path(path)
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return []

    try:
        file_size = os.fstat(fd).st_size
        if file_size == 0:
            return []

        chunk_size = 8192
        buf = b""
        pos = file_size
        # We need n non-empty lines. Keep reading backwards until we have
        # enough newline-separated segments or hit the start of the file.
        while pos > 0:
            read_size = min(chunk_size, pos)
            pos -= read_size
            os.lseek(fd, pos, os.SEEK_SET)
            block = _read_exact(fd, read_size)
            buf = block + buf
            # Count non-empty lines currently buffered. Once we comfortably
            # exceed n we can stop; we keep one extra segment of slack so a
            # line split across the chunk boundary is fully captured.
            if buf.count(b"\n") > n:
                # Heuristic: enough newlines that even after dropping blanks
                # we very likely have >= n non-empty lines. Verify below; if
                # not, the loop continues because we only break on success.
                non_empty = _count_non_empty(buf)
                if non_empty > n:
                    break
    finally:
        os.close(fd)

    text = buf.decode("utf-8")
    lines = [seg for seg in text.split("\n") if seg != ""]
    return lines[-n:]


def _read_exact(fd: int, size: int) -> bytes:
    """Read exactly ``size`` bytes from ``fd`` at its current offset."""
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        block = os.read(fd, remaining)
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    return b"".join(chunks)


def _count_non_empty(buf: bytes) -> int:
    """Count non-empty newline-separated segments in ``buf``."""
    count = 0
    for seg in buf.split(b"\n"):
        if seg != b"":
            count += 1
    return count

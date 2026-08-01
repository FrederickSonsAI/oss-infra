"""Serialize/deserialize a single record and assign a timestamp.

This module owns the on-disk JSONL representation of a single event:
encoding a :data:`Record` to one compact JSON line (with a timestamp
stamped in when absent) and decoding one line back into a validated
:data:`Record`.
"""

from __future__ import annotations

import json
import time
from typing import Final

from jsonlstore.errors import CorruptRecordError

__all__ = ["Record", "now_ts", "encode", "decode"]

# A stored event: a plain JSON-object dict.
Record = dict[str, object]

#: Default key under which the timestamp is stamped/read.
_DEFAULT_TS_FIELD: Final[str] = "ts"


def now_ts() -> float:
    """Return the current Unix epoch time in seconds.

    Thin wrapper over :func:`time.time`, used to stamp ``ts`` on records
    that do not already carry one.
    """
    return time.time()


def encode(record: Record, *, ts_field: str = _DEFAULT_TS_FIELD) -> str:
    """Return a single JSON line (no trailing newline) for ``record``.

    If ``ts_field`` is not already a key in ``record``, a timestamp from
    :func:`now_ts` is injected under that key. The original mapping is not
    mutated — a shallow copy is made when a timestamp must be added.

    The returned string is guaranteed to contain no embedded newline so it
    is safe to write as exactly one JSONL line.

    Raises:
        TypeError: if ``record`` is not a ``dict``, or if it (or any of its
            contents) is not JSON-serializable.
    """
    if not isinstance(record, dict):
        raise TypeError(
            f"record must be a dict, got {type(record).__name__}"
        )

    to_encode: Record = record
    if ts_field not in record:
        to_encode = dict(record)
        to_encode[ts_field] = now_ts()

    try:
        # Compact separators keep lines small; ensure_ascii avoids surprises.
        # Newlines are not produced by json.dumps for a flat object, and any
        # string content is escaped, so the result is always single-line.
        return json.dumps(to_encode, separators=(",", ":"), ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"record is not JSON-serializable: {exc}") from exc


def decode(line: str, lineno: int = -1) -> Record:
    """Parse one JSONL ``line`` into a :data:`Record`.

    Args:
        line: A single JSON line (with or without a trailing newline).
        lineno: 1-based line number used for error reporting; defaults to
            ``-1`` when the caller has no position information.

    Returns:
        The decoded JSON object as a ``dict``.

    Raises:
        CorruptRecordError: if ``line`` is not valid JSON, or parses to a
            value that is not a JSON object (e.g. a list, string, or number).
            The raised error carries ``.lineno`` and ``.raw`` (the original
            ``line``).
    """
    try:
        parsed = json.loads(line)
    except (ValueError, TypeError) as exc:
        raise CorruptRecordError(lineno, raw=line) from exc

    if not isinstance(parsed, dict):
        raise CorruptRecordError(lineno, raw=line)

    return parsed

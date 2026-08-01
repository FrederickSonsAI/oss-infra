"""Append-only JSONL persistence with TTL-aware loading and atomic compaction.

This module knows nothing about hashing or cache keys beyond treating
:attr:`Record.key` as an opaque grouping field. It owns durable storage:
appending records, reading them back (newest-line-wins per key), filtering by
TTL, and atomically compacting the file to drop expired and superseded lines.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Dict, Optional, Tuple

from promptcache.models import Record

__all__ = ["JsonlStore"]


class JsonlStore:
    """Append-only JSONL store for :class:`~promptcache.models.Record` rows.

    Each record is persisted as one JSON object per line. The file is created
    lazily on first :meth:`append`; reads against a missing file behave as if
    the store were empty. When multiple lines share a key, the *last* line in
    file order wins (it supersedes earlier lines), which lets callers re-put a
    key to overwrite the prior value and reset its TTL clock.
    """

    def __init__(self, path: str) -> None:
        """Bind the store to ``path``. No disk I/O occurs at construction."""
        self._path = path
        # In-memory parse cache, invalidated by a cheap os.stat() size+mtime check rather than
        # re-parsed on every call. Without this, get()/stats() re-read and re-parse the WHOLE
        # file on every single call — O(n) per lookup, so a cache that fills up gets slower to
        # read from, the opposite of what a cache is for. Correctness is preserved because the
        # stat check catches writes from ANY process, not just this instance: a lookup after a
        # skipped reload is only skipped when size+mtime are provably unchanged since the last
        # full parse. append() below updates the cache incrementally so writes from THIS
        # instance don't force a redundant reparse either.
        self._cache: Optional[Dict[str, Record]] = None
        self._cache_corrupt: int = 0
        self._cache_size: Optional[int] = None
        self._cache_mtime: Optional[float] = None

    def _stat(self) -> Tuple[Optional[int], Optional[float]]:
        try:
            st = os.stat(self._path)
        except FileNotFoundError:
            return (None, None)
        return (st.st_size, st.st_mtime)

    def _parse_file(self) -> Tuple[Dict[str, Record], int]:
        """Full parse of every line on disk. Unconditional — callers wanting the cache-aware
        path should use :meth:`load` instead."""
        records: Dict[str, Record] = {}
        corrupt_lines = 0
        try:
            fh = open(self._path, "r", encoding="utf-8")
        except FileNotFoundError:
            return ({}, 0)
        with fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                    record = Record.from_dict(obj)
                except (ValueError, TypeError, KeyError):
                    corrupt_lines += 1
                    continue
                # Last line in file order wins for a given key.
                records[record.key] = record
        return (records, corrupt_lines)

    def append(self, record: Record) -> None:
        """Append ``record`` as a single JSON line to the store file.

        The file is created if it does not yet exist. The parent directory is
        not created; if it is missing, :class:`FileNotFoundError` propagates.
        """
        line = json.dumps(record.to_dict(), separators=(",", ":"))
        with open(self._path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        # Keep a warm cache in sync with our own write instead of invalidating it — an
        # immediate get() right after a put() (the common get_or_set miss-then-store path)
        # should not pay for a full reparse of a file we already know the new contents of.
        if self._cache is not None:
            self._cache[record.key] = record
            self._cache_size, self._cache_mtime = self._stat()

    def load(self) -> Tuple[Dict[str, Record], int]:
        """Return ``(records_by_key, corrupt_lines)``, reusing the in-memory cache when the
        file's size and mtime have not changed since the last full parse.

        ``records_by_key`` maps each key to its newest (last-in-file) record;
        ``corrupt_lines`` counts lines that could not be parsed into a record.
        A missing file is treated as empty: returns ``({}, 0)``. Unparseable or
        structurally invalid lines are skipped and counted rather than raised.
        """
        size, mtime = self._stat()
        if size is None:
            self._cache, self._cache_corrupt = {}, 0
            self._cache_size, self._cache_mtime = None, None
            return ({}, 0)
        if (self._cache is not None and size == self._cache_size
                and mtime == self._cache_mtime):
            return (self._cache, self._cache_corrupt)
        records, corrupt_lines = self._parse_file()
        self._cache, self._cache_corrupt = records, corrupt_lines
        self._cache_size, self._cache_mtime = size, mtime
        return (records, corrupt_lines)

    def get(self, key: str, ttl_s: float, now_s: float) -> Optional[Record]:
        """Return the newest non-expired record for ``key``, or ``None``.

        A record is returned only when it exists and is not expired relative to
        ``now_s`` under ``ttl_s`` (``ttl_s<=0`` meaning never expire).
        """
        records, _ = self.load()
        record = records.get(key)
        if record is None:
            return None
        if record.is_expired(ttl_s, now_s):
            return None
        return record

    def count_live_expired(self, ttl_s: float, now_s: float) -> Tuple[int, int]:
        """Return ``(live, expired)`` counts of distinct keys.

        ``live`` is the number of keys whose newest record is non-expired;
        ``expired`` is the number whose newest record is expired at ``now_s``.
        """
        records, _ = self.load()
        live = 0
        expired = 0
        for record in records.values():
            if record.is_expired(ttl_s, now_s):
                expired += 1
            else:
                live += 1
        return (live, expired)

    def compact(self, ttl_s: float, now_s: float) -> int:
        """Rewrite the file keeping only the newest non-expired record per key.

        Expired records and superseded (older duplicate-key) lines are dropped.
        The rewrite is atomic: a temporary file in the same directory is written
        and then :func:`os.replace`'d over the original. Returns the number of
        records dropped. A missing file is a no-op returning ``0``.
        """
        try:
            fh = open(self._path, "r", encoding="utf-8")
        except FileNotFoundError:
            return 0

        records: Dict[str, Record] = {}
        total_lines = 0
        with fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                total_lines += 1
                try:
                    obj = json.loads(stripped)
                    record = Record.from_dict(obj)
                except (ValueError, TypeError, KeyError):
                    # Corrupt lines are dropped by compaction.
                    continue
                records[record.key] = record

        kept = [
            record
            for record in records.values()
            if not record.is_expired(ttl_s, now_s)
        ]

        directory = os.path.dirname(self._path) or "."
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                for record in kept:
                    line = json.dumps(record.to_dict(), separators=(",", ":"))
                    tmp_fh.write(line + "\n")
            os.replace(tmp_path, self._path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

        # The file was rewritten out from under any cached parse — invalidate rather than try
        # to patch it in place, since compact() is rare (an explicit maintenance call) and
        # correctness matters more than saving one reparse here.
        self._cache = None
        self._cache_corrupt = 0
        self._cache_size = self._cache_mtime = None

        return total_lines - len(kept)

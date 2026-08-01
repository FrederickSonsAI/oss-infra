"""Append-only JSONL persistence for the cost ledger.

Pure I/O layer: this module reads and writes :class:`~costledger.models.Entry`
records as JSON Lines. It contains no budget logic and no cost math — those
concerns live in :mod:`costledger.api` and :mod:`costledger.rates`.
"""

from __future__ import annotations

import json
import os
from typing import List

from costledger.models import Entry

__all__ = ["LedgerStore"]


class LedgerStore:
    """JSONL ledger backed by a file at ``path``.

    Construction performs no I/O: the file is neither created nor read until
    :meth:`append` or :meth:`read_all` is called.
    """

    def __init__(self, path: str) -> None:
        """Bind the store to ``path`` without touching the filesystem."""
        self._path = path

    @property
    def path(self) -> str:
        """The filesystem path of the JSONL ledger."""
        return self._path

    def append(self, entry: Entry) -> None:
        """Append ``entry`` as one JSON line.

        Writes ``entry.to_dict()`` serialized as a single line of JSON,
        creating the file if it does not yet exist. Existing lines are never
        rewritten, and the underlying file handle is flushed (and fsynced)
        before returning so the line is durable.
        """
        line = json.dumps(entry.to_dict(), ensure_ascii=False)
        with open(self._path, "a", encoding="utf-8") as fh:
            fh.write(line)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())

    def read_all(self) -> List[Entry]:
        """Parse and return every entry in the ledger.

        Returns an empty list if the file is missing. Blank lines (including
        whitespace-only lines) are skipped. A non-blank line that is not valid
        JSON raises :class:`ValueError` — malformed data fails loud rather than
        being silently dropped.
        """
        entries: List[Entry] = []
        try:
            fh = open(self._path, "r", encoding="utf-8")
        except FileNotFoundError:
            return entries
        with fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"malformed JSON line in ledger {self._path!r}: {exc}"
                    ) from exc
                entries.append(Entry.from_dict(record))
        return entries

"""``JsonlStore`` facade wiring the record codec, atomic I/O, and query layers.

This is the package entrypoint. A :class:`JsonlStore` binds to a single
append-only JSONL file and exposes a small, ergonomic surface over the lower
modules:

* writes go through :mod:`jsonlstore.io_atomic` (one locked ``O_APPEND`` write
  per record, so concurrent writers never tear a line),
* serialization / validation go through :mod:`jsonlstore.record`, and
* filtering / aggregation go through :mod:`jsonlstore.query`.

The bound path is not created or opened until the first append; a store whose
file does not yet exist behaves as an empty store (``count() == 0``,
``query() == []``, ``tail(n) == []``) and never raises for missing-ness.
"""

from __future__ import annotations

import pathlib
from typing import Iterable, Iterator, Optional

from jsonlstore import io_atomic
from jsonlstore.query import Predicate, count_by, match_all, match_field, match_since
from jsonlstore.record import Record, decode, encode

__all__ = ["JsonlStore"]


class JsonlStore:
    """Append-only JSONL event store at a single path."""

    def __init__(self, path: "str | pathlib.Path", *, ts_field: str = "ts") -> None:
        """Bind to ``path`` (not opened or created until the first append).

        Args:
            path: Filesystem location of the JSONL file. Resolved eagerly and
                exposed via :attr:`path`; the file itself is created lazily on
                the first :meth:`append`.
            ts_field: Name of the timestamp key stamped on append (when absent)
                and read by the ``since`` filter in :meth:`query`.
        """
        self._path: pathlib.Path = pathlib.Path(path).resolve()
        self._ts_field: str = ts_field

    @property
    def path(self) -> pathlib.Path:
        """The resolved store path."""
        return self._path

    def append(self, record: Record) -> Record:
        """Atomically append one ``record`` and return the stored record.

        The timestamp key (``ts_field``) is stamped with the current time when
        the record does not already carry it; an explicit value is preserved.
        The returned dict is the exact mapping written to disk.

        Raises:
            TypeError: if ``record`` is not a ``dict`` or is not
                JSON-serializable. In that case nothing is written.
        """
        line = encode(record, ts_field=self._ts_field)
        # Re-decode the line we are about to write so the returned record is
        # exactly what is persisted (including any stamped timestamp), without
        # re-implementing the stamping logic here.
        stored = decode(line)
        io_atomic.atomic_append_line(self._path, line)
        return stored

    def extend(self, records: Iterable[Record]) -> int:
        """Append many ``records`` (each as its own atomic write).

        Returns:
            The number of records appended.

        Raises:
            TypeError: propagated from :meth:`append` on the first offending
                record. Records appended before the failure remain on disk.
        """
        appended = 0
        for record in records:
            self.append(record)
            appended += 1
        return appended

    def query(
        self,
        predicate: Optional[Predicate] = None,
        *,
        since: Optional[float] = None,
        field: Optional[str] = None,
        value: object = None,
        skip_corrupt: bool = False,
    ) -> list[Record]:
        """Return matching records in file order.

        ``predicate``, ``since``, and the ``(field, value)`` pair are
        AND-combined; when all are ``None`` every record is returned.

        Args:
            predicate: Optional record filter.
            since: When given, keep only records whose timestamp (under the
                store's ``ts_field``) is ``>= since``.
            field: When given, keep only records whose ``field`` equals
                ``value``.
            value: Comparison value for ``field`` (only meaningful when
                ``field`` is given).
            skip_corrupt: When ``True``, silently omit corrupt lines instead of
                raising.

        Raises:
            CorruptRecordError: on the first malformed line, unless
                ``skip_corrupt`` is ``True``.
        """
        combined = self._build_predicate(predicate, since=since, field=field, value=value)
        return list(self._iter_records(combined, skip_corrupt=skip_corrupt))

    def iter(
        self,
        predicate: Optional[Predicate] = None,
        *,
        skip_corrupt: bool = False,
    ) -> Iterator[Record]:
        """Lazily stream records matching ``predicate`` in file order.

        The predicate-only streaming variant of :meth:`query`. Records are
        decoded and yielded one at a time, so the whole file is never held in
        memory.

        Raises:
            CorruptRecordError: on the first malformed line, unless
                ``skip_corrupt`` is ``True``.
        """
        return self._iter_records(predicate, skip_corrupt=skip_corrupt)

    def tail(self, n: int) -> list[Record]:
        """Return the last ``n`` records in file order.

        ``n <= 0`` returns ``[]``; ``n`` larger than the record count returns
        every record. A missing file is an empty store and returns ``[]``.

        Raises:
            CorruptRecordError: if any of the tail lines is malformed. Lines
                are numbered relative to the tail window (1-based).
        """
        raw_lines = io_atomic.tail_lines(self._path, n)
        return [decode(line, lineno) for lineno, line in enumerate(raw_lines, start=1)]

    def count(self) -> int:
        """Return the total record count (non-empty lines). Missing file -> 0."""
        return io_atomic.count_lines(self._path)

    def aggregate(
        self,
        field: str,
        *,
        predicate: Optional[Predicate] = None,
    ) -> dict[object, int]:
        """Count records grouped by ``field`` (missing -> key ``None``).

        Args:
            field: The grouping key read via ``record.get(field)``.
            predicate: Optional pre-filter; only matching records are counted.

        Returns:
            An insertion-ordered mapping of distinct ``field`` values to their
            counts. The counts sum to the number of records that passed
            ``predicate`` (or :meth:`count` when ``predicate`` is ``None``).
        """
        return count_by(self._iter_records(predicate, skip_corrupt=False), field)

    def _build_predicate(
        self,
        predicate: Optional[Predicate],
        *,
        since: Optional[float],
        field: Optional[str],
        value: object,
    ) -> Optional[Predicate]:
        """AND-combine the supplied filters into a single predicate (or None).

        Returns ``None`` when no filter at all was requested, so the caller can
        cheaply yield every record.
        """
        parts: list[Predicate] = []
        if predicate is not None:
            parts.append(predicate)
        if since is not None:
            parts.append(match_since(since, ts_field=self._ts_field))
        if field is not None:
            parts.append(match_field(field, value))

        if not parts:
            return None
        if len(parts) == 1:
            return parts[0]
        return match_all(*parts)

    def _iter_records(
        self,
        predicate: Optional[Predicate],
        *,
        skip_corrupt: bool,
    ) -> Iterator[Record]:
        """Decode each stored line and yield records passing ``predicate``.

        Decoding errors raise :class:`CorruptRecordError` (carrying the file
        ``lineno``) unless ``skip_corrupt`` is set, in which case the offending
        line is skipped.
        """
        for lineno, line in io_atomic.iter_lines(self._path):
            try:
                record = decode(line, lineno)
            except Exception:
                if skip_corrupt:
                    continue
                raise
            if predicate is None or predicate(record):
                yield record

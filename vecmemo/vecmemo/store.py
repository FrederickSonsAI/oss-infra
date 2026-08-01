"""In-memory record storage for vecmemo.

Single owner of the :class:`Record` shape and of all mutation. Records are
keyed by their string ``id`` with last-writer-wins semantics on upsert.
Stdlib-only; this module imports nothing from the rest of the package.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

__all__ = ["Record", "Store"]


@dataclass
class Record:
    """A stored item.

    Attributes:
        id: Unique identifier for the record.
        vector: The stored vector (already normalized by the caller).
        meta: Arbitrary metadata dict associated with the record.
        added_at: Epoch seconds when the record was added; used as the
            recency tie-breaker (newer wins).
        salience: Importance score; used as the salience tie-breaker
            (higher wins). Defaults to ``0.0``.
    """

    id: str
    vector: List[float]
    meta: dict
    added_at: float
    salience: float = 0.0


class Store:
    """Fixed-dimension in-memory record store keyed by id.

    The store owns the canonical mapping from id to :class:`Record` and is the
    only place records are mutated. Upserts overwrite any existing record with
    the same id (last-writer-wins) while preserving the original insertion
    order slot for that id.
    """

    def __init__(self, dim: int) -> None:
        """Create a store fixed to vectors of length ``dim``.

        Args:
            dim: Required vector length for every stored record. Must be >= 1.

        Raises:
            ValueError: If ``dim`` is less than 1.
        """
        if dim < 1:
            raise ValueError(f"dim must be >= 1, got {dim}")
        self._dim: int = dim
        # Dict preserves insertion order (Python 3.7+); re-inserting an
        # existing key via assignment keeps its original position, which is
        # exactly the last-writer-wins-in-place behavior we want.
        self._records: Dict[str, Record] = {}

    @property
    def dim(self) -> int:
        """The fixed vector dimension this store accepts."""
        return self._dim

    def upsert(self, record: Record) -> None:
        """Insert or replace ``record`` keyed by ``record.id``.

        Last-writer-wins: if a record with the same id already exists it is
        fully replaced.

        Args:
            record: The record to store. Its vector length must equal ``dim``.

        Raises:
            ValueError: If ``len(record.vector) != dim``.
        """
        if len(record.vector) != self._dim:
            raise ValueError(
                f"vector length {len(record.vector)} does not match "
                f"store dim {self._dim}"
            )
        self._records[record.id] = record

    def get(self, id: str) -> Optional[Record]:
        """Return the record for ``id`` or ``None`` if absent.

        Args:
            id: The record id to look up.

        Returns:
            The stored :class:`Record`, or ``None`` if no such id exists.
        """
        return self._records.get(id)

    def delete(self, id: str) -> bool:
        """Delete the record for ``id``.

        Args:
            id: The record id to remove.

        Returns:
            ``True`` if a record was present and removed, ``False`` otherwise.
        """
        if id in self._records:
            del self._records[id]
            return True
        return False

    def all(self) -> List[Record]:
        """Return an insertion-order snapshot of all records.

        Returns:
            A new list of records in insertion order. Mutating the returned
            list does not affect the store.
        """
        return list(self._records.values())

    def __len__(self) -> int:
        """Return the number of stored records."""
        return len(self._records)

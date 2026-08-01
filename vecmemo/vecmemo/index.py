"""Public facade composing the embedder, store, and similarity math.

:class:`VecMemo` is the entrypoint most callers touch. It hides the wiring
between :mod:`vecmemo.embed` (text -> vector), :mod:`vecmemo.store` (id-keyed
record storage), and :mod:`vecmemo.similarity` (cosine scoring + ranking),
exposing a small add/search/get/delete surface. Stdlib-only.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Union

from vecmemo.embed import hash_embed, normalize
from vecmemo.similarity import cosine, rank
from vecmemo.store import Record, Store

__all__ = ["Hit", "VecMemo"]


@dataclass
class Hit:
    """A search or get result.

    Attributes:
        id: The id of the matched record.
        score: The cosine similarity score against the query (1.0 for a
            direct :meth:`VecMemo.get`).
        meta: The metadata dict stored alongside the record.
    """

    id: str
    score: float
    meta: dict


class VecMemo:
    """Facade composing embedder, store, and similarity.

    Records are stored at a fixed dimension. Text items are embedded via
    :func:`vecmemo.embed.hash_embed`; raw vector items are L2-normalized
    before storage. Search ranks by cosine similarity with deterministic
    recency/salience/id tie-breaking.
    """

    def __init__(self, dim: int) -> None:
        """Create a memory fixed to vectors of length ``dim``.

        Args:
            dim: Required vector dimensionality. Must be >= 1.

        Raises:
            ValueError: If ``dim`` < 1.
        """
        if dim < 1:
            raise ValueError(f"dim must be >= 1, got {dim}")
        self._store = Store(dim)

    @property
    def dim(self) -> int:
        """The fixed vector dimension this memory accepts."""
        return self._store.dim

    def add(
        self,
        id: str,
        item: Union[str, List[float]],
        meta: Optional[dict] = None,
        *,
        salience: float = 0.0,
    ) -> None:
        """Add or replace a record keyed by ``id``.

        If ``item`` is a string it is embedded with
        :func:`vecmemo.embed.hash_embed`. If it is a vector it is
        L2-normalized and stored. Adding with an existing id is an upsert
        (last-writer-wins): the new value, meta, salience, and recency
        timestamp replace the old ones.

        Args:
            id: Non-empty unique identifier for the record.
            item: Either text to embed or a raw float vector of length
                ``dim``.
            meta: Optional metadata dict; an empty dict is stored if omitted.
            salience: Importance score used as a ranking tie-breaker.

        Raises:
            ValueError: If ``id`` is empty, or a raw vector's length does not
                match ``dim``.
        """
        if not id:
            raise ValueError("id must be a non-empty string")

        if isinstance(item, str):
            vector = hash_embed(item, self.dim)
        else:
            if len(item) != self.dim:
                raise ValueError(
                    f"vector length {len(item)} does not match dim {self.dim}"
                )
            vector = normalize(list(item))

        record = Record(
            id=id,
            vector=vector,
            meta=dict(meta) if meta is not None else {},
            added_at=time.time(),
            salience=salience,
        )
        self._store.upsert(record)

    def search(
        self, query: Union[str, List[float]], k: int = 5
    ) -> List[Hit]:
        """Return the top-``k`` records most similar to ``query``.

        The query is embedded (if text) or normalized (if a vector), scored
        against every stored record with cosine similarity, and ranked by
        similarity descending with recency/salience/id tie-breakers.

        Args:
            query: Text to embed or a raw float vector of length ``dim``.
            k: Maximum number of hits to return.

        Returns:
            A list of :class:`Hit` of length at most ``k``, sorted by score
            descending. Returns ``[]`` if ``k <= 0`` or the index is empty.

        Raises:
            ValueError: If ``query`` is a raw vector whose length does not
                match ``dim``.
        """
        if k <= 0:
            return []

        records = self._store.all()
        if not records:
            return []

        if isinstance(query, str):
            query_vector = hash_embed(query, self.dim)
        else:
            if len(query) != self.dim:
                raise ValueError(
                    f"vector length {len(query)} does not match dim {self.dim}"
                )
            query_vector = normalize(list(query))

        scored = [
            (
                record.id,
                cosine(query_vector, record.vector),
                record.added_at,
                record.salience,
            )
            for record in records
        ]

        ranked = rank(scored, k)
        meta_by_id = {record.id: record.meta for record in records}
        return [Hit(id=rid, score=score, meta=meta_by_id[rid]) for rid, score in ranked]

    def get(self, id: str) -> Optional[Hit]:
        """Return the stored record as a :class:`Hit` with score 1.0.

        Args:
            id: The record id to look up.

        Returns:
            A :class:`Hit` with ``score == 1.0`` and the stored meta, or
            ``None`` if no record with ``id`` exists.
        """
        record = self._store.get(id)
        if record is None:
            return None
        return Hit(id=record.id, score=1.0, meta=record.meta)

    def delete(self, id: str) -> bool:
        """Delete the record for ``id``.

        Args:
            id: The record id to remove.

        Returns:
            ``True`` if a record was removed, ``False`` otherwise.
        """
        return self._store.delete(id)

    def __len__(self) -> int:
        """Return the number of stored records."""
        return len(self._store)

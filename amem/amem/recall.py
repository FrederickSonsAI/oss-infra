"""Recall module: blended semantic + recency + salience retrieval over MemoryStore."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Protocol

from amem.base import Memory, Recall, cosine, l2_normalize


class Embedder(Protocol):
    """Protocol for text embedding providers."""

    def embed(self, text: str) -> list[float]:
        """Return a dense vector for the given text."""
        ...


class MemoryStore(Protocol):
    """Protocol for memory persistence backends."""

    def add(self, memory: Memory) -> None:
        """Insert or update a memory."""
        ...

    def get(self, id: str) -> Memory | None:
        """Retrieve a memory by id."""
        ...

    def all(self) -> list[Memory]:
        """Return all memories."""
        ...

    def by_kind(self, kind: str) -> list[Memory]:
        """Return memories filtered by kind."""
        ...

    def delete(self, id: str) -> bool:
        """Delete a memory by id. Returns True if deleted."""
        ...


@dataclass(slots=True)
class Recaller:
    """Blended recall over a MemoryStore using an Embedder.

    Score = w_sim * cosine(query_vec, mem_vec)
          + w_rec * exp(-lambda * (now - mem.ts))
          + w_sal * mem.salience

    Weights default to sim-dominant (1.0 / 1e-3 / 1e-4) so cosine relevance ranks
    first and recency/salience only break ties; tune by subclassing.
    """

    store: MemoryStore
    embedder: Embedder
    # Blend weights (sum need not be 1; relative scale matters).
    # Similarity dominates; recency/salience are tie-breakers. Equal weights make
    # recency (~1.0 for fresh memories) swamp cosine (~0.3) and rank by age, not
    # relevance — matches the proven recall() function's 1 / 1e-3 / 1e-4 blend.
    w_sim: float = 1.0
    w_rec: float = 1.0e-3
    w_sal: float = 1.0e-4
    # Recency decay rate (per second). ~half-life of 1 day => lambda ≈ 8e-6
    recency_lambda: float = 8.0e-6

    def recall(
        self,
        query: str,
        k: int = 8,
        *,
        now: float | None = None,
    ) -> list[Recall]:
        """Return top-k memories ranked by blended score.

        Args:
            query: Natural-language query string.
            k: Number of results to return.
            now: Optional timestamp for recency calculation (defaults to time.time()).

        Returns:
            List of Recall objects sorted by descending score.
        """
        if k <= 0:
            return []

        now_ts = now if now is not None else time.time()
        qvec = self.embedder.embed(query)
        qvec = l2_normalize(qvec)

        memories = self.store.all()
        if not memories:
            return []

        scored: list[Recall] = []
        for mem in memories:
            if mem.vector is None:
                # Skip memories without vectors (cannot compute cosine)
                continue
            mvec = l2_normalize(mem.vector)
            sim = cosine(qvec, mvec)
            # Exponential recency decay: 1.0 at now, -> 0 as age increases
            age = now_ts - mem.ts
            recency = math.exp(-self.recency_lambda * max(0.0, age))
            salience = mem.salience
            score = (
                self.w_sim * sim
                + self.w_rec * recency
                + self.w_sal * salience
            )
            scored.append(Recall(memory=mem, score=score))

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:k]


def recall(memories, query_vec, k=8, now=None):
    """Pure-function recall: score each memory's vector vs query_vec, blending
    cosine similarity with a small recency boost (7-day half-life) and salience.
    Returns the top-k Recall objects, highest score first."""
    import time as _time
    from amem.base import cosine as _cos, Recall as _Recall
    if now is None:
        now = _time.time()
    out = []
    for m in memories:
        vec = getattr(m, "vector", None)
        sim = _cos(query_vec, vec) if vec else 0.0
        age = max(0.0, now - float(getattr(m, "ts", now) or now))
        recency = 0.5 ** (age / (7 * 86400.0))
        score = sim + 1e-3 * recency + 1e-4 * float(getattr(m, "salience", 0.0) or 0.0)
        out.append(_Recall(memory=m, score=score))
    out.sort(key=lambda r: r.score, reverse=True)
    return out[:k]

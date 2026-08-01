"""Core types, protocols, and math utilities for agent-memory-substrate.

This module provides the foundational building blocks used across the library:
- Memory and Recall dataclasses
- Embedder and LLM protocols for dependency injection
- Cosine similarity and L2 normalization
- A deterministic stdlib-only HashEmbedder fallback
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(slots=True)
class Memory:
    """A single durable memory unit.

    Attributes:
        id: Unique identifier (UUID recommended).
        kind: Categorical tag, e.g., "observation", "fact", "episode", "reflection".
        text: Human-readable content.
        metadata: Arbitrary JSON-serializable payload.
        ts: Unix timestamp (seconds since epoch) of creation.
        salience: Importance weight in [0, 1]; higher = more likely to be recalled.
        vector: Optional embedding vector; if None, semantic recall falls back to text.
    """
    id: str
    kind: str
    text: str
    metadata: dict
    ts: float
    salience: float = 0.5
    vector: list[float] | None = None


@dataclass(slots=True)
class Recall:
    """A recalled memory with a blended relevance score.

    Attributes:
        memory: The retrieved Memory.
        score: Composite relevance score (weighted SUM w_sim*cosine + w_rec*recency
            + w_sal*salience); sim-dominant, can marginally exceed 1.0.
    """
    memory: Memory
    score: float


@runtime_checkable
class Embedder(Protocol):
    """Protocol for text embedding providers.

    Implementations must be deterministic for a given input to ensure
    reproducible recall across sessions.
    """
    def embed(self, text: str) -> list[float]:
        """Return a dense vector representation of `text`."""
        ...


@runtime_checkable
class LLM(Protocol):
    """Protocol for language model completion providers.

    Only used by consolidation and reflection pipelines; the core library
    operates without an LLM.
    """
    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str:
        """Generate a completion for `prompt`."""
        ...


def l2_normalize(v: list[float]) -> list[float]:
    """Return the L2-normalized vector (unit length).

    Args:
        v: Input vector.

    Returns:
        Normalized vector; zero vector returns zeros.
    """
    norm = math.sqrt(sum(x * x for x in v))
    if norm == 0.0:
        return [0.0] * len(v)
    return [x / norm for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two vectors.

    Assumes both vectors are already L2-normalized for efficiency.
    If not normalized, result is still correct but slower.

    Args:
        a: First vector.
        b: Second vector.

    Returns:
        Similarity in [-1, 1]; 1 = identical direction.
    """
    if len(a) != len(b):
        raise ValueError("Vectors must have same dimension")
    return sum(x * y for x, y in zip(a, b))


_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


class HashEmbedder:
    """Deterministic bag-of-tokens embedder using stdlib only.

    Tokenizes text, hashes each token into a fixed number of buckets,
    accumulates counts, then L2-normalizes. No external dependencies.

    Args:
        dim: Output vector dimension (default 256).
    """
    __slots__ = ("_dim",)

    def __init__(self, dim: int = 256) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self._dim = dim

    def embed(self, text: str) -> list[float]:
        """Embed `text` into a fixed-dimension vector."""
        tokens = _TOKEN_RE.findall(text.lower())
        counts = [0.0] * self._dim
        for tok in tokens:
            # Stable hash: SHA-256 truncated to bucket index
            h = hashlib.sha256(tok.encode("utf-8")).digest()
            # Use first 8 bytes as integer, modulo dim
            bucket = int.from_bytes(h[:8], "little") % self._dim
            counts[bucket] += 1.0
        return l2_normalize(counts)

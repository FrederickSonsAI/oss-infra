"""Pure scoring and ranking math.

This module knows nothing about storage or embedding. It provides cosine
similarity and a deterministic top-k ranking function with well-defined
tie-breaking.
"""

from __future__ import annotations

import math

__all__ = ["cosine", "rank"]


def cosine(a: list[float], b: list[float]) -> float:
    """Return the cosine similarity between vectors ``a`` and ``b``.

    The result lies in ``[-1.0, 1.0]``. If either vector is all zeros the
    similarity is defined as ``0.0`` (avoiding division by zero).

    Args:
        a: First vector.
        b: Second vector (must have the same length as ``a``).

    Returns:
        The cosine similarity as a float in ``[-1.0, 1.0]``.

    Raises:
        ValueError: If the vectors differ in length, or either is empty.
    """
    if not a or not b:
        raise ValueError("cosine requires non-empty vectors")
    if len(a) != len(b):
        raise ValueError(
            f"cosine requires equal-length vectors: {len(a)} != {len(b)}"
        )

    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y

    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0

    result = dot / (math.sqrt(norm_a) * math.sqrt(norm_b))

    # Guard against floating-point drift just outside the valid range.
    if result > 1.0:
        return 1.0
    if result < -1.0:
        return -1.0
    return result


def rank(
    scored: list[tuple[str, float, float, float]], k: int
) -> list[tuple[str, float]]:
    """Return the top-``k`` ``(id, similarity)`` pairs.

    Each input tuple is ``(id, similarity, recency, salience)``. Results are
    sorted by similarity descending, tie-broken by recency (newer/larger
    wins), then salience (higher wins), then id ascending. The ordering is
    fully deterministic.

    Args:
        scored: List of ``(id, similarity, recency, salience)`` tuples.
        k: Maximum number of results to return.

    Returns:
        A list of ``(id, similarity)`` pairs of length at most ``k``. If
        ``k <= 0`` an empty list is returned; if ``k`` exceeds the input
        length all entries are returned. The input is not mutated.
    """
    if k <= 0:
        return []

    # Sort a copy so the caller's list is never mutated. Sort key encodes the
    # tie-break chain: similarity desc, recency desc, salience desc, id asc.
    # Negating numeric fields lets us keep a single ascending sort while id
    # remains naturally ascending.
    ordered = sorted(
        scored,
        key=lambda item: (-item[1], -item[2], -item[3], item[0]),
    )

    return [(item[0], item[1]) for item in ordered[:k]]

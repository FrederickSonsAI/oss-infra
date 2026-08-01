"""Deterministic, dependency-free text -> vector embedder.

Same text + same dim always yields the identical unit-norm vector across
processes. Determinism comes from a stable, hash-seeded token bucketing
scheme (no RNG, no process-seeded ``hash()``). This module is the fallback
used when a caller adds raw text instead of a pre-computed vector.
"""

from __future__ import annotations

import hashlib
import math
import re

__all__ = ["hash_embed", "normalize"]

# Token pattern: contiguous alphanumeric runs, case-folded for stability.
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _stable_int(data: str) -> int:
    """Return a stable non-negative integer digest of ``data``.

    Uses BLAKE2b (stdlib ``hashlib``) so the value is identical across
    processes and Python runs, unlike the builtin ``hash`` which is
    salted per-process.
    """
    digest = hashlib.blake2b(data.encode("utf-8"), digest_size=16).digest()
    return int.from_bytes(digest, "big")


def hash_embed(text: str, dim: int) -> list[float]:
    """Map ``text`` to a length-``dim`` L2-normalized float vector.

    The mapping is deterministic: identical ``text`` and ``dim`` always
    produce the identical list, in this process and any other. Tokens are
    extracted, each is hashed into a bucket index and given a signed
    contribution, and the resulting vector is L2-normalized.

    Empty or whitespace-only ``text`` returns a length-``dim`` zero vector.

    Args:
        text: The input text to embed.
        dim: The target vector dimensionality; must be >= 1.

    Returns:
        A length-``dim`` list of floats with L2 norm ~1.0 (or all zeros
        for empty/whitespace input).

    Raises:
        ValueError: If ``dim`` < 1.
    """
    if dim < 1:
        raise ValueError("dim must be >= 1")

    vector = [0.0] * dim

    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return vector

    for token in tokens:
        h = _stable_int(token)
        # Derive a bucket and a sign from independent slices of the digest
        # so collisions in one don't force collisions in the other.
        bucket = h % dim
        sign = 1.0 if ((h >> 1) & 1) == 0 else -1.0
        vector[bucket] += sign

    return normalize(vector)


def normalize(vector: list[float]) -> list[float]:
    """Return the L2-normalized copy of ``vector``.

    An all-zero vector is returned unchanged (a fresh copy) so there is no
    division by zero.

    Args:
        vector: The vector to normalize.

    Returns:
        A new list: the L2-normalized copy, or a copy of the all-zero input.

    Raises:
        ValueError: If ``vector`` is empty.
    """
    if not vector:
        raise ValueError("vector must be non-empty")

    norm = math.sqrt(sum(component * component for component in vector))
    if norm == 0.0:
        return list(vector)

    return [component / norm for component in vector]

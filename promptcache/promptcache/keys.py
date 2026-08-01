"""Deterministic content-addressed cache-key hashing.

Pure leaf module: no in-package imports, stdlib only. Every public symbol is
pure and deterministic across processes so that an identical logical request
maps to an identical key regardless of process, host, or dict insertion order.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional

__all__ = ["make_key", "canonical_params"]


def canonical_params(params: Optional[Dict[str, Any]]) -> str:
    """Return the canonical JSON string used inside :func:`make_key`.

    Serializes ``params or {}`` with ``json.dumps`` using ``sort_keys=True`` and
    compact separators ``(",", ":")`` so that key ordering and incidental
    whitespace never affect the result. ``None`` is treated identically to an
    empty dict.

    Raises:
        TypeError: if ``params`` is not JSON-serializable.
    """
    return json.dumps(params or {}, sort_keys=True, separators=(",", ":"))


def make_key(
    model: str,
    system: Optional[str],
    prompt: str,
    params: Optional[Dict[str, Any]] = None,
) -> str:
    """Return a 64-char lowercase hex SHA-256 cache key.

    The key is the SHA-256 of the canonical serialization of
    ``(model, system or "", prompt, canonical_params(params))``. ``system=None``
    and ``system=""`` produce the same key, as do ``params=None`` and
    ``params={}``. ``params`` is order-independent because it is serialized with
    sorted keys. The function is pure and deterministic across processes.

    Args:
        model: Model identifier.
        system: Optional system prompt; ``None`` is normalized to ``""``.
        prompt: User prompt.
        params: Optional JSON-serializable parameter mapping.

    Returns:
        A 64-character lowercase hexadecimal SHA-256 digest.

    Raises:
        TypeError: if ``params`` is not JSON-serializable.
    """
    canonical = json.dumps(
        [model, system or "", prompt, canonical_params(params)],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

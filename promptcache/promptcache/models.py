"""Persisted record type and stats snapshot type for promptcache.

Pure leaf module: imports only from the Python standard library and defines
no symbols belonging to other in-package modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

__all__ = ["Record", "CacheStats"]


@dataclass(frozen=True)
class Record:
    """Immutable cached prompt/response pair.

    Attributes:
        key: Content-addressed cache key (SHA-256 hex) the record is filed under.
        model: Model identifier the response was produced for.
        system: Optional system prompt (``None`` when absent).
        prompt: User prompt text.
        params: Generation parameters; JSON-serializable mapping.
        response: The cached response text.
        created_s: Epoch seconds at write time.
    """

    key: str
    model: str
    system: "str | None"
    prompt: str
    params: Dict[str, Any]
    response: str
    created_s: float

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a plain dict with keys exactly
        ``key, model, system, prompt, params, response, created_s``.
        """
        return {
            "key": self.key,
            "model": self.model,
            "system": self.system,
            "prompt": self.prompt,
            "params": self.params,
            "response": self.response,
            "created_s": self.created_s,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Record":
        """Inverse of :meth:`to_dict`.

        Raises:
            KeyError: if any required field is missing from ``d``.
        """
        return cls(
            key=d["key"],
            model=d["model"],
            system=d["system"],
            prompt=d["prompt"],
            params=d["params"],
            response=d["response"],
            created_s=d["created_s"],
        )

    def is_expired(self, ttl_s: float, now_s: float) -> bool:
        """Return whether this record is expired at ``now_s``.

        A non-positive ``ttl_s`` means the record never expires (returns
        ``False``); otherwise the record is expired once at least ``ttl_s``
        seconds have elapsed since :attr:`created_s`.
        """
        if ttl_s <= 0:
            return False
        return (now_s - self.created_s) >= ttl_s


@dataclass(frozen=True)
class CacheStats:
    """Snapshot of cache activity plus on-disk store health.

    Attributes:
        hits: Lifetime cache hits for the live PromptCache instance.
        misses: Lifetime cache misses for the live PromptCache instance.
        puts: Lifetime put operations for the live PromptCache instance.
        live_entries: Distinct non-expired keys in the on-disk store.
        expired_entries: Distinct keys whose newest record is expired.
        corrupt_lines: Count of unparseable lines encountered in the store.
    """

    hits: int
    misses: int
    puts: int
    live_entries: int
    expired_entries: int
    corrupt_lines: int

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a plain dict with the six stat keys."""
        return {
            "hits": self.hits,
            "misses": self.misses,
            "puts": self.puts,
            "live_entries": self.live_entries,
            "expired_entries": self.expired_entries,
            "corrupt_lines": self.corrupt_lines,
        }

"""Base types and protocols for the ZeroCost Gateway."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ChatResult:
    """Result of a chat completion request."""
    text: str
    usage: dict
    cost_usd: float
    provider: str
    model: str


class ProviderError(RuntimeError):
    """Raised when a provider fails to fulfill a request."""
    pass


@runtime_checkable
class Provider(Protocol):
    """Protocol for LLM providers."""
    name: str
    cost_rank: int  # lower = cheaper; free providers = 0

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        """Execute a chat completion request."""
        ...


def messages_hash(messages: list[dict], model: str | None, **params) -> str:
    """Return a SHA-256 hex digest of the messages, model and params for caching.

    This is the canonical cache-key implementation. Router._cache_key delegates
    here so there is exactly one cache-key contract across the package.
    """
    payload = {
        "messages": messages,
        "model": model,
        "params": {k: params[k] for k in sorted(params)},
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


__all__ = ["ChatResult", "ProviderError", "Provider", "messages_hash"]

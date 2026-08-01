"""Router module for zerocost-gateway.

Provides the Router class that selects the cheapest capable provider,
with caching, quality gating, and ledger recording.
"""

from __future__ import annotations

from typing import Any

from zerocost_gateway.base import ChatResult, Provider, ProviderError, messages_hash
from zerocost_gateway.cache import Cache
from zerocost_gateway.ledger import Ledger
from zerocost_gateway.quality import acceptable

# Sentinel model id meaning "let the router/provider choose the default model".
AUTO_MODEL = "auto"


class Router:
    """Routes chat requests to providers in ascending cost order.

    Attributes:
        providers: List of Provider instances sorted by cost_rank (lowest first).
    """

    def __init__(self, providers: list[Provider], cache: "Cache | None" = None,
                 ledger: "Ledger | None" = None) -> None:
        """Initialize router. cache/ledger are opt-in (inject for production;
        omitted by default so a bare Router has no shared global state)."""
        self.providers = sorted(providers, key=lambda p: p.cost_rank)
        self._cache = cache
        self._ledger = ledger

    def _cache_key(self, messages: list[dict], **kw: Any) -> str:
        """Generate a deterministic cache key from the request.

        Delegates to the canonical zerocost_gateway.base.messages_hash so
        there is exactly one cache-key contract in the package (the original
        duplicate scheme is gone).
        """
        model = kw.pop("model", None)
        return messages_hash(messages, model, **kw)

    def route(self, messages: list[dict], **kw: Any) -> ChatResult:
        """Route request to the first provider that succeeds and passes quality gate.

        Args:
            messages: OpenAI-style message list.
            **kw: Additional chat parameters (model, max_tokens, temperature, timeout).
                model="auto" (the README-documented trigger) selects the router's
                provider order and lets each provider use its own default model;
                it is NOT passed through to the upstream API as a literal model id.

        Returns:
            ChatResult from the selected provider.

        Raises:
            ProviderError: If all providers fail or none pass the quality gate.
        """
        # "auto" means router-selection: do not forward the literal string "auto"
        # to a provider/upstream API (which would reject it). Each provider falls
        # back to its own default model.
        if kw.get("model") == AUTO_MODEL:
            kw["model"] = None

        key = self._cache_key(messages, **kw)

        # Cache lookup (best-effort)
        if self._cache is not None:
            try:
                cached = self._cache.get(key)
                if cached is not None:
                    return cached
            except Exception:
                pass

        last_error: ProviderError | None = None
        for provider in self.providers:
            try:
                result = provider.chat(messages, **kw)
            except ProviderError as e:
                last_error = e
                continue

            # Quality gate
            if not acceptable(result)[0]:
                continue

            # Record + cache (best-effort; never break routing)
            if self._ledger is not None:
                try:
                    u = getattr(result, 'usage', {}) or {}
                    self._ledger.append(provider=result.provider, model=getattr(result, 'model', ''),
                        prompt_tokens=int(u.get('prompt_tokens', 0)), completion_tokens=int(u.get('completion_tokens', 0)),
                        cost_usd=float(getattr(result, 'cost_usd', 0.0)))
                except Exception:
                    pass
            if self._cache is not None:
                try:
                    self._cache.put(key, result)
                except Exception:
                    pass
            return result

        # All providers exhausted
        raise ProviderError(
            f"All {len(self.providers)} providers failed; last error: {last_error}"
        ) from last_error

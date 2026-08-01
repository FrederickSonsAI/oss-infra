"""
tests/test_router.py

Pytest suite for zerocost_gateway.router.Router using fake in-memory providers.
"""

import pytest
from typing import Any

from zerocost_gateway.router import Router
from zerocost_gateway.providers.base import ProviderError, ChatResult


class FailingProvider:
    """Provider that always raises ProviderError."""
    name = "failing"
    cost_rank = 0

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        raise ProviderError(f"{self.name} simulated failure")


class GoodProvider:
    """Provider that returns a successful ChatResult."""
    name = "good"
    cost_rank = 1

    def __init__(self, text: str = "hello from good provider"):
        self._text = text

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        return ChatResult(
            text=self._text,
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            cost_usd=0.0,
            provider=self.name,
            model=model or "test-model",
        )


class QualityGateFailureProvider:
    """Provider that returns a result that fails the quality gate (empty text)."""
    name = "quality_fail"
    cost_rank = 0

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        return ChatResult(
            text="",  # empty text should fail quality gate
            usage={"prompt_tokens": 10, "completion_tokens": 0, "total_tokens": 10},
            cost_usd=0.0,
            provider=self.name,
            model=model or "test-model",
        )


class ExpensiveProvider:
    """Provider with higher cost_rank."""
    name = "expensive"
    cost_rank = 10

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        return ChatResult(
            text="expensive response",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            cost_usd=0.01,
            provider=self.name,
            model=model or "test-model",
        )


class CheapProvider:
    """Provider with lower cost_rank (free)."""
    name = "cheap"
    cost_rank = 0

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        return ChatResult(
            text="cheap response",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            cost_usd=0.0,
            provider=self.name,
            model=model or "test-model",
        )


def test_router_falls_back_past_failing_provider() -> None:
    """Router should skip a failing provider and succeed with the next."""
    router = Router(providers=[FailingProvider(), GoodProvider()])
    result = router.route([{"role": "user", "content": "test"}])
    assert result.provider == "good"
    assert result.text == "hello from good provider"


def test_router_rejects_quality_gate_failure() -> None:
    """Router should reject a provider that returns empty text (quality gate)."""
    router = Router(providers=[QualityGateFailureProvider(), GoodProvider()])
    result = router.route([{"role": "user", "content": "test"}])
    assert result.provider == "good"
    assert result.text == "hello from good provider"


def test_router_prefers_lower_cost_rank() -> None:
    """Router should try cheaper (lower cost_rank) providers first."""
    router = Router(providers=[ExpensiveProvider(), CheapProvider()])
    result = router.route([{"role": "user", "content": "test"}])
    assert result.provider == "cheap"
    assert result.text == "cheap response"


def test_router_raises_when_all_providers_fail() -> None:
    """Router should raise ProviderError when all providers fail."""
    router = Router(providers=[FailingProvider(), QualityGateFailureProvider()])
    with pytest.raises(ProviderError):
        router.route([{"role": "user", "content": "test"}])


def test_router_respects_model_parameter() -> None:
    """Router should pass model parameter to provider."""
    provider = GoodProvider(text="model-specific response")
    router = Router(providers=[provider])
    result = router.route([{"role": "user", "content": "test"}], model="gpt-4")
    assert result.model == "gpt-4"


def test_router_empty_providers_raises() -> None:
    """Router with no providers should raise immediately."""
    router = Router(providers=[])
    with pytest.raises(ProviderError):
        router.route([{"role": "user", "content": "test"}])

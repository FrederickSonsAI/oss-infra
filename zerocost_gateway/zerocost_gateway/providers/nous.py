"""
Nous Provider for ZeroCost Gateway.

Implements the Provider protocol using Nous Research's free inference API
(OpenAI-compatible endpoint). Cost rank 0 = free tier.
"""

from __future__ import annotations

import json
import os
import urllib.request
import urllib.error
from typing import Any

from zerocost_gateway.base import ChatResult, ProviderError


class NousProvider:
    """Provider for Nous Research free inference API."""

    name = "nous"
    cost_rank = 0
    _DEFAULT_MODEL = "nvidia/nemotron-3-ultra:free"
    _ENDPOINT = "https://inference-api.nousresearch.com/v1/chat/completions"

    def __init__(self) -> None:
        token = os.getenv("ZGW_NOUS_TOKEN")
        if not token:
            raise ProviderError("ZGW_NOUS_TOKEN environment variable not set")
        self._token = token

    def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> ChatResult:
        """Send chat completion request to Nous API."""
        payload = {
            "model": model or self._DEFAULT_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

        req = urllib.request.Request(self._ENDPOINT, data=data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise ProviderError(f"Nous API HTTP {e.code}: {body}") from e
        except urllib.error.URLError as e:
            raise ProviderError(f"Nous API network error: {e.reason}") from e
        except TimeoutError as e:
            raise ProviderError("Nous API request timed out") from e

        try:
            resp_json: dict[str, Any] = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ProviderError(f"Nous API returned invalid JSON: {e}") from e

        # OpenAI-compatible response shape
        choices = resp_json.get("choices")
        if not choices or not isinstance(choices, list):
            raise ProviderError(f"Nous API response missing choices: {resp_json}")

        first_choice = choices[0]
        message = first_choice.get("message", {})
        text = message.get("content", "")

        usage = resp_json.get("usage", {})
        # Ensure usage dict has expected keys
        usage_dict = {
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        }

        return ChatResult(
            text=text,
            usage=usage_dict,
            cost_usd=0.0,
            provider=self.name,
            model=model or self._DEFAULT_MODEL,
        )

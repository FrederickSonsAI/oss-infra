"""zgw.ledger — Cost ledger for zerocost-gateway.

Appends one JSON line per request (ts, provider, model, prompt_tokens,
completion_tokens, cost_usd) to a JSONL file. Exposes total_spend_usd() and
summary() to prove $0 spend.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LedgerEntry:
    """Single ledger entry for one request."""
    ts: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class Ledger:
    """Cost ledger writing JSONL entries to disk."""

    def __init__(self, path: str | Path | None = None) -> None:
        """Initialize ledger.

        Args:
            path: Optional path to ledger file. Defaults to ZGW_LEDGER_PATH env
                var or ~/.zgw/ledger.jsonl
        """
        if path is None:
            env_path = os.getenv("ZGW_LEDGER_PATH")
            if env_path:
                path = Path(env_path)
            else:
                home = Path.home()
                path = home / ".zgw" / "ledger.jsonl"

        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def append(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
    ) -> None:
        """Append a single request entry to the ledger.

        Args:
            provider: Provider name (e.g., "ollama", "groq").
            model: Model identifier used.
            prompt_tokens: Number of prompt tokens.
            completion_tokens: Number of completion tokens.
            cost_usd: Cost in USD for this request.
        """
        entry = LedgerEntry(
            ts=datetime.now(timezone.utc).isoformat(),
            provider=provider,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
        )
        line = json.dumps(entry.__dict__, separators=(",", ":"))
        with self._path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def total_spend_usd(self) -> float:
        """Return total spend in USD across all recorded requests."""
        total = 0.0
        if not self._path.exists():
            return total
        with self._path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    total += float(data.get("cost_usd", 0.0))
                except json.JSONDecodeError:
                    continue
        return total

    def summary(self) -> dict[str, Any]:
        """Return a summary dict with totals and per-provider breakdown."""
        total_cost = 0.0
        total_requests = 0
        total_prompt_tokens = 0
        total_completion_tokens = 0
        by_provider: dict[str, dict[str, Any]] = {}

        if not self._path.exists():
            return {
                "total_spend_usd": 0.0,
                "total_requests": 0,
                "total_prompt_tokens": 0,
                "total_completion_tokens": 0,
                "by_provider": {},
            }

        with self._path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue

                cost = float(data.get("cost_usd", 0.0))
                provider = data.get("provider", "unknown")
                prompt = int(data.get("prompt_tokens", 0))
                completion = int(data.get("completion_tokens", 0))

                total_cost += cost
                total_requests += 1
                total_prompt_tokens += prompt
                total_completion_tokens += completion

                if provider not in by_provider:
                    by_provider[provider] = {
                        "requests": 0,
                        "cost_usd": 0.0,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                    }
                p = by_provider[provider]
                p["requests"] += 1
                p["cost_usd"] += cost
                p["prompt_tokens"] += prompt
                p["completion_tokens"] += completion

        return {
            "total_spend_usd": total_cost,
            "total_requests": total_requests,
            "total_prompt_tokens": total_prompt_tokens,
            "total_completion_tokens": total_completion_tokens,
            "by_provider": by_provider,
        }

    def prove_zero_spend(self) -> bool:
        """Return True if total spend is exactly $0.00."""
        return abs(self.total_spend_usd()) < 1e-9

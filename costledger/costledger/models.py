"""Persisted record type (:class:`Entry`) and the budget exception
(:class:`CapExceeded`).

Leaf module — it imports nothing from within the ``costledger`` package and
relies only on the Python standard library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

__all__ = ["Entry", "CapExceeded"]


@dataclass(frozen=True)
class Entry:
    """One recorded LLM call.

    Attributes:
        model: Name of the model that served the call.
        prompt_tokens: Number of prompt (input) tokens.
        completion_tokens: Number of completion (output) tokens.
        cost: USD cost of the call.
        timestamp: ISO-8601 UTC timestamp with offset.

    Instances are immutable (``frozen=True``).
    """

    model: str
    prompt_tokens: int
    completion_tokens: int
    cost: float
    timestamp: str

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serializable dict.

        The returned mapping has keys exactly ``model``, ``prompt_tokens``,
        ``completion_tokens``, ``cost``, and ``timestamp``.
        """
        return {
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost": self.cost,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Entry":
        """Inverse of :meth:`to_dict`.

        Raises:
            KeyError: If any required key is missing from ``d``.
        """
        return cls(
            model=d["model"],
            prompt_tokens=d["prompt_tokens"],
            completion_tokens=d["completion_tokens"],
            cost=d["cost"],
            timestamp=d["timestamp"],
        )


class CapExceeded(Exception):
    """Raised before a call that would breach a configured spend cap.

    Attributes:
        cap_kind: Which cap was breached — one of ``"daily"`` or ``"total"``.
        cap: The configured cap value, in USD.
        current: Spend already recorded against that cap, in USD.
        projected: ``current`` plus the estimated cost of the pending call.

    The exception message includes all four values.
    """

    def __init__(
        self, cap_kind: str, cap: float, current: float, projected: float
    ) -> None:
        self.cap_kind = cap_kind
        self.cap = cap
        self.current = current
        self.projected = projected
        super().__init__(
            f"{cap_kind} cap exceeded: cap={cap}, current={current}, "
            f"projected={projected}"
        )

"""Per-model rate table type and the pure cost calculation.

Leaf module: imports nothing in-package (stdlib only).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

__all__ = ["Rate", "RateTable", "compute_cost"]


@dataclass(frozen=True)
class Rate:
    """USD cost per 1,000 prompt tokens and per 1,000 completion tokens.

    Immutable.
    """

    prompt_per_1k: float
    completion_per_1k: float


#: Type alias: mapping of model name -> :class:`Rate`.
RateTable = Dict[str, Rate]


def compute_cost(rate: Rate, prompt_tokens: int, completion_tokens: int) -> float:
    """Return the USD cost of a single call, rounded to 6 decimal places.

    The cost is::

        prompt_tokens / 1000 * rate.prompt_per_1k
        + completion_tokens / 1000 * rate.completion_per_1k

    rounded to 6 decimal places.

    Args:
        rate: Per-model rate to apply.
        prompt_tokens: Number of prompt tokens consumed (non-negative).
        completion_tokens: Number of completion tokens produced (non-negative).

    Returns:
        The computed cost in USD, rounded to 6 decimal places.

    Raises:
        ValueError: If either token count is negative.
    """
    if prompt_tokens < 0:
        raise ValueError(f"prompt_tokens must be non-negative, got {prompt_tokens}")
    if completion_tokens < 0:
        raise ValueError(
            f"completion_tokens must be non-negative, got {completion_tokens}"
        )

    cost = (
        prompt_tokens / 1000 * rate.prompt_per_1k
        + completion_tokens / 1000 * rate.completion_per_1k
    )
    return round(cost, 6)

"""Pure delay-schedule computation for retrykit.

Exponential backoff with a max-delay clamp and optional full-jitter.
Deterministic given an injected :class:`random.Random` instance.
"""

from __future__ import annotations

import dataclasses
import random

__all__ = ["compute_delay", "BackoffPolicy"]


def compute_delay(
    attempt: int,
    *,
    base: float = 0.1,
    factor: float = 2.0,
    max_delay: float = 30.0,
    jitter: float = 0.0,
    rng: random.Random | None = None,
) -> float:
    """Delay (in seconds) to wait *before* the 1-based ``attempt``.

    ``attempt == 1`` is the first try and always returns ``0.0`` (no wait).
    For ``attempt >= 2`` the raw delay is ``base * (factor ** (attempt - 2))``,
    clamped to ``max_delay``. When ``jitter > 0`` a full-jitter sample is drawn
    uniformly from ``[clamped * (1 - jitter), clamped]`` using ``rng`` (or the
    module-global random source when ``rng`` is ``None``). The result is never
    negative.

    :param attempt: 1-based attempt number.
    :param base: Base delay in seconds for the first retry (attempt 2).
    :param factor: Exponential growth multiplier per attempt.
    :param max_delay: Upper bound for the (pre-jitter) delay.
    :param jitter: Jitter fraction in ``[0, 1]``; ``0`` disables jitter.
    :param rng: Optional injected RNG for deterministic jitter.
    :returns: The non-negative delay in seconds.
    """
    if attempt <= 1:
        return 0.0

    raw = base * (factor ** (attempt - 2))
    clamped = raw if raw < max_delay else max_delay
    if clamped < 0.0:
        clamped = 0.0

    if jitter > 0.0:
        source = rng if rng is not None else random
        low = clamped * (1.0 - jitter)
        if low < 0.0:
            low = 0.0
        value = source.uniform(low, clamped)
        return value if value >= 0.0 else 0.0

    return clamped


@dataclasses.dataclass(frozen=True)
class BackoffPolicy:
    """Immutable bundle of backoff parameters.

    Validates its fields on construction and delegates the actual schedule
    computation to :func:`compute_delay`.
    """

    base: float = 0.1
    factor: float = 2.0
    max_delay: float = 30.0
    jitter: float = 0.0

    def __post_init__(self) -> None:
        if self.base < 0:
            raise ValueError("base must be >= 0")
        if self.factor < 1:
            raise ValueError("factor must be >= 1")
        if self.max_delay < 0:
            raise ValueError("max_delay must be >= 0")
        if not (0.0 <= self.jitter <= 1.0):
            raise ValueError("jitter must be between 0 and 1 inclusive")

    def delay_for(self, attempt: int, *, rng: random.Random | None = None) -> float:
        """Return the delay before ``attempt`` using this policy's fields.

        :param attempt: 1-based attempt number.
        :param rng: Optional injected RNG for deterministic jitter.
        :returns: The non-negative delay in seconds.
        """
        return compute_delay(
            attempt,
            base=self.base,
            factor=self.factor,
            max_delay=self.max_delay,
            jitter=self.jitter,
            rng=rng,
        )

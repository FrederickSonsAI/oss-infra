"""Continuous token-bucket rate limiter.

This module implements :class:`TokenBucket`, a classic token-bucket limiter that
refills fractionally and continuously over time. Tokens accrue at ``rate`` per
second and are capped at ``capacity``; every operation first refills the bucket
to "now" using a monotonic, injectable clock, then reads or consumes against the
refilled level.

The shared ``acquire`` / ``wait_time`` / ``guard`` protocol and the locking that
makes acquisition atomic live in :class:`tokenbucket.base.Limiter`. This module
supplies only the bucket-specific state and the protected hooks that base's
template methods call (always while holding ``self._lock``):

* :meth:`TokenBucket._refill` -- advance the token level to the current time.
* :meth:`TokenBucket._available` -- current tokens (post-refill) as a float.
* :meth:`TokenBucket._consume` -- spend ``n`` tokens if present, else report no.
* :meth:`TokenBucket._wait_time_for` -- seconds until ``n`` tokens are available.

The public :meth:`TokenBucket.tokens` snapshot is also provided, satisfying the
abstract method declared on :class:`~tokenbucket.base.Limiter`.
"""

from __future__ import annotations

import math
import time
from typing import Callable

from tokenbucket import base
from tokenbucket.errors import ConfigError

__all__ = ["TokenBucket"]


def _check_positive_finite(value: float, name: str) -> float:
    """Validate that ``value`` is a strictly positive, finite real number.

    Args:
        value: The candidate number to validate.
        name: Human-readable parameter name, used in the error message.

    Returns:
        ``value`` coerced to :class:`float`.

    Raises:
        ConfigError: If ``value`` is not a number, is ``NaN``, is infinite, or
            is not strictly greater than zero.
    """
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be a real number, got {value!r}") from exc
    if math.isnan(num):
        raise ConfigError(f"{name} must not be NaN")
    if math.isinf(num):
        raise ConfigError(f"{name} must be finite, got {num!r}")
    if num <= 0.0:
        raise ConfigError(f"{name} must be positive, got {num!r}")
    return num


class TokenBucket(base.Limiter):
    """Token-bucket limiter with continuous fractional refill.

    On every operation the bucket is refilled to the current time as
    ``min(capacity, tokens + elapsed * rate)`` -- accrual is linear in elapsed
    time and never exceeds ``capacity``. Acquiring ``n`` permits succeeds only
    when at least ``n`` tokens are present after refilling, and spends exactly
    ``n``.

    Thread safety is provided by the lock established by the base class; all
    state mutation happens through the protected hooks invoked under that lock.
    """

    def __init__(
        self,
        rate: float,
        capacity: float,
        *,
        initial: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the token bucket.

        Args:
            rate: Token replenishment rate in tokens per second. Must be a
                strictly positive, finite number.
            capacity: Maximum number of tokens the bucket can hold. Must be a
                strictly positive, finite number.
            initial: Starting token count. Defaults to ``capacity`` (a full
                bucket). Any supplied value is clamped to ``[0, capacity]``.
            clock: Zero-argument callable returning a monotonically
                non-decreasing time in seconds. Defaults to
                :func:`time.monotonic`. Injectable for testing.

        Raises:
            ConfigError: If ``rate`` or ``capacity`` is non-positive, ``NaN``,
                or infinite, or if ``initial`` is ``NaN`` or infinite.
        """
        super().__init__()
        self._rate: float = _check_positive_finite(rate, "rate")
        self._capacity: float = _check_positive_finite(capacity, "capacity")

        if initial is None:
            tokens = self._capacity
        else:
            try:
                tokens = float(initial)
            except (TypeError, ValueError) as exc:
                raise ConfigError(
                    f"initial must be a real number, got {initial!r}"
                ) from exc
            if math.isnan(tokens):
                raise ConfigError("initial must not be NaN")
            if math.isinf(tokens):
                raise ConfigError(f"initial must be finite, got {tokens!r}")
            # Clamp into the valid range rather than rejecting out-of-range.
            tokens = max(0.0, min(self._capacity, tokens))

        self._clock: Callable[[], float] = clock
        self._tokens: float = tokens
        self._last: float = self._clock()

    # -- Bucket-specific protected hooks (called under self._lock by base) ----

    def _refill(self) -> None:
        """Advance the token level to the current clock time.

        Adds ``elapsed * rate`` tokens, capped at ``capacity``, and records the
        new timestamp. A non-increasing clock reading contributes no tokens.
        Must be called while holding ``self._lock``.
        """
        now = self._clock()
        elapsed = now - self._last
        if elapsed > 0.0:
            self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
            self._last = now

    def _available(self) -> float:
        """Return the current token count after refilling to now.

        Must be called while holding ``self._lock``.
        """
        self._refill()
        return self._tokens

    def _consume(self, n: float) -> bool:
        """Attempt to spend ``n`` tokens.

        Refills first, then deducts ``n`` only if at least ``n`` are present.
        Must be called while holding ``self._lock``.

        Args:
            n: Number of permits to consume (already validated by the caller).

        Returns:
            ``True`` if the permits were spent, ``False`` if insufficient.
        """
        self._refill()
        if self._tokens >= n:
            self._tokens -= n
            return True
        return False

    def _wait_time_for(self, n: float) -> float:
        """Return seconds until ``n`` permits would be available.

        Refills first; returns ``0.0`` when ``n`` permits are already present,
        otherwise ``(n - tokens) / rate``. Pure read -- spends nothing. Must be
        called while holding ``self._lock``.

        Args:
            n: Number of permits desired (already validated by the caller).

        Returns:
            Non-negative seconds to wait.
        """
        self._refill()
        deficit = n - self._tokens
        if deficit <= 0.0:
            return 0.0
        return deficit / self._rate

    # -- Protected hooks required by base.Limiter (run under self._lock) -------

    def _capacity_limit(self) -> float:
        """Largest satisfiable request: the bucket capacity (lock held)."""
        return self._capacity

    def _wait_time_locked(self, n: int) -> float:
        """Seconds until ``n`` permits could be granted; ``0.0`` now (lock held)."""
        return self._wait_time_for(n)

    def _consume_locked(self, n: int) -> None:
        """Spend ``n`` permits unconditionally (lock held, availability known).

        The base class only calls this after a locked :meth:`_wait_time_for`
        check has confirmed the permits are present, so the deduction always
        succeeds. ``_consume`` re-checks and deducts; its boolean result is
        ``True`` here by construction.
        """
        self._consume(n)

    # -- Public protocol ------------------------------------------------------

    def tokens(self) -> float:
        """Return the available token count after refilling to the present.

        A side-effect-free snapshot (apart from the internal refill bookkeeping,
        which never changes the observable level for a fixed clock reading): two
        consecutive calls with no intervening acquisition and no clock advance
        return the same value.

        Returns:
            The current number of available tokens as a float.
        """
        with self._lock:
            return self._available()

    @property
    def rate(self) -> float:
        """Read-only token replenishment rate in tokens per second."""
        return self._rate

    @property
    def capacity(self) -> float:
        """Read-only maximum number of tokens the bucket can hold."""
        return self._capacity

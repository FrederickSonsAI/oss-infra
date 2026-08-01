"""Public facade and package entrypoint for :mod:`tokenbucket`.

:class:`RateLimiter` is the user-facing front door. It wraps a concrete
limiter -- a :class:`~tokenbucket.bucket.TokenBucket` by default, or a
:class:`~tokenbucket.sliding.SlidingWindow` via the
:meth:`RateLimiter.sliding_window` classmethod -- and delegates the entire
:class:`~tokenbucket.base.Limiter` protocol
(:meth:`acquire`/:meth:`wait_time`/:meth:`guard`/:meth:`tokens`) to it.

The facade is itself a :class:`~tokenbucket.base.Limiter` subclass, so it
satisfies ``isinstance(x, base.Limiter)`` while keeping its backing strategy a
private implementation detail exposed only through the read-only
:attr:`RateLimiter.strategy` string.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from tokenbucket import base
from tokenbucket import bucket
from tokenbucket import sliding
from tokenbucket.errors import ConfigError  # noqa: F401  (re-export convenience)

__all__ = ["RateLimiter"]


class RateLimiter(base.Limiter):
    """User-facing rate-limiter facade delegating to a concrete strategy.

    By default a :class:`RateLimiter` wraps a
    :class:`~tokenbucket.bucket.TokenBucket` built from ``rate`` and
    ``capacity``. Use the :meth:`token_bucket` or :meth:`sliding_window`
    classmethods to choose a strategy explicitly. Every limiter operation is
    forwarded verbatim to the wrapped limiter, so all thread-safety,
    validation, and blocking semantics are exactly those of the backing
    implementation.
    """

    def __init__(
        self,
        rate: float,
        capacity: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Build a token-bucket-backed rate limiter.

        Args:
            rate: Token replenishment rate in tokens per second. Must be a
                strictly positive, finite number.
            capacity: Maximum number of tokens held. Must be a strictly
                positive, finite number.
            clock: Zero-argument monotonic clock in seconds. Defaults to
                :func:`time.monotonic`. Injectable for testing.

        Raises:
            ConfigError: If ``rate`` or ``capacity`` is invalid (delegated to
                :class:`~tokenbucket.bucket.TokenBucket`).
        """
        super().__init__()
        self._limiter: base.Limiter = bucket.TokenBucket(
            rate, capacity, clock=clock
        )
        self._strategy: str = "token_bucket"

    # -- alternate constructors ----------------------------------------------

    @classmethod
    def token_bucket(
        cls,
        rate: float,
        capacity: float,
        *,
        initial: Optional[float] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> "RateLimiter":
        """Construct a token-bucket-backed :class:`RateLimiter`.

        Args:
            rate: Token replenishment rate in tokens per second (> 0, finite).
            capacity: Maximum tokens held (> 0, finite).
            initial: Starting token count; defaults to a full bucket and is
                clamped to ``[0, capacity]``.
            clock: Monotonic clock callable. Defaults to :func:`time.monotonic`.

        Returns:
            A :class:`RateLimiter` whose :attr:`strategy` is ``"token_bucket"``.

        Raises:
            ConfigError: On invalid ``rate``/``capacity``/``initial``.
        """
        self = cls.__new__(cls)
        base.Limiter.__init__(self)
        self._limiter = bucket.TokenBucket(
            rate, capacity, initial=initial, clock=clock
        )
        self._strategy = "token_bucket"
        return self

    @classmethod
    def sliding_window(
        cls,
        capacity: int,
        window: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> "RateLimiter":
        """Construct a sliding-window-backed :class:`RateLimiter`.

        Args:
            capacity: Maximum permits allowed in any trailing ``window``
                (positive integer).
            window: Trailing window length in seconds (> 0, finite).
            clock: Monotonic clock callable. Defaults to :func:`time.monotonic`.

        Returns:
            A :class:`RateLimiter` whose :attr:`strategy` is
            ``"sliding_window"``.

        Raises:
            ConfigError: On invalid ``capacity``/``window``.
        """
        self = cls.__new__(cls)
        base.Limiter.__init__(self)
        self._limiter = sliding.SlidingWindow(capacity, window, clock=clock)
        self._strategy = "sliding_window"
        return self

    # -- delegated protocol ---------------------------------------------------

    def acquire(
        self,
        n: int = 1,
        *,
        blocking: bool = False,
        timeout: Optional[float] = None,
    ) -> bool:
        """Delegate to the wrapped limiter's :meth:`Limiter.acquire`."""
        return self._limiter.acquire(n, blocking=blocking, timeout=timeout)

    def wait_time(self, n: int = 1) -> float:
        """Delegate to the wrapped limiter's :meth:`Limiter.wait_time`."""
        return self._limiter.wait_time(n)

    def guard(
        self,
        n: int = 1,
        *,
        timeout: Optional[float] = None,
    ) -> base.AcquireGuard:
        """Delegate to the wrapped limiter's :meth:`Limiter.guard`.

        The returned :class:`~tokenbucket.base.AcquireGuard` is bound to the
        wrapped limiter, so entering it acquires permits from -- and on exit
        spends them against -- the backing strategy directly.
        """
        return self._limiter.guard(n, timeout=timeout)

    def tokens(self) -> float:
        """Delegate to the wrapped limiter's :meth:`Limiter.tokens`."""
        return self._limiter.tokens()

    # -- abstract hooks required by base.Limiter (forward to the wrapped one) --

    def _capacity_limit(self) -> float:
        """Forward the capacity bound to the wrapped limiter (lock held)."""
        return self._limiter._capacity_limit()

    def _wait_time_locked(self, n: int) -> float:
        """Forward the locked wait-time computation to the wrapped limiter."""
        return self._limiter._wait_time_locked(n)

    def _consume_locked(self, n: int) -> None:
        """Forward the locked consume to the wrapped limiter."""
        self._limiter._consume_locked(n)

    # -- introspection --------------------------------------------------------

    @property
    def strategy(self) -> str:
        """Read-only backing strategy: ``"token_bucket"`` or ``"sliding_window"``."""
        return self._strategy

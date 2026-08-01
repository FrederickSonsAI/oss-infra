"""Sliding-window-counter rate limiter.

This module implements :class:`SlidingWindow`, a limiter that admits at most
``capacity`` permits within any trailing ``window`` seconds. It records the
monotonic timestamp of every granted permit in a :class:`collections.deque`
and lazily expires entries older than ``now - window`` at the start of each
operation, so the count of live timestamps is always the number of permits
spent in the current trailing window.

The shared ``acquire`` / ``wait_time`` / ``guard`` protocol and the locking
that makes acquisition atomic live in :class:`tokenbucket.base.Limiter`. This
module supplies only the window-specific state and the protected hooks that
base's template methods invoke -- always while holding ``self._lock``:

``_capacity_limit()``
    The largest satisfiable request: ``capacity`` permits.
``_wait_time_locked(n)``
    Seconds until ``n`` permits could be granted; ``0.0`` when available now.
``_consume_locked(n)``
    Record ``n`` permit timestamps at the current clock reading.

The public :meth:`SlidingWindow.tokens` snapshot is also provided, satisfying
the abstract method declared on :class:`~tokenbucket.base.Limiter`.
"""

from __future__ import annotations

import collections
import math
import time
from typing import Callable, Deque

from tokenbucket import base
from tokenbucket.errors import ConfigError

__all__ = ["SlidingWindow"]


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


def _check_positive_int(value: int, name: str) -> int:
    """Validate that ``value`` is a strictly positive integer.

    Booleans are rejected: ``bool`` is an ``int`` subclass, but ``True`` /
    ``False`` are never a meaningful capacity.

    Args:
        value: The candidate to validate.
        name: Human-readable parameter name, used in the error message.

    Returns:
        ``value`` unchanged once validated.

    Raises:
        ConfigError: If ``value`` is not an integer or is not strictly
            greater than zero.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{name} must be a positive integer, got {value!r}")
    if value <= 0:
        raise ConfigError(f"{name} must be positive, got {value!r}")
    return value


class SlidingWindow(base.Limiter):
    """Sliding-window-counter limiter.

    Grants at most ``capacity`` permits in any trailing ``window`` seconds.
    Each granted permit's monotonic timestamp is kept in a deque; entries
    older than ``now - window`` are expired (popped from the left) at the start
    of every operation, so the deque length is exactly the permits spent in the
    live window. A request for ``n`` permits is satisfiable when
    ``capacity - len(live) >= n``.

    Thread safety is provided by the lock established by the base class; all
    state mutation happens through the protected hooks invoked under that lock.
    """

    def __init__(
        self,
        capacity: int,
        window: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize the sliding-window limiter.

        Args:
            capacity: Maximum number of permits grantable in any trailing
                ``window`` seconds. Must be a strictly positive integer.
            window: Length of the trailing window in seconds. Must be a
                strictly positive, finite number.
            clock: Zero-argument callable returning a monotonically
                non-decreasing time in seconds. Defaults to
                :func:`time.monotonic`. Injectable for testing.

        Raises:
            ConfigError: If ``capacity`` is not a positive integer, or if
                ``window`` is non-positive, ``NaN``, or infinite.
        """
        super().__init__()
        self._capacity: int = _check_positive_int(capacity, "capacity")
        self._window: float = _check_positive_finite(window, "window")
        self._clock: Callable[[], float] = clock
        # Timestamps of granted permits, oldest at the left. Always kept in
        # non-decreasing order because the clock is monotonic and appends use
        # the current reading.
        self._stamps: Deque[float] = collections.deque()

    # -- Window-specific helpers (called under self._lock) --------------------

    def _expire(self, now: float) -> None:
        """Drop timestamps that have aged out of the trailing window.

        Pops from the left every timestamp at or before ``now - window``, so
        the remaining entries are exactly those still counting against the
        current window. Must be called while holding ``self._lock``.

        Args:
            now: The current clock reading, in seconds.
        """
        cutoff = now - self._window
        stamps = self._stamps
        # Entries are in non-decreasing order, so the expired ones form a left
        # prefix; stop at the first still-live timestamp.
        while stamps and stamps[0] <= cutoff:
            stamps.popleft()

    def _available_locked(self) -> int:
        """Return remaining permits in the current window (lock held).

        Expires aged-out timestamps against the present clock reading, then
        returns ``capacity - live``. Never negative.
        """
        self._expire(self._clock())
        return self._capacity - len(self._stamps)

    # -- Protected hooks required by base.Limiter (run under self._lock) -------

    def _capacity_limit(self) -> float:
        """Largest satisfiable request: the window capacity.

        Returned as a value comparable against an integer permit count; a
        request exceeding this is rejected up front by the base class as
        unsatisfiable. Must be called while holding ``self._lock``.
        """
        return self._capacity

    def _wait_time_locked(self, n: int) -> float:
        """Return seconds until ``n`` permits could be granted (lock held).

        Expires aged-out timestamps first. Returns ``0.0`` when at least ``n``
        permits are free now. Otherwise the request needs ``deficit = n -
        free`` slots to open up; slots free in timestamp order, so the wait is
        until the ``deficit``-th oldest live timestamp leaves the window --
        ``(stamp + window) - now`` for ``stamp = stamps[deficit - 1]``. A pure
        read: it spends nothing.

        Args:
            n: Number of permits desired (already validated by the caller as a
                positive integer not exceeding capacity).

        Returns:
            Non-negative seconds to wait.
        """
        now = self._clock()
        self._expire(now)
        free = self._capacity - len(self._stamps)
        deficit = n - free
        if deficit <= 0:
            return 0.0
        # The ``deficit``-th oldest live timestamp must expire to free enough
        # room. ``deficit`` is in ``[1, len(self._stamps)]`` because
        # ``n <= capacity`` and ``free = capacity - len(stamps)`` together give
        # ``deficit = n - free <= len(stamps)``.
        target = self._stamps[deficit - 1]
        wait = (target + self._window) - now
        return wait if wait > 0.0 else 0.0

    def _consume_locked(self, n: int) -> None:
        """Record ``n`` permit timestamps at the current clock reading.

        Called only after a locked check has confirmed ``n`` permits are
        available, so it appends unconditionally. All ``n`` timestamps share
        the single current reading, preserving non-decreasing deque order.
        Must be called while holding ``self._lock``.

        Args:
            n: Number of permits to spend (already validated and confirmed
                available by the base class).
        """
        now = self._clock()
        # Expire first so a stale prefix never pads the live count; this keeps
        # the deque bounded and the ordering invariant intact.
        self._expire(now)
        self._stamps.extend([now] * n)

    # -- Public protocol ------------------------------------------------------

    def tokens(self) -> float:
        """Return remaining permits in the current window as a float.

        Expires aged-out timestamps against the present clock reading, then
        reports ``capacity - live``. A side-effect-free snapshot apart from the
        internal expiry bookkeeping, which never changes the observable count
        for a fixed clock reading: two consecutive calls with no intervening
        acquisition and no clock advance return the same value.

        Returns:
            The number of permits still available in the trailing window.
        """
        with self._lock:
            return float(self._available_locked())

    @property
    def capacity(self) -> int:
        """Read-only maximum number of permits per trailing window."""
        return self._capacity

    @property
    def window(self) -> float:
        """Read-only length of the trailing window in seconds."""
        return self._window

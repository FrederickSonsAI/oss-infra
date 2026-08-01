"""Thread-safe circuit breaker state machine.

Implements the classic three-state breaker:

    CLOSED      -- calls flow normally; consecutive failures are counted.
    OPEN        -- calls are rejected; entered after ``failure_threshold``
                   consecutive failures. Stays OPEN until ``reset_timeout``
                   seconds elapse since the breaker opened.
    HALF_OPEN   -- a single probe call is permitted once the timeout elapses.
                   A success closes the breaker; a failure re-opens it and
                   restarts the timeout.

All state mutations are guarded by a :class:`threading.Lock`.
"""

from __future__ import annotations

import enum
import threading
import time
import typing

from retrykit.errors import CircuitOpenError

__all__ = ["BreakerState", "CircuitBreaker"]


class BreakerState(enum.Enum):
    """Enumeration of circuit-breaker states."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """A simple thread-safe circuit breaker.

    The breaker opens after ``failure_threshold`` consecutive failures. While
    OPEN, :meth:`allow` returns ``False`` and :meth:`before_call` raises
    :class:`~retrykit.errors.CircuitOpenError`. Once ``reset_timeout`` seconds
    have elapsed since the breaker opened, the breaker reports
    :attr:`BreakerState.HALF_OPEN` and permits exactly one probe call.

    A successful probe (:meth:`record_success`) closes the breaker and resets
    the failure count; a failed probe (:meth:`record_failure`) re-opens it and
    restarts the timeout.

    Args:
        failure_threshold: Number of consecutive failures that trips the
            breaker. Must be ``>= 1``.
        reset_timeout: Seconds the breaker stays OPEN before permitting a
            probe. Must be ``>= 0``.
        time_func: Monotonic-ish clock returning a float, injected for testing.
            Defaults to :func:`time.monotonic`.

    Raises:
        ValueError: If ``failure_threshold < 1`` or ``reset_timeout < 0``.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        reset_timeout: float = 30.0,
        time_func: typing.Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if reset_timeout < 0:
            raise ValueError("reset_timeout must be >= 0")

        self._failure_threshold: int = failure_threshold
        self._reset_timeout: float = reset_timeout
        self._time_func: typing.Callable[[], float] = time_func

        self._lock = threading.Lock()
        self._state: BreakerState = BreakerState.CLOSED
        self._failure_count: int = 0
        # Time at which the breaker last entered the OPEN state.
        self._opened_at: float = 0.0

    # -- internal helpers (must be called while holding ``self._lock``) ------

    def _effective_state_locked(self) -> BreakerState:
        """Return the current state, accounting for elapsed reset timeout.

        If the breaker is OPEN and ``reset_timeout`` has elapsed, this reports
        HALF_OPEN without mutating the stored state. Callers that act on the
        probe must perform their own transitions.
        """
        if self._state is BreakerState.OPEN:
            elapsed = self._time_func() - self._opened_at
            if elapsed >= self._reset_timeout:
                return BreakerState.HALF_OPEN
        return self._state

    def _retry_after_locked(self) -> float:
        """Seconds remaining until a probe is permitted (>= 0.0)."""
        elapsed = self._time_func() - self._opened_at
        remaining = self._reset_timeout - elapsed
        return remaining if remaining > 0.0 else 0.0

    # -- public read-only properties -----------------------------------------

    @property
    def state(self) -> BreakerState:
        """The current breaker state (reports HALF_OPEN once timeout elapses)."""
        with self._lock:
            effective = self._effective_state_locked()
            if effective is BreakerState.HALF_OPEN:
                # Promote the stored state so a probe is genuinely allowed.
                self._state = BreakerState.HALF_OPEN
            return self._state

    @property
    def failure_count(self) -> int:
        """The number of consecutive failures currently recorded."""
        with self._lock:
            return self._failure_count

    # -- gating --------------------------------------------------------------

    def allow(self) -> bool:
        """Return whether a call is currently permitted.

        Returns ``True`` when CLOSED or when a HALF_OPEN probe is permitted,
        ``False`` while OPEN and the reset timeout has not yet elapsed.
        """
        with self._lock:
            effective = self._effective_state_locked()
            if effective is BreakerState.HALF_OPEN:
                self._state = BreakerState.HALF_OPEN
                return True
            return effective is not BreakerState.OPEN

    def before_call(self) -> None:
        """Gate a call, raising if the breaker is OPEN.

        Raises:
            CircuitOpenError: If the breaker is OPEN and the reset timeout has
                not yet elapsed. ``retry_after`` carries the remaining seconds.
        """
        with self._lock:
            effective = self._effective_state_locked()
            if effective is BreakerState.OPEN:
                raise CircuitOpenError(self._retry_after_locked())
            if effective is BreakerState.HALF_OPEN:
                self._state = BreakerState.HALF_OPEN

    # -- transitions ---------------------------------------------------------

    def record_success(self) -> None:
        """Record a successful call; closes the breaker and clears failures."""
        with self._lock:
            self._state = BreakerState.CLOSED
            self._failure_count = 0

    def record_failure(self) -> None:
        """Record a failed call, driving CLOSED/HALF_OPEN -> OPEN transitions.

        In CLOSED, increments the failure count and opens the breaker once it
        reaches ``failure_threshold``. In HALF_OPEN, immediately re-opens the
        breaker and restarts the reset timeout.
        """
        with self._lock:
            # Resolve HALF_OPEN view first: a failure during a probe re-opens.
            effective = self._effective_state_locked()
            if effective is BreakerState.HALF_OPEN:
                self._failure_count += 1
                self._state = BreakerState.OPEN
                self._opened_at = self._time_func()
                return

            self._failure_count += 1
            if self._failure_count >= self._failure_threshold:
                self._state = BreakerState.OPEN
                self._opened_at = self._time_func()

    def reset(self) -> None:
        """Force the breaker back to a fresh CLOSED state."""
        with self._lock:
            self._state = BreakerState.CLOSED
            self._failure_count = 0
            self._opened_at = 0.0

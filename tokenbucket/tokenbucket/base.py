"""Shared limiter ABC and the :class:`AcquireGuard` context manager.

This module defines the common protocol every concrete limiter implements --
:meth:`Limiter.acquire`, :meth:`Limiter.wait_time`, :meth:`Limiter.guard`, and
the abstract :meth:`Limiter.tokens` -- along with the locking and
blocking-acquire machinery that concrete limiters inherit rather than
re-implement.

Concrete limiters (the token bucket, the sliding window) supply three
protected hooks that always run with ``self._lock`` held:

``_capacity_limit()``
    The largest permit count the limiter can ever satisfy. Used to reject
    unsatisfiable requests up front (Hard cap; a request larger than this would
    otherwise block forever).
``_wait_time_locked(n)``
    Seconds until ``n`` permits could be granted; ``0.0`` when available now.
``_consume_locked(n)``
    Spend ``n`` permits unconditionally. Only called after a locked check has
    confirmed the permits are available.

All validation, locking, atomic non-blocking acquire, and the blocking
sleep/retry loop live here so every limiter shares identical, audited
semantics.
"""

from __future__ import annotations

import abc
import contextlib
import threading
import time
from typing import Optional

from tokenbucket.errors import ConfigError

__all__ = ["Limiter", "AcquireGuard"]


def _validate_n(n: int, capacity_limit: float) -> int:
    """Validate a permit count ``n`` for an acquire/wait_time request.

    ``n`` must be a positive, finite integer that does not exceed the limiter's
    total capacity. Booleans are rejected (``bool`` is an ``int`` subclass, but
    ``True``/``False`` are never a meaningful permit count).

    Returns the validated integer. Raises :class:`ConfigError` otherwise.
    """
    if isinstance(n, bool) or not isinstance(n, int):
        raise ConfigError(f"n must be a positive integer, got {n!r}")
    if n <= 0:
        raise ConfigError(f"n must be positive, got {n!r}")
    # ``n`` is a Python int -- always finite -- so only the capacity bound
    # remains. ``capacity_limit`` may be a float (token bucket) or int
    # (sliding window); compare numerically.
    if n > capacity_limit:
        raise ConfigError(
            f"n={n} exceeds limiter capacity {capacity_limit}; request is "
            "unsatisfiable and would block forever"
        )
    return n


class Limiter(abc.ABC):
    """Abstract base for every rate limiter in the package.

    Concrete subclasses implement the snapshot accessor :meth:`tokens` plus the
    three protected, lock-held hooks (:meth:`_capacity_limit`,
    :meth:`_wait_time_locked`, :meth:`_consume_locked`). The public
    :meth:`acquire`, :meth:`wait_time`, and :meth:`guard` methods are concrete
    and inherited, giving all limiters identical thread-safe semantics.
    """

    def __init__(self) -> None:
        """Initialise the shared reentrant lock guarding all limiter state."""
        # Reentrant so a limiter method may call another locked method without
        # deadlocking (e.g. acquire's fast path consulting wait_time logic).
        self._lock: threading.RLock = threading.RLock()

    # -- protected hooks supplied by concrete limiters (run under self._lock) --

    @abc.abstractmethod
    def _capacity_limit(self) -> float:
        """Largest permit count this limiter can ever satisfy (lock held)."""
        raise NotImplementedError

    @abc.abstractmethod
    def _wait_time_locked(self, n: int) -> float:
        """Seconds until ``n`` permits are available; ``0.0`` now (lock held)."""
        raise NotImplementedError

    @abc.abstractmethod
    def _consume_locked(self, n: int) -> None:
        """Spend ``n`` permits unconditionally (lock held, availability known)."""
        raise NotImplementedError

    # -- public abstract snapshot --

    @abc.abstractmethod
    def tokens(self) -> float:
        """Return the current available permits as a float.

        A pure snapshot: it refreshes time-based state (refill / expiry) but
        consumes nothing and has no other side effects. Two consecutive calls
        with no intervening acquire and no clock advance return the same value.
        """
        raise NotImplementedError

    # -- concrete, inherited protocol --

    def acquire(
        self,
        n: int = 1,
        *,
        blocking: bool = False,
        timeout: Optional[float] = None,
    ) -> bool:
        """Consume ``n`` permits.

        When ``blocking`` is False (the default), attempt the acquire once and
        return immediately: ``True`` if ``n`` permits were available and
        consumed, ``False`` otherwise. The check-and-consume is atomic under the
        limiter lock, so against capacity ``C`` exactly ``C`` single-permit
        acquires succeed before any refill -- no over-grant, no lost permit.

        When ``blocking`` is True, sleep until ``n`` permits become available
        and then consume them, returning ``True``. If ``timeout`` is given and
        the permits do not become available within that many seconds, return
        ``False`` without consuming anything. A request whose wait already
        exceeds ``timeout`` at call time returns ``False`` immediately.

        Raises :class:`ConfigError` if ``n`` is not a positive integer or
        exceeds the limiter's total capacity (unsatisfiable).
        """
        with self._lock:
            n = _validate_n(n, self._capacity_limit())
            wait = self._wait_time_locked(n)
            if wait <= 0.0:
                # Permits available now -- consume atomically under the lock.
                self._consume_locked(n)
                return True
            if not blocking:
                return False

        # Blocking path. We loop because the clock advances between sleeps and
        # competing threads may consume permits; each pass re-checks under the
        # lock. ``deadline`` bounds the total wait when ``timeout`` is set.
        if timeout is not None:
            deadline = time.monotonic() + timeout
        else:
            deadline = None

        while True:
            with self._lock:
                wait = self._wait_time_locked(n)
                if wait <= 0.0:
                    self._consume_locked(n)
                    return True

            now = time.monotonic()
            if deadline is not None:
                remaining = deadline - now
                if remaining <= 0.0:
                    return False
                # Never sleep past the deadline; never sleep negative.
                sleep_for = min(wait, remaining)
            else:
                sleep_for = wait

            if sleep_for > 0.0:
                time.sleep(sleep_for)

    def wait_time(self, n: int = 1) -> float:
        """Return seconds until :meth:`acquire` of ``n`` permits could succeed.

        Returns ``0.0`` when ``n`` permits are available right now. A pure read:
        it never consumes permits and leaves :meth:`tokens` unchanged.

        Raises :class:`ConfigError` if ``n`` is not a positive integer or
        exceeds the limiter's total capacity.
        """
        with self._lock:
            n = _validate_n(n, self._capacity_limit())
            wait = self._wait_time_locked(n)
        # Guard against tiny negatives from float arithmetic in subclasses.
        return wait if wait > 0.0 else 0.0

    def guard(
        self,
        n: int = 1,
        *,
        timeout: Optional[float] = None,
    ) -> "AcquireGuard":
        """Return a context manager that blocks on entry until ``n`` permits.

        Entering the returned :class:`AcquireGuard` performs a blocking acquire
        of ``n`` permits, raising :class:`TimeoutError` if ``timeout`` elapses
        first. Permits are spent, not refunded, on exit; the guard does not
        suppress exceptions raised inside the ``with`` block.
        """
        return AcquireGuard(self, n, timeout)


class AcquireGuard(contextlib.AbstractContextManager):
    """Context manager returned by :meth:`Limiter.guard`.

    On ``__enter__`` it blocks until ``n`` permits are acquired (or raises
    :class:`TimeoutError`). The permits are *spent*: ``__exit__`` does not
    refund them and does not suppress exceptions raised in the guarded block.
    """

    def __init__(
        self,
        limiter: "Limiter",
        n: int,
        timeout: Optional[float],
    ) -> None:
        """Bind to ``limiter`` with permit count ``n`` and optional ``timeout``."""
        self._limiter = limiter
        self._n = n
        self._timeout = timeout

    def __enter__(self) -> "Limiter":
        """Block until ``n`` permits are acquired; return the bound limiter.

        Raises :class:`TimeoutError` if the permits cannot be acquired within
        the guard's ``timeout`` (when one was given). Validation errors from
        the underlying limiter (:class:`ConfigError`) propagate unchanged.
        """
        acquired = self._limiter.acquire(
            self._n, blocking=True, timeout=self._timeout
        )
        if not acquired:
            raise TimeoutError(
                f"could not acquire {self._n} permit(s) within "
                f"{self._timeout} seconds"
            )
        return self._limiter

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        """Return ``False``: never suppress exceptions, never refund permits."""
        return False

"""Retry engine for retrykit.

Provides :func:`call` — a single-shot retry helper that invokes a callable up
to ``attempts`` times with exponential backoff — and :func:`retry`, a decorator
factory that wraps a function so every invocation runs through :func:`call`.

Both wire together the backoff schedule (:mod:`retrykit.backoff`), a
``retry_on`` predicate, and an optional circuit breaker
(:mod:`retrykit.breaker`).
"""

from __future__ import annotations

import functools
import random
import time
import typing

from retrykit import backoff
from retrykit import breaker as breaker_mod
from retrykit.errors import RetryError

__all__ = ["T", "call", "retry"]

T = typing.TypeVar("T")

#: Acceptable shapes for the ``retry_on`` argument: an exception class, a tuple
#: of exception classes, or a predicate ``(BaseException) -> bool``.
RetryOn = typing.Union[
    type[BaseException],
    tuple[type[BaseException], ...],
    typing.Callable[[BaseException], bool],
]


def _should_retry(retry_on: RetryOn, exc: BaseException) -> bool:
    """Decide whether ``exc`` is eligible for a retry under ``retry_on``.

    ``retry_on`` may be an exception class, a tuple of exception classes, or a
    callable predicate. For class/tuple forms the result is an ``isinstance``
    check; for the callable form the predicate's truthiness is returned.

    :param retry_on: The configured retry selector.
    :param exc: The exception raised by the wrapped callable.
    :returns: ``True`` if the exception should trigger a retry.
    """
    if isinstance(retry_on, type) or isinstance(retry_on, tuple):
        return isinstance(exc, retry_on)
    return bool(retry_on(exc))


def call(
    func: typing.Callable[..., T],
    *args: typing.Any,
    attempts: int = 3,
    retry_on: RetryOn = Exception,
    policy: backoff.BackoffPolicy | None = None,
    breaker: breaker_mod.CircuitBreaker | None = None,
    on_retry: typing.Callable[[int, BaseException, float], None] | None = None,
    sleep: typing.Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
    **kwargs: typing.Any,
) -> T:
    """Invoke ``func`` up to ``attempts`` times with backoff between tries.

    Each attempt calls ``func(*args, **kwargs)``. If it raises an exception that
    ``retry_on`` selects, the call sleeps for ``policy.delay_for(attempt)`` and
    tries again; exceptions that ``retry_on`` does not select propagate
    immediately. When all attempts are exhausted a :class:`RetryError` is raised
    (chained from the last exception).

    An optional ``breaker`` gates each attempt: :meth:`CircuitBreaker.before_call`
    runs before invoking ``func`` (and may raise
    :class:`~retrykit.errors.CircuitOpenError` without calling ``func``), and the
    breaker's success/failure is recorded around each attempt.

    :param func: The callable to invoke.
    :param args: Positional arguments forwarded to ``func``.
    :param attempts: Maximum number of attempts (``>= 1``).
    :param retry_on: Exception class, tuple of classes, or predicate selecting
        which exceptions are retried. Defaults to :class:`Exception`.
    :param policy: Backoff policy; defaults to a fresh
        :class:`~retrykit.backoff.BackoffPolicy` when ``None``.
    :param breaker: Optional circuit breaker gating each attempt.
    :param on_retry: Optional callback invoked as ``on_retry(attempt, exc, delay)``
        before each sleep (i.e. once per retry, never after the final attempt).
    :param sleep: Sleep callable; injected for testing. Defaults to
        :func:`time.sleep`.
    :param rng: Optional RNG forwarded to the backoff policy for deterministic
        jitter.
    :param kwargs: Keyword arguments forwarded to ``func``.
    :returns: The value returned by the first successful ``func`` invocation.
    :raises RetryError: When all attempts are exhausted.
    :raises CircuitOpenError: When ``breaker`` is OPEN and rejects a call.
    """
    if policy is None:
        policy = backoff.BackoffPolicy()

    last_exception: BaseException | None = None

    for attempt in range(1, attempts + 1):
        if breaker is not None:
            # May raise CircuitOpenError; that propagates without calling func.
            breaker.before_call()

        try:
            result = func(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 -- intentional broad gate
            if breaker is not None:
                breaker.record_failure()

            last_exception = exc

            if not _should_retry(retry_on, exc):
                # Non-matching exception: propagate immediately.
                raise

            if attempt >= attempts:
                # Exhausted: surface a RetryError chained from the last error.
                break

            delay = policy.delay_for(attempt + 1, rng=rng)
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            sleep(delay)
            continue
        else:
            if breaker is not None:
                breaker.record_success()
            return result

    # Loop fell through: attempts exhausted on a retryable exception.
    assert last_exception is not None  # invariant: only reached after a failure
    raise RetryError(attempts, last_exception) from last_exception


def retry(
    *,
    attempts: int = 3,
    retry_on: RetryOn = Exception,
    policy: backoff.BackoffPolicy | None = None,
    breaker: breaker_mod.CircuitBreaker | None = None,
    on_retry: typing.Callable[[int, BaseException, float], None] | None = None,
    sleep: typing.Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
) -> typing.Callable[[typing.Callable[..., T]], typing.Callable[..., T]]:
    """Decorator factory that runs each call through :func:`call`.

    The returned decorator wraps a function so that every invocation is routed
    through :func:`call` with the configured options. :func:`functools.wraps`
    preserves the wrapped function's metadata (``__name__``, ``__doc__``, etc.).

    A provided ``breaker`` instance is shared across all calls of the decorated
    function, so its state persists between invocations.

    :param attempts: Maximum number of attempts per invocation.
    :param retry_on: Exception class, tuple of classes, or predicate selecting
        which exceptions are retried.
    :param policy: Backoff policy applied to every invocation.
    :param breaker: Optional circuit breaker shared across all invocations.
    :param on_retry: Optional ``(attempt, exc, delay)`` callback.
    :param sleep: Sleep callable; injected for testing.
    :param rng: Optional RNG for deterministic jitter.
    :returns: A decorator that wraps a callable in the configured retry loop.
    """

    def decorator(func: typing.Callable[..., T]) -> typing.Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args: typing.Any, **kwargs: typing.Any) -> T:
            return call(
                func,
                *args,
                attempts=attempts,
                retry_on=retry_on,
                policy=policy,
                breaker=breaker,
                on_retry=on_retry,
                sleep=sleep,
                rng=rng,
                **kwargs,
            )

        return wrapper

    return decorator

"""retrykit — small stdlib-only retry/backoff/circuit-breaker toolkit.

Facade module. This is the single public import surface: it re-exports the
public symbols from the owning submodules and owns no logic of its own. Each
re-exported name is the *same object* as defined in its owning module.
"""

from __future__ import annotations

from retrykit.errors import CircuitOpenError, RetryError
from retrykit.backoff import BackoffPolicy, compute_delay
from retrykit.breaker import BreakerState, CircuitBreaker
from retrykit.core import call, retry

__all__ = [
    "retry",
    "call",
    "BackoffPolicy",
    "compute_delay",
    "CircuitBreaker",
    "BreakerState",
    "RetryError",
    "CircuitOpenError",
]

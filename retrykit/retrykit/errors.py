"""Exception types raised by the retrykit package.

Leaf module: no intra-package imports.
"""

from __future__ import annotations

__all__ = ["RetryError", "CircuitOpenError"]


class RetryError(Exception):
    """Raised when all retry attempts are exhausted.

    Carries the number of attempts made and the last exception that was
    raised by the wrapped callable. The instance is chained (``raise ... from``)
    from that last exception by the retry engine.

    Attributes:
        attempts: The total number of attempts that were made.
        last_exception: The final exception raised before giving up.
    """

    def __init__(self, attempts: int, last_exception: BaseException) -> None:
        self.attempts: int = attempts
        self.last_exception: BaseException = last_exception
        super().__init__(
            f"all {attempts} attempt(s) failed; "
            f"last exception: {last_exception!r}"
        )


class CircuitOpenError(Exception):
    """Raised when a call is rejected because the circuit breaker is OPEN.

    Carries the number of seconds until the breaker will next permit a probe
    call (i.e. transition to HALF_OPEN).

    Attributes:
        retry_after: Seconds until the next probe is allowed.
    """

    def __init__(self, retry_after: float) -> None:
        self.retry_after: float = retry_after
        super().__init__(
            f"circuit breaker is OPEN; retry after {retry_after:.3f}s"
        )

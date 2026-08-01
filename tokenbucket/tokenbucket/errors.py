"""Exception types for the :mod:`tokenbucket` package.

This is a leaf module: it owns every exception class the package raises and
performs no intra-package imports. Both concrete limiters and the public
:class:`~tokenbucket.limiter.RateLimiter` facade import their error types from
here, keeping the dependency graph acyclic.
"""

from __future__ import annotations

__all__ = ["RateLimitError", "ConfigError"]


class RateLimitError(Exception):
    """Base class for all :mod:`tokenbucket` package errors.

    Catch this to handle any error raised by the package, regardless of the
    specific failure mode. Subclasses narrow the cause.
    """


class ConfigError(RateLimitError):
    """Raised for invalid configuration or request parameters.

    Constructors raise this for a non-positive, ``NaN``, or infinite ``rate``,
    ``capacity``, or ``window``. The ``acquire`` and ``wait_time`` methods raise
    it for an invalid permit count ``n`` -- non-positive, ``NaN``, infinite, or a
    value exceeding the limiter's total capacity (an unsatisfiable request that
    would otherwise block forever).
    """

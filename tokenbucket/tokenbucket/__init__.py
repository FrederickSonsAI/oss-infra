"""``tokenbucket`` -- stdlib-only, single-process thread-safe rate limiting.

Two independent algorithms (a continuous token bucket and a sliding-window
counter) behind a common :class:`~tokenbucket.base.Limiter` protocol, plus the
user-facing :class:`~tokenbucket.limiter.RateLimiter` facade and a
context-manager guard.

Public entrypoint: :class:`tokenbucket.RateLimiter`.
"""

from __future__ import annotations

from tokenbucket.errors import RateLimitError, ConfigError
from tokenbucket.bucket import TokenBucket
from tokenbucket.sliding import SlidingWindow
from tokenbucket.limiter import RateLimiter

__all__ = [
    "RateLimiter",
    "TokenBucket",
    "SlidingWindow",
    "RateLimitError",
    "ConfigError",
]

"""Exception types shared package-wide.

Leaf module: imports nothing from the package itself (stdlib only).
"""

from __future__ import annotations

__all__ = ["JsonlStoreError", "CorruptRecordError"]


class JsonlStoreError(Exception):
    """Base class for all package errors."""


class CorruptRecordError(JsonlStoreError):
    """Raised when a stored line is not valid JSON or not a JSON object.

    Carries the 1-based ``lineno`` of the offending line and the ``raw``
    text of that line so callers can locate and inspect the corruption.
    """

    def __init__(self, lineno: int, raw: str) -> None:
        self.lineno: int = lineno
        self.raw: str = raw
        super().__init__(
            f"corrupt record at line {lineno}: {raw!r}"
        )

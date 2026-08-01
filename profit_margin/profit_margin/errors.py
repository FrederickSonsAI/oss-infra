"""Exception types for profit_margin. Owning module for all package errors.

Leaf module: no intra-package imports.
"""


class MarginError(ValueError):
    """Base class for all profit_margin errors."""


class InvalidInputError(MarginError):
    """Raised when an input is missing, the wrong type, or out of range."""


class UnsolvableError(MarginError):
    """Raised when the requested price/margin/markup is mathematically
    impossible (e.g. 100%+ margin, or a price that forces a negative cost)."""

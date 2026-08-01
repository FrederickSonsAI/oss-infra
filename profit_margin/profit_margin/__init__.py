"""profit_margin — stdlib-only margin/markup calculator (integer-cents-safe).

Public surface: MarginCalc, plus the error types for callers that want to
catch failures precisely.
"""
from profit_margin.facade import MarginCalc
from profit_margin.errors import (
    MarginError,
    InvalidInputError,
    UnsolvableError,
)

__all__ = [
    "MarginCalc",
    "MarginError",
    "InvalidInputError",
    "UnsolvableError",
]

__version__ = "1.0.0"

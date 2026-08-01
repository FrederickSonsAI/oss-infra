"""Custom exceptions for unit conversion errors."""

class UnitConversionError(Exception):
    """Base exception for all unit conversion errors."""
    pass


class UnknownUnitError(UnitConversionError):
    """Raised when a unit string is not recognized in the registry."""
    pass


class IncompatibleUnitsError(UnitConversionError):
    """Raised when converting between units of different categories (e.g., length to weight)."""
    pass

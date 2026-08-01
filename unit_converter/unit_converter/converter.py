from unit_converter.registry import (
    get_unit_definition,
    validate_units_compatible,
    list_all_units,
    list_units_by_category,
)
from unit_converter.exceptions import (
    UnitConversionError,
    UnknownUnitError,
    IncompatibleUnitsError,
)


class UnitConverter:
    """Stateless unit converter.

    Use UnitConverter().convert(value, from_unit, to_unit) for conversions.
    units() returns all known units. units_by_category() returns categorized mapping.
    """

    def __init__(self) -> None:
        """Initialize the converter. Stateless, no configuration needed."""

    def convert(self, value: float, from_unit: str, to_unit: str) -> float:
        """Convert a value from one unit to another.

        Args:
            value: The numeric value to convert.
            from_unit: Source unit string (case-insensitive).
            to_unit: Target unit string (case-insensitive).

        Returns:
            The converted value as a float.

        Raises:
            UnknownUnitError: If either unit is not recognized.
            IncompatibleUnitsError: If units belong to different categories.
        """
        from_def, to_def = validate_units_compatible(from_unit, to_unit)

        # Convert from source unit to base unit
        if callable(from_def.to_base):
            base_value = from_def.to_base(value)
        else:
            base_value = value * from_def.to_base

        # Convert from base unit to target unit
        if callable(to_def.from_base):
            result = to_def.from_base(base_value)
        else:
            result = base_value * to_def.from_base

        return result

    def units(self) -> list[str]:
        """Return a sorted list of all known unit strings.

        Returns:
            List of unit names (e.g., ['meter', 'kilogram', 'celsius', ...]).
        """
        return list_all_units()

    def units_by_category(self) -> dict[str, list[str]]:
        """Return a mapping of category name to sorted list of unit strings.

        Returns:
            Dict with keys 'LENGTH', 'WEIGHT', 'TEMPERATURE', 'VOLUME' mapping to unit lists.
        """
        return list_units_by_category()

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable

from unit_converter.exceptions import IncompatibleUnitsError, UnknownUnitError


class UnitCategory(Enum):
    """Enumeration of supported unit categories: LENGTH, WEIGHT, TEMPERATURE, VOLUME."""
    LENGTH = "LENGTH"
    WEIGHT = "WEIGHT"
    TEMPERATURE = "TEMPERATURE"
    VOLUME = "VOLUME"


@dataclass(frozen=True)
class UnitDefinition:
    """Immutable definition of a unit: its category and conversion callables to/from the category's base unit."""
    name: str
    category: UnitCategory
    to_base: float | Callable[[float], float]
    from_base: float | Callable[[float], float]


# Internal registry mapping lowercase unit strings to UnitDefinition
_UNIT_REGISTRY: dict[str, UnitDefinition] = {
    # LENGTH (base: meter)
    "meter": UnitDefinition("meter", UnitCategory.LENGTH, 1.0, 1.0),
    "metre": UnitDefinition("metre", UnitCategory.LENGTH, 1.0, 1.0),
    "kilometer": UnitDefinition("kilometer", UnitCategory.LENGTH, 1000.0, 0.001),
    "kilometre": UnitDefinition("kilometre", UnitCategory.LENGTH, 1000.0, 0.001),
    "mile": UnitDefinition("mile", UnitCategory.LENGTH, 1609.344, 1 / 1609.344),
    "yard": UnitDefinition("yard", UnitCategory.LENGTH, 0.9144, 1 / 0.9144),
    "foot": UnitDefinition("foot", UnitCategory.LENGTH, 0.3048, 1 / 0.3048),
    "inch": UnitDefinition("inch", UnitCategory.LENGTH, 0.0254, 1 / 0.0254),
    "centimeter": UnitDefinition("centimeter", UnitCategory.LENGTH, 0.01, 100.0),
    "centimetre": UnitDefinition("centimetre", UnitCategory.LENGTH, 0.01, 100.0),
    "millimeter": UnitDefinition("millimeter", UnitCategory.LENGTH, 0.001, 1000.0),
    "millimetre": UnitDefinition("millimetre", UnitCategory.LENGTH, 0.001, 1000.0),

    # WEIGHT (base: gram)
    "gram": UnitDefinition("gram", UnitCategory.WEIGHT, 1.0, 1.0),
    "kilogram": UnitDefinition("kilogram", UnitCategory.WEIGHT, 1000.0, 0.001),
    "pound": UnitDefinition("pound", UnitCategory.WEIGHT, 453.59237, 1 / 453.59237),
    "ounce": UnitDefinition("ounce", UnitCategory.WEIGHT, 28.349523125, 1 / 28.349523125),
    "ton": UnitDefinition("ton", UnitCategory.WEIGHT, 907184.74, 1 / 907184.74),
    "tonne": UnitDefinition("tonne", UnitCategory.WEIGHT, 1_000_000.0, 1 / 1_000_000.0),

    # TEMPERATURE (base: celsius)
    "celsius": UnitDefinition("celsius", UnitCategory.TEMPERATURE, lambda x: x, lambda x: x),
    "fahrenheit": UnitDefinition(
        "fahrenheit",
        UnitCategory.TEMPERATURE,
        lambda f: (f - 32) * 5 / 9,
        lambda c: c * 9 / 5 + 32,
    ),
    "kelvin": UnitDefinition(
        "kelvin",
        UnitCategory.TEMPERATURE,
        lambda k: k - 273.15,
        lambda c: c + 273.15,
    ),

    # VOLUME (base: liter)
    "liter": UnitDefinition("liter", UnitCategory.VOLUME, 1.0, 1.0),
    "litre": UnitDefinition("litre", UnitCategory.VOLUME, 1.0, 1.0),
    "milliliter": UnitDefinition("milliliter", UnitCategory.VOLUME, 0.001, 1000.0),
    "millilitre": UnitDefinition("millilitre", UnitCategory.VOLUME, 0.001, 1000.0),
    "gallon": UnitDefinition("gallon", UnitCategory.VOLUME, 3.785411784, 1 / 3.785411784),
    "quart": UnitDefinition("quart", UnitCategory.VOLUME, 0.946352946, 1 / 0.946352946),
    "pint": UnitDefinition("pint", UnitCategory.VOLUME, 0.473176473, 1 / 0.473176473),
    "cup": UnitDefinition("cup", UnitCategory.VOLUME, 0.2365882365, 1 / 0.2365882365),
    "fluid_ounce": UnitDefinition("fluid_ounce", UnitCategory.VOLUME, 0.0295735295625, 1 / 0.0295735295625),
}


def get_unit_definition(unit: str) -> UnitDefinition:
    """Return the UnitDefinition for a unit string (case-insensitive). Raises UnknownUnitError if not found."""
    key = unit.strip().lower()
    if key not in _UNIT_REGISTRY:
        raise UnknownUnitError(f"Unknown unit: '{unit}'")
    return _UNIT_REGISTRY[key]


def validate_units_compatible(from_unit: str, to_unit: str) -> tuple[UnitDefinition, UnitDefinition]:
    """Validate both units exist and share the same category. Returns their definitions. Raises UnknownUnitError or IncompatibleUnitsError."""
    from_def = get_unit_definition(from_unit)
    to_def = get_unit_definition(to_unit)
    if from_def.category != to_def.category:
        raise IncompatibleUnitsError(
            f"Cannot convert between incompatible categories: {from_def.category.value} and {to_def.category.value}"
        )
    return from_def, to_def


def list_all_units() -> list[str]:
    """Return sorted list of all known unit strings."""
    return sorted(_UNIT_REGISTRY.keys())


def list_units_by_category() -> dict[str, list[str]]:
    """Return mapping of category name to sorted list of unit strings in that category."""
    result: dict[str, list[str]] = {cat.value: [] for cat in UnitCategory}
    for unit_name, definition in _UNIT_REGISTRY.items():
        result[definition.category.value].append(unit_name)
    for cat in result:
        result[cat].sort()
    return result

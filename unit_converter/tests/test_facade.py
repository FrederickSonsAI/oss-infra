"""End-to-end tests for unit_converter.converter.UnitConverter."""

from unit_converter import UnitConverter
from unit_converter.exceptions import IncompatibleUnitsError, UnknownUnitError


def test_convert_meter_to_kilometer():
    converter = UnitConverter()
    result = converter.convert(1, "meter", "kilometer")
    assert result == 0.001


def test_convert_gram_to_kilogram():
    converter = UnitConverter()
    result = converter.convert(1000, "gram", "kilogram")
    assert result == 1.0


def test_convert_celsius_to_fahrenheit_zero():
    converter = UnitConverter()
    result = converter.convert(0, "celsius", "fahrenheit")
    assert result == 32.0


def test_convert_fahrenheit_to_celsius_freezing():
    converter = UnitConverter()
    result = converter.convert(32, "fahrenheit", "celsius")
    assert result == 0.0


def test_convert_liter_to_milliliter():
    converter = UnitConverter()
    result = converter.convert(1, "liter", "milliliter")
    assert result == 1000.0


def test_convert_mile_to_kilometer_approx():
    converter = UnitConverter()
    result = converter.convert(1, "mile", "kilometer")
    expected = 1.609344
    assert abs(result - expected) < 1e-9


def test_convert_pound_to_kilogram_approx():
    converter = UnitConverter()
    result = converter.convert(1, "pound", "kilogram")
    expected = 0.45359237
    assert abs(result - expected) < 1e-9


def test_units_contains_expected_units():
    converter = UnitConverter()
    units = converter.units()
    assert isinstance(units, list)
    assert "meter" in units
    assert "kilogram" in units
    assert "celsius" in units
    assert "liter" in units


def test_units_by_category_has_expected_keys():
    converter = UnitConverter()
    categories = converter.units_by_category()
    assert isinstance(categories, dict)
    expected_keys = {"LENGTH", "WEIGHT", "TEMPERATURE", "VOLUME"}
    assert set(categories.keys()) == expected_keys
    for key in expected_keys:
        assert isinstance(categories[key], list)
        assert len(categories[key]) > 0


def test_convert_incompatible_units_raises():
    converter = UnitConverter()
    try:
        converter.convert(1, "meter", "kilogram")
        assert False, "Expected IncompatibleUnitsError"
    except IncompatibleUnitsError:
        pass


def test_convert_unknown_to_unit_raises():
    converter = UnitConverter()
    try:
        converter.convert(1, "meter", "foo")
        assert False, "Expected UnknownUnitError"
    except UnknownUnitError:
        pass


def test_convert_unknown_from_unit_raises():
    converter = UnitConverter()
    try:
        converter.convert(1, "foo", "meter")
        assert False, "Expected UnknownUnitError"
    except UnknownUnitError:
        pass


def test_conversions_are_deterministic():
    converter = UnitConverter()
    args = (42.5, "mile", "kilometer")
    results = [converter.convert(*args) for _ in range(10)]
    assert all(r == results[0] for r in results)


def test_temperature_formulas_exact():
    converter = UnitConverter()

    # C -> F = C * 9/5 + 32
    c = 100.0
    f = converter.convert(c, "celsius", "fahrenheit")
    assert f == c * 9.0 / 5.0 + 32.0

    # F -> C = (F - 32) * 5/9
    f = 212.0
    c = converter.convert(f, "fahrenheit", "celsius")
    assert c == (f - 32.0) * 5.0 / 9.0

    # C -> K = C + 273.15
    c = -40.0
    k = converter.convert(c, "celsius", "kelvin")
    assert k == c + 273.15

    # K -> C = K - 273.15
    k = 300.0
    c = converter.convert(k, "kelvin", "celsius")
    assert c == k - 273.15


def test_temperature_roundtrip_identity():
    converter = UnitConverter()
    test_values = [-273.15, -40.0, 0.0, 37.0, 100.0, 1000.0]

    for c in test_values:
        # C -> F -> C
        f = converter.convert(c, "celsius", "fahrenheit")
        c_back = converter.convert(f, "fahrenheit", "celsius")
        assert abs(c_back - c) < 1e-12

        # C -> K -> C
        k = converter.convert(c, "celsius", "kelvin")
        c_back = converter.convert(k, "kelvin", "celsius")
        assert abs(c_back - c) < 1e-12

        # F -> K -> F (via C)
        f = converter.convert(c, "celsius", "fahrenheit")
        k = converter.convert(f, "fahrenheit", "kelvin")
        f_back = converter.convert(k, "kelvin", "fahrenheit")
        assert abs(f_back - f) < 1e-12

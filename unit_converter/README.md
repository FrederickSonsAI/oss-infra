# unit_converter

Stdlib-only unit converter for length, weight, temperature, and volume, with
fail-loud errors on unknown units or cross-category conversions.

Published on PyPI as `fs-unit-converter`; the import name stays `unit_converter`.

## Install

```bash
pip install fs-unit-converter
```

## What it does

- `UnitConverter().convert(value, from_unit, to_unit)` converts a numeric
  value between two unit names (case-insensitive, leading/trailing
  whitespace stripped) and returns a `float`.
- `UnitConverter().units()` returns a sorted list of every known unit name.
- `UnitConverter().units_by_category()` returns a `dict` with keys
  `"LENGTH"`, `"WEIGHT"`, `"TEMPERATURE"`, `"VOLUME"`, each mapping to a
  sorted list of unit names in that category.
- Converting between units in different categories (e.g. `meter` to
  `kilogram`) raises `IncompatibleUnitsError`. An unrecognized unit name on
  either side raises `UnknownUnitError`. Both subclass `UnitConversionError`.
- The converter is stateless — no configuration, no shared state between
  calls, and repeated calls with the same arguments always return the exact
  same `float`.

Zero dependencies. Everything is Python standard library (`dataclasses`,
`enum`, `typing`, `__future__.annotations`) — no network calls.

## Usage

```python
from unit_converter import UnitConverter
from unit_converter.exceptions import IncompatibleUnitsError, UnknownUnitError

converter = UnitConverter()

converter.convert(1, "meter", "kilometer")       # 0.001
converter.convert(1000, "gram", "kilogram")       # 1.0
converter.convert(0, "celsius", "fahrenheit")     # 32.0
converter.convert(1, "liter", "milliliter")       # 1000.0
converter.convert(1, "mile", "kilometer")         # ~1.609344
converter.convert(1, "pound", "kilogram")         # ~0.45359237

converter.units()               # ['celsius', 'centimeter', ..., 'yard']
converter.units_by_category()   # {'LENGTH': [...], 'WEIGHT': [...], ...}

try:
    converter.convert(1, "meter", "kilogram")
except IncompatibleUnitsError:
    print("can't convert length to weight")

try:
    converter.convert(1, "meter", "smoot")
except UnknownUnitError:
    print("unrecognized unit")
```

## Supported units

| Category | Units | Base unit |
|---|---|---|
| LENGTH | meter/metre, kilometer/kilometre, mile, yard, foot, inch, centimeter/centimetre, millimeter/millimetre | meter |
| WEIGHT | gram, kilogram, pound, ounce, ton, tonne | gram |
| TEMPERATURE | celsius, fahrenheit, kelvin | celsius |
| VOLUME | liter/litre, milliliter/millilitre, gallon, quart, pint, cup, fluid_ounce | liter |

All conversion factors are standard (e.g. 1 mile = 1609.344 m, 1 pound =
453.59237 g, 1 US gallon = 3.785411784 L). Temperature uses the exact
formulas `F = C * 9/5 + 32`, `C = (F - 32) * 5/9`, `K = C + 273.15`.

`ton` here is the short/US ton (907184.74 g); `tonne` is the metric tonne
(1,000,000 g, i.e. 1000 kg).

## Known limitations

- No currency, area, speed, data-size, or pressure units — only the four
  categories listed above.
- `UnitConverter.__init__()` takes no arguments; there is no way to register
  a custom unit or category without editing the package's internal registry.

## Tests

`tests/test_facade.py` is a pytest-discoverable test file with 15 tests
covering the behavioral spec above: each documented conversion example,
exact temperature formulas, round-trip identity (C→F→C, C→K→C, F→K→F) to
floating-point tolerance, the `units()` / `units_by_category()` contents,
both error types, and determinism across repeated calls. This package ships
as a faithful transcription of its internal source and existing test file;
while preparing this release the shipped test suite was also run locally
(Python 3.12 + pytest) against the exact files in this package: 15 passed /
0 failed.

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

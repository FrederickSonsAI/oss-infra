# profit_margin

Stdlib-only margin/markup calculator, integer-cents-safe. Anchor on a cost,
give it exactly one of price / margin / markup, and it solves the rest —
plus an optional breakeven-units figure if you supply fixed costs.

Published on PyPI as `fs-profit-margin`; the import name stays `profit_margin`.

## Install

```bash
pip install fs-profit-margin
```

## What it does

```python
MarginCalc(cost).from_price(price, fixed_costs=None)       -> dict
MarginCalc(cost).from_margin(margin_pct, fixed_costs=None) -> dict
MarginCalc(cost).from_markup(markup_pct, fixed_costs=None) -> dict
```

- All dollar inputs (`cost`, `price`, `fixed_costs`) accept `int`, `float`,
  `str`, or `Decimal` and are converted to an `int` number of cents
  internally — no binary-float drift on money (`$0.10 + $0.20` style
  artifacts never leak into the result).
- **Margin** is on the sell price: `margin_pct = profit / price * 100`.
- **Markup** is on the cost: `markup_pct = profit / cost * 100`.
- The inverse solves are `price = cost / (1 - margin/100)` and
  `price = cost * (1 + markup/100)`.
- `breakeven_units = ceil(fixed_costs / profit)` — only present in the
  result dict when `fixed_costs` is passed.
- Every value that would be a fabricated or undefined number raises an
  exception instead: negative or non-finite money/percent, `bool` passed
  where money/a percent is expected, a margin `>= 100` (implies infinite
  price), a markup `<= -100` (implies a zero/negative price), a breakeven
  request when per-unit profit is `<= 0`, or a markup request against zero
  cost with a non-zero price (undefined base). All of these subclass
  `MarginError`, which subclasses `ValueError`.

Zero dependencies. Everything is Python standard library (`decimal`, `math`)
— no network calls, no global state.

## Usage

```python
from profit_margin import MarginCalc

# Cost $60.00, price $100.00, fixed costs $1,000.00
result = MarginCalc("60.00").from_price("100.00", fixed_costs="1000.00")
print(result)
# {
#     "cost": 6000,
#     "price": 10000,
#     "profit": 4000,
#     "margin_pct": 40.0,
#     "markup_pct": 66.6667,
#     "breakeven_units": 25,
#     "cost_dollars": "60.00",
#     "price_dollars": "100.00",
#     "profit_dollars": "40.00",
# }
```

Check: profit $40 = $100 − $60. Margin 40% = 40/100. Markup 66.6667% = 40/60.
Breakeven 25 = ceil($1000 / $40). `from_margin(40)` and `from_markup(66.6667)`
called on the same $60 cost both reconstruct the same $100 price.

### Output dict

| key | type | meaning |
|---|---|---|
| `cost` | int cents | input cost |
| `price` | int cents | sell price |
| `profit` | int cents | `price - cost` |
| `margin_pct` | float | `profit / price * 100`, rounded to 4 decimal places |
| `markup_pct` | float | `profit / cost * 100`, rounded to 4 decimal places |
| `breakeven_units` | int | `ceil(fixed_costs / profit)` — only present when `fixed_costs` is given |
| `cost_dollars` / `price_dollars` / `profit_dollars` | str | `"60.00"`-style formatting |

### Errors

```python
from profit_margin import MarginCalc, InvalidInputError, UnsolvableError

MarginCalc(-5)                          # InvalidInputError: negative cost
MarginCalc(60).from_margin(100)         # UnsolvableError: 100%+ margin is infinite price
MarginCalc(60).from_markup(-100)        # UnsolvableError: -100%+ markup is a zero/negative price
MarginCalc(100).from_price(100, fixed_costs=500)  # UnsolvableError: zero profit, can't break even
MarginCalc(0).from_price(50)            # UnsolvableError: markup undefined at zero cost
```

## Known limitations

- Only handles a single cost/price/margin/markup relationship per call — no
  multi-item or bulk pricing, no tax, no currency conversion.
- Rounding is `ROUND_HALF_UP` to the cent (and to 4 decimal places for
  percentages); if your accounting convention needs a different rounding
  mode, apply it to the output yourself.
- `breakeven_units` assumes a constant per-unit profit; it does not model
  variable costs that change with volume.

## Tests

`tests/test_facade.py` is a pytest-based test file with 16 tests: an
import-all sanity check across every submodule, the worked $60→$100 example
(including all three solve directions round-tripping to the same price),
integer-cents float-drift avoidance, breakeven (including a rounds-up case),
the absent-key behavior when `fixed_costs` is omitted, and one test per
fail-loud condition described above. A prior internal verification run
against this same source is documented as 16 passed / 0 failed. While
preparing this release the shipped test suite was also run locally
(Python 3.12 + pytest) against the exact files in this package, independently
confirming 16 passed / 0 failed.

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

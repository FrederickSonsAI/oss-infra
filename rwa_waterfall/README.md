# rwa_waterfall

A stdlib-only, integer-cents distribution-waterfall engine. Give it an
ordered list of tiers and an amount to distribute, and it walks the tiers in
order — return of capital, preferred return, GP carry, pro-rata sweep —
clamping every claim to what's actually left, and returns the exact per-tier
allocation plus a plain-English summary.

Published on PyPI as `fs-rwa-waterfall`; the import name stays `rwa_waterfall`.

**This models a simplified single-period waterfall and is not advice.** See
[Scope and disclaimer](#scope-and-disclaimer) below — read it before relying
on any output for a real decision.

## Install

```bash
pip install fs-rwa-waterfall
```

## What it does

- `Waterfall(tiers, lp_split=80, gp_split=20)` parses and validates every
  tier spec once at construction. `tiers` is an ordered list of dicts (or
  `Tier` objects); `lp_split`/`gp_split` must be ints in `[0, 100]` summing
  to `100`.
- `Waterfall.distribute(amount)` runs the waterfall over `amount` integer
  cents and returns a JSON-serializable `dict`.
- `Waterfall.distribute_result(amount)` runs the same computation and returns
  the frozen `WaterfallResult` dataclass instead, for callers who want
  objects rather than a dict.
- Every monetary value crossing the public API — `distributable`, tier `cap`,
  tier `hurdle`, every `amount` in the result — is an **integer number of
  cents**. No float is ever stored in a result. `bool` is explicitly rejected
  everywhere an int is required (`True == 1` doesn't sneak past validation).
- All math is integer arithmetic (a `Decimal`-routed floor for float
  `rate_pct` inputs, otherwise exact `//` floor division), so
  `sum(allocation amounts) + remainder == distributable` holds **exactly**
  for any valid input — no cent is ever created or lost. The one odd
  leftover cent from an lp/gp split always lands on GP.
- Identical inputs always produce an identical result (deterministic).
- Invalid input fails loud: `CentsError` (a `ValueError` subclass) for a bad
  cents/split value, `TierError` (also a `ValueError` subclass) for a bad
  tier spec — never a silently wrong number.

Zero dependencies. Everything is Python standard library (`dataclasses`,
`decimal`, `math`, `collections.abc`, `typing`, `__future__.annotations`) —
no network calls, no global state.

## Tier types

| `type` | claims | required / optional fields |
|---|---|---|
| `return_of_capital` | a fixed amount, `cap` cents (its principal), clamped to whatever remains | `cap` (required) |
| `pref` | `rate_pct` percent of the **original** distributable pool, then further capped by `hurdle` and/or `cap` if given (the tighter one binds) | `rate_pct` (required), `hurdle` (optional), `cap` (optional) |
| `carry` | `rate_pct` percent of the pool that **remains** at that point in the cascade, capped by `cap` if given | `rate_pct` (required), `cap` (optional) |
| `pro_rata` | everything that remains, or `cap` if that's smaller (a capped sweep) | `cap` (optional) |

`pref`'s percent base is the *original* pool; `carry`'s percent base is
whatever is *left* when that tier runs — this is intentional, not a bug:
pref is a return on the whole deal, carry is a cut of what's left after
earlier tiers have already claimed their share.

Each tier type accepts **only** the optional fields it honors. Supplying a
field a type doesn't use — most notably `hurdle` on anything other than
`pref` — raises `TierError` at parse time rather than being silently
dropped, so a ceiling you specified is never quietly ignored.

`carry` and `pro_rata` allocations carry an lp/gp `split`; `pref` and
`return_of_capital` always report `split: None`.

## Usage

```python
from rwa_waterfall import Waterfall

wf = Waterfall(
    [
        {"name": "Capital", "type": "return_of_capital", "cap": 70000},
        {"name": "Pref 8%", "type": "pref", "rate_pct": 8},
        {"name": "Carry", "type": "carry", "rate_pct": 20},
        {"name": "Pro-rata", "type": "pro_rata"},
    ],
    lp_split=80,
    gp_split=20,
)

result = wf.distribute(100_000)   # $1,000.00 in integer cents

for alloc in result["allocations"]:
    print(alloc["name"], alloc["amount"], alloc["split"])
# Capital 70000 None
# Pref 8% 8000 None
# Carry 4400 {'lp': 3520, 'gp': 880}
# Pro-rata 17600 {'lp': 14080, 'gp': 3520}

print(result["remainder"])   # 0
print(result["summary"])
```

`result["summary"]` renders as:

```
Distributing $1,000.00 across 4 tier(s):
  Capital (Return of capital): $700.00
  Pref 8% (Preferred return): $80.00
  Carry (Carried interest): $44.00 — LP $35.20, GP $8.80
  Pro-rata (Pro-rata split): $176.00 — LP $140.80, GP $35.20
  Remainder undistributed: $0.00

DISCLAIMER: Informational and illustrative only. This is a simplified
single-period distribution-waterfall estimate and is NOT legal, tax,
securities, accounting, or investment advice. ...
```

The dict returned by `distribute()` has this shape:

```python
{
    "distributable": 100000,
    "allocations": [
        {"name": "Capital", "type": "return_of_capital", "amount": 70000, "split": None},
        {"name": "Pref 8%", "type": "pref", "amount": 8000, "split": None},
        {"name": "Carry", "type": "carry", "amount": 4400, "split": {"lp": 3520, "gp": 880}},
        {"name": "Pro-rata", "type": "pro_rata", "amount": 17600, "split": {"lp": 14080, "gp": 3520}},
    ],
    "remainder": 0,
    "summary": "Distributing $1,000.00 across 4 tier(s):\n...",
    "disclaimer": "DISCLAIMER: Informational and illustrative only. ...",
}
```

## Scope and disclaimer

This package models a **simplified single-period ("European"-style)
distribution waterfall**: tiers are applied strictly in the order you
declare them — typically return of capital, then preferred return, then GP
carry, then a pro-rata residual split. It does **not** model an IRR-based
hurdle, a GP catch-up tier, compounding or accruing preferred return, or a
clawback provision, and it does **not** validate any deal against an actual
limited-partnership or operating agreement — those governing documents
control. It is an informational, illustrative estimate only — **not** legal,
tax, securities, accounting, or investment advice. Consult qualified legal,
tax, and financial professionals before making any real distribution or
investment decision.

Every result carries this note verbatim under the `disclaimer` key (and it
is also importable directly, and appended to `summary`):

```python
from rwa_waterfall.engine import DISCLAIMER
```

## Known limitations

- No IRR-based hurdle, GP catch-up, compounding/accruing preferred return,
  or clawback — see [Scope and disclaimer](#scope-and-disclaimer).
- Single-period only: one `distribute(amount)` call is one full pass through
  the tier cascade: there is no multi-period state carried between calls.
- Does not read or validate against a real limited-partnership / operating
  agreement; the tier list you provide is taken as given.
- `rate_pct` above `100` is rejected as a likely fat-finger error, so a
  legitimate reason to exceed 100% (rare, but possible in some deal
  structures) is out of scope for this tool.

## Tests

`tests/test_facade.py` is a pytest-discoverable contract proof — 33 tests,
each mapped to a statement in the package's behavioral contract: every tier
type's claim rule, cap/hurdle clamping (including "tighter of the two
binds"), the LP/GP split and its odd-cent-to-GP rule, the exact
`sum(allocations) + remainder == distributable` invariant checked across ten
different amounts, determinism, every `CentsError`/`TierError` fail-loud
path (negative/bool amounts, an unknown tier type, a split that doesn't sum
to 100, NaN/Inf or out-of-range `rate_pct`, a ceiling field supplied on a
type that doesn't honor it), and the disclaimer's presence and content.
Verified against this exact packaged source (`pip install -e .` into a
clean virtualenv, then `pytest -q`): **33 passed, 0 failed.** (One cosmetic
docstring edit from the original source: an environment-specific command
line in a comment was generalized to a plain `pytest -q`, with no change to
any test's code or assertions.)

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

# rwa_cap_table

A stdlib-only tokenized cap-table tracker. Give it an authorized token supply,
load or add holders, transfer integer token units between them, and pull a
full ownership / dilution / concentration report as a plain dict.

Published on PyPI as `fs-rwa-cap-table`; the import name stays `rwa_cap_table`.

**This is an informational modelling tool, not advice.** See
[Scope and disclaimer](#scope-and-disclaimer) below — read it before relying
on any output for a real decision.

## Install

```bash
pip install fs-rwa-cap-table
```

## What it does

- `CapTable(total_supply)` creates an empty cap table with a fixed authorized
  supply (must be an `int >= 1`; `bool` and `float` are rejected).
- `CapTable.load(holders)` bulk-adds holders in one all-or-nothing batch — if
  any entry is invalid, or the batch would push total issued tokens above the
  authorized supply, nothing is applied and the table is left exactly as it
  was. `holders` entries can be `Holder` objects, dicts (`{"name", "tokens",
  "token_class"?, "price_cents"?}`, with `class` accepted as a legacy alias
  for `token_class`), or tuples `(name, tokens[, token_class[, price_cents]])`.
- `CapTable.add_holder(name, tokens=0, token_class="common", price_cents=None)`
  adds one new holder.
- `CapTable.transfer(frm, to, amount)` moves a positive integer number of
  tokens between two existing holders. Total issued supply never changes; a
  source holder that drops to zero balance is retained on the table.
- `CapTable.ownership_pct(name)` returns that holder's ownership percent on
  the **issued** basis (`0..100`, rounded to 6 decimal places).
- `CapTable.report(top=5)` returns a full report as a plain `dict`: per-holder
  rows, per-token-class aggregates, the top N holders by size, a
  Herfindahl-Hirschman concentration index, and the disclaimer text.
- Every mutation and lookup fails loud — invalid input raises `ValueError`,
  never a silently wrong number. `bool` and `float` are explicitly rejected
  anywhere an integer token count, supply, or transfer amount is expected
  (so `True == 1` and `100.0 == 100` can't sneak past validation), and
  `price_cents` is always kept as an `int` (never coerced to `float`).

Zero dependencies. Everything is Python standard library (`dataclasses`,
`__future__.annotations`) — no network calls, no global state.

## Usage

```python
from rwa_cap_table import CapTable

ct = CapTable(total_supply=1_000_000)
ct.load([
    {"name": "Alice", "tokens": 600_000, "class": "common"},
    {"name": "Bob", "tokens": 400_000},   # token_class omitted -> "common"
])
ct.add_holder("Carol", 0, token_class="preferred")
ct.transfer("Alice", "Carol", 100_000)

print(ct.ownership_pct("Alice"))   # 50.0

report = ct.report(top=2)
print(report["hhi"])               # concentration index, (0, 1] scale
print(report["classes"])           # per-token-class aggregates
print(report["top_holders"])       # the 2 largest holders
```

`report()` returns (values shape only — see below for exact keys):

```python
{
    "total_supply": 1000000,
    "total_issued": 1000000,
    "unissued": 0,
    "holder_count": 3,
    "holders": [...],        # OwnershipRow dicts, sorted tokens desc then name asc
    "classes": [...],        # ClassBreakdown dicts, sorted tokens desc then class asc
    "top_holders": [...],    # first N of "holders"
    "hhi": 0.34,
    "disclaimer": "Informational estimate only. ...",
}
```

## Ownership math, precisely

- **Ownership percent** (`ownership_pct`) is on the **issued** basis:
  `100.0 * tokens / total_issued`, rounded to 6 decimal places. `0.0` for an
  empty table (no issued basis to divide by).
- **Fully-diluted percent** (`fully_diluted_pct`, only present in `report()`
  holder rows) is on the **authorized-supply** basis:
  `100.0 * tokens / total_supply`. **This is not the customary corporate
  fully-diluted-equity figure** — that conventional denominator also includes
  unissued option pools, warrants, and convertible notes/SAFEs, none of which
  this package models. Read it as "issued tokens / authorized supply."
- **HHI** (`report()["hhi"]`) is `sum((ownership_pct / 100) ** 2)` over issued
  ownership fractions — range `(0.0, 1.0]`, `1.0` for one holder owning
  everything, `1/n` for `n` equal holders, `0.0` for an empty table. This is
  on a **fractional `(0, 1]` scale**, not the conventional antitrust
  `0–10000` scale — multiply by `10000` to convert if you need that
  convention.
- All list outputs (`holders`, `classes`, `top_holders`) are sorted
  deterministically: tokens descending, then name (or token class) ascending,
  so identical inputs always produce identical report output.

## Scope and disclaimer

This package models a **flat, single-period token balance table only**. It
does **not** account for option pools, warrants, convertible notes/SAFEs,
vesting schedules, par value, or a true fully-diluted share count, and it
does **not** validate securities-law compliance in any jurisdiction. It is an
informational, estimate-only modelling aid — **not** legal, tax, accounting,
securities, lending, or investment advice. Consult a qualified securities
attorney, CPA, and/or financial professional before making any real-money or
compliance decision based on its output.

Every call to `report()` includes this note verbatim under the `disclaimer`
key, and it is also importable directly:

```python
from rwa_cap_table import DISCLAIMER
```

## Known limitations

- No option pools, warrants, convertible instruments, vesting, or par value —
  see [Scope and disclaimer](#scope-and-disclaimer).
- `fully_diluted_pct` uses a narrower denominator than the term normally
  means in cap-table software; see [Ownership math](#ownership-math-precisely).
- HHI is unrounded and on a `(0, 1]` fractional scale rather than the
  conventional `0–10000` antitrust scale.
- Single-process, in-memory only — there is no persistence layer. Callers
  that need durability should serialize `report()`'s output themselves.

## Tests

`tests/test_facade.py` is a pytest-discoverable contract proof — 35 tests,
each mapped to one statement in the package's behavioral contract: ownership
and fully-diluted percent computation, HHI on 1/2/3/4-equal-holder cases,
transfer rebalancing and its failure modes, over-issuance and duplicate-name
rejection (including atomic rollback of a bad batch), determinism of sort
order, integer-cents preservation, `bool`/`float` rejection on every
integer-typed field, and the disclaimer's presence and content. Verified
against this exact packaged source (`pip install -e .` into a clean
virtualenv, then `pytest -q`): **35 passed, 0 failed.**

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

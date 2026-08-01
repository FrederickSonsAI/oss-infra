# rwa_yield_calc

A stdlib-only, integer-cents-safe yield calculator for tokenized (RWA)
fixed-income investments. Give it a principal, an annual yield rate, a
distribution frequency, and a term, and it returns the per-distribution
amount, gross and net totals, the management fee taken out, and an
effective annualized return — plus a plain-English summary.

Published on PyPI as `fs-rwa-yield-calc`; the import name stays
`rwa_yield_calc`.

**This is an estimate, not investment advice.** See
[Model and scope](#model-and-scope) below.

## Install

```bash
pip install fs-rwa-yield-calc
```

## What it does

- `RwaYield(inputs).compute()` is the single public entrypoint. `inputs` is
  either a plain dict or an `RwaInputs` instance, with keys:
  - `principal_invested` (required, numeric, `> 0`)
  - `annual_yield_pct` (required, numeric, `>= 0`)
  - `distribution_frequency` (required, one of `"monthly"`, `"quarterly"`,
    `"annual"`)
  - `term_months` (required, `int`, `> 0`, and at least one whole
    distribution period long)
  - `management_fee_pct` (optional, numeric, defaults `0.0`, must be in
    `[0, 100)`)
- The model is **simple (non-compounding) periodic income distribution**,
  the standard for tokenized fixed-income RWAs: each period pays
  `(annual_yield_pct / 100) / distributions_per_year` of the principal;
  distributions are summed to a gross total; the management fee is taken as
  a percentage of the gross total; net is what's left.
- A term that doesn't divide evenly into whole distribution periods is
  **truncated** to the whole periods that fit (e.g. 14 months at quarterly
  frequency yields 4 distributions, covering 12 of the 14 months — the
  trailing partial quarter is dropped, not paid).
- All money math is done in **integer cents** via `Decimal` with
  `ROUND_HALF_UP` at every rounding boundary — no binary-float drift. The
  public dict also surfaces the same amounts as rounded dollar floats
  (`principal_invested`, `per_distribution`, `gross_total`, etc.) alongside
  their `*_cents` integer counterparts.
- Invalid input fails loud: `ValueError` for an out-of-range or malformed
  value (non-positive principal, negative yield, unknown frequency, a fee
  outside `[0, 100)`, a term shorter than one distribution period, NaN/Inf
  anywhere numeric, an unknown input key, a positive principal that rounds
  to `$0.00`) and `TypeError` for a wrong Python type (a non-numeric
  principal/yield/fee, a non-`int` `term_months`, or a non-dict/non-`RwaInputs`
  input). `bool` values are rejected everywhere a number is expected.

Zero dependencies. Everything is Python standard library (`decimal`,
`dataclasses`, `math`) — no network calls, no global state.

## Usage

```python
from rwa_yield_calc import RwaYield

result = RwaYield({
    "principal_invested": 10000,
    "annual_yield_pct": 8.0,
    "distribution_frequency": "quarterly",
    "term_months": 12,
    "management_fee_pct": 1.0,
}).compute()

print(result["per_distribution"])     # 200.0   ($200.00 per quarter)
print(result["total_distributions"])  # 4
print(result["gross_total"])          # 800.0
print(result["management_fee_total"]) # 8.0
print(result["net_total"])            # 792.0
print(result["net_yield_pct"])        # 7.92
print(result["effective_apy_pct"])    # 7.92
print(result["summary"])
```

`result["summary"]` renders as:

```
On a $10000.00 investment yielding 8.0% per year, paid quarterly, you
receive $200.00 per distribution across 4 distributions over 12 months.
That is $800.00 gross (8.0% of principal). After a 1.0% management fee of
$8.00, you net $792.00 (7.92% of principal). That works out to a simple
(non-compounded) annualized return of 7.92% on principal. This is an
estimate, not investment advice; distributions are assumed paid out, not
reinvested.
```

`compute()` returns a plain dict with these keys: `principal_invested`,
`annual_yield_pct`, `distribution_frequency`, `term_months`,
`management_fee_pct`, `distributions_per_year`, `total_distributions`,
`per_distribution` (+ `per_distribution_cents`), `gross_total` (+
`gross_total_cents`), `management_fee_total` (+
`management_fee_total_cents`), `net_total` (+ `net_total_cents`),
`gross_yield_pct`, `net_yield_pct`, `effective_apy_pct`, and `summary`.

## Model and scope

- **Simple, non-compounding distributions only.** Each period pays a fixed
  share of the *original* principal at the stated rate — there is no
  compounding of reinvested distributions and no accrual mechanism.
- **`effective_apy_pct` is a net annualized simple return on principal over
  the realized term**, computed as
  `(net_total / principal) * (12 / term_months) * 100` — not a compounding
  APY/APR in the strict sense, and not adjusted for the time value of money
  beyond simple annualization.
- **Partial trailing periods are dropped, not pro-rated or paid.** A
  14-month term at quarterly frequency computes exactly 4 distributions
  (covering 12 months); the remaining 2 months earn nothing in this model.
- The management fee is applied once, as a flat percentage of the **gross
  total** — not per-distribution and not compounding.
- This tool produces an estimate for planning purposes. It is **not**
  investment, tax, or legal advice, and distributions are assumed to be
  paid out (not reinvested).

## Known limitations

- No compounding / reinvestment modelling — see [Model and
  scope](#model-and-scope).
- No support for variable rates, step-up schedules, or mid-term principal
  changes (redemptions, top-ups) — the principal and rate are fixed for the
  whole term.
- `distribution_frequency` is limited to exactly three values: `"monthly"`,
  `"quarterly"`, `"annual"`. There is no custom/weekly/semi-annual option.
- A positive `principal_invested` below $0.005 rounds to `$0.00` in the
  integer-cents engine and is rejected with `ValueError` rather than
  silently computing a zero yield.

## Tests

`tests/test_facade.py` is a pytest-discoverable contract proof driving the
public `RwaYield` facade end-to-end: an import-all check over every
submodule, three fully hand-checked worked examples (quarterly with a fee,
monthly with no fee over 24 months, and a single annual distribution),
integer-cents reconciliation (`gross == per_distribution × n`,
`net == gross − fee`), partial-period truncation, accepting a pre-built
`RwaInputs` instance directly, and fail-loud coverage for every invalid-input
case (non-positive principal, negative yield, unknown frequency, non-positive
or non-int term, an out-of-range or non-finite management fee, NaN/Inf
principal or yield, a sub-cent principal, an unknown input key, and a
wrong input type). Two of the fail-loud tests are `pytest.mark.parametrize`
cases (8 and 5 variants respectively), so the file's 13 test functions
expand to 24 individual pytest items when collected. Verified against this
exact packaged source (`pip install -e .` into a clean virtualenv, then
`pytest -q`): **24 passed, 0 failed.** (One cosmetic docstring edit from the
original source: an environment-specific command line in a comment was
generalized to a plain `pytest -q`, with no change to any test's code or
assertions.)

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

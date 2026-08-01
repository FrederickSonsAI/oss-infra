# business_days

A small, stdlib-only business-day calculator. Add or subtract business days
from a date, count the business days in a range, or check whether a given
date is a business day — all skipping weekends and a caller-supplied list of
holidays.

Published on PyPI as `fs-business-days`; the import name stays
`business_days`.

## Install

```bash
pip install fs-business-days
```

## What it does

- `BusinessDays(holidays=None)` builds a calculator over an optional list of
  holiday dates as ISO strings (`"YYYY-MM-DD"`). Holidays are parsed once at
  construction into an immutable set for O(1) membership checks.
- `add_days(start_iso, n)` adds `n` business days to `start_iso` and returns
  the resulting ISO date string. `n` can be negative to go backward. Weekends
  (Saturday/Sunday) and any configured holiday are skipped — they never count
  as one of the `n` days moved.
- `count_between(start_iso, end_iso)` counts business days in the half-open
  interval `[start_iso, end_iso)` — the end date itself is never counted.
  Weekends and holidays are excluded from the count. Returns `0` if
  `start_iso >= end_iso`.
- `is_business_day(iso)` returns `True` if the date is neither a weekend nor
  a configured holiday.
- All public methods take and return plain ISO `"YYYY-MM-DD"` date strings —
  no `datetime.date` objects cross the public API. An invalid date string
  raises `ValueError`.
- Fully deterministic: the same inputs always produce the same output, no
  hidden state, no I/O, no timezone handling (dates are treated as naive
  calendar dates).

Zero dependencies. Everything is Python standard library (`datetime`) — no
network calls, no external holiday data.

## Usage

```python
from business_days import BusinessDays

bd = BusinessDays(["2024-01-08"])  # Jan 8, 2024 is a holiday

bd.add_days("2024-01-05", 1)          # "2024-01-09"  (Fri -> skip weekend
                                       #  and the Mon holiday -> Tue)
bd.count_between("2024-01-01", "2024-01-08")  # 5 (Mon-Fri, weekend excluded)
bd.is_business_day("2024-01-06")      # False (Saturday)
bd.is_business_day("2024-01-08")      # False (holiday, even on a weekday)
bd.add_days("2024-01-05", -1)         # "2024-01-04" (negative n goes backward)
```

## Requires Python 3.10+

One of this package's internal type hints (`list[str] | None` in
`business_days/core.py`) uses the PEP 604 union syntax on a subscripted
generic without deferred evaluation, which only works at runtime on Python
3.10 and later — on 3.9 or earlier, `import business_days` fails with a
`TypeError` before any of the package's logic runs. `pyproject.toml` pins
`requires-python = ">=3.10"` to reflect this rather than silently allowing an
install that can't import.

## Known limitations

- No built-in holiday calendars (US federal, bank holidays, etc.) — you
  supply the holiday list yourself.
- No timezone awareness; dates are treated as plain naive calendar dates.
- `count_between` and `add_days` walk the calendar one day at a time
  internally rather than using a closed-form calculation, so very large `n`
  or very wide date ranges scale linearly with the number of calendar days
  spanned rather than the number of business days.

## Tests

`tests/test_facade.py` is a pytest-discoverable contract proof — 8 tests
driving the public `BusinessDays` facade end-to-end: adding business days
across a weekend and across a configured holiday (including the negative-`n`
backward case), counting business days across a weekend and across a
holiday (including an empty interval), and `is_business_day` returning
`False` for both a weekend day and a holiday weekday. The source and its
existing test file are transcribed unmodified. Verified against this exact
packaged source (`pip install -e .` into a clean virtualenv on Python 3.12,
then `pytest -q`): **8 passed, 0 failed.**

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

# costledger

Append-only JSONL ledger for LLM API spend, with optional daily/total USD
budget caps enforced *before* a call is recorded.

Published on PyPI as `fs-costledger`; the import name stays `costledger`.

## Install

```bash
pip install fs-costledger
```

## What it does

- `CostLedger.record(model, prompt_tokens, completion_tokens)` looks up the
  model's rate, computes USD cost, checks it against your configured caps,
  and — only if the caps allow it — appends one JSON line to the ledger file
  and returns the entry. A call that would breach a cap raises `CapExceeded`
  and writes nothing.
- `CostLedger.spent("today" | "total")` sums cost over the ledger for the
  given window.
- `CostLedger.by_model()` sums cost per model across the whole ledger.
- `CostLedger.check(estimated_cost)` runs the same cap check `record()` uses,
  without recording anything — a pre-flight check before you even call the
  model.
- Caps (`daily_cap`, `total_cap`) are optional; `None` means "no cap" for
  that dimension. Money is a `float` USD amount, rounded to 6 decimal places
  at the point of computation. Time is UTC; "today" is the current UTC
  calendar date.
- Persistence is one JSON object per line, appended and never rewritten,
  flushed and `fsync`ed before `record()` returns.

Zero dependencies. Everything is Python standard library
(`json`, `os`, `dataclasses`, `datetime`, `typing`) — no network calls, no
global state, nothing to configure beyond the arguments you pass in.

## Usage

```python
from costledger import CostLedger, Rate, CapExceeded

rates = {
    "gpt-4o-mini": Rate(prompt_per_1k=0.00015, completion_per_1k=0.0006),
}

ledger = CostLedger(
    ledger_path="llm_spend.jsonl",
    rates=rates,
    daily_cap=5.00,   # USD; None disables the cap
    total_cap=None,
)

entry = ledger.record("gpt-4o-mini", prompt_tokens=1200, completion_tokens=400)
print(entry.cost)             # 0.00042
print(ledger.spent("today"))  # 0.00042
print(ledger.by_model())      # {'gpt-4o-mini': 0.00042}

try:
    ledger.check(estimated_cost=10.00)  # pre-flight check before an expensive call
except CapExceeded as e:
    print(f"blocked: {e.cap_kind} cap ${e.cap} — current {e.current}, would hit {e.projected}")
```

An unknown model name raises `KeyError`; negative token counts raise
`ValueError`. Either way, nothing is written to the ledger — only a
successful `record()` appends a line.

## Known limitations

`spent()` — and therefore `check()`, `record()` (which calls `check()`), and
`by_model()` — re-read and re-parse the **entire** JSONL ledger file from
disk on every call. There is no in-memory cache or index; cost is O(n) in
the number of ledger lines, per call. This is fine for typical daily- or
session-scale logging volumes (hundreds to low thousands of entries), but it
will not scale to a very high-frequency ledger without a caching layer,
which does not exist yet in this package.

## Tests

`tests/test_facade.py` is a stdlib-only harness — no `pytest` import
required to read or run it directly, though it's also fully pytest-
discoverable (plain `test_*` functions, plain `assert`). 18 tests, one per
statement in the package's behavioral contract: cost computation (zero rate,
linear scaling in each token axis), `record`/`spent`/`by_model`/`check`,
both cap kinds and every attribute on `CapExceeded`, persistence across
separate `CostLedger` instances pointed at the same file, JSONL
round-tripping, and confirming a rejected call (bad tokens, unknown model,
cap breach) never appends a line.

```bash
pip install -e .
pytest -q
# or, without installing anything:
PYTHONPATH=$PWD pytest tests
# or with no test framework at all:
python3 tests/test_facade.py
```

## License

MIT — see [LICENSE](LICENSE).

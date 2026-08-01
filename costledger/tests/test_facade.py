"""End-to-end behavioral proof for the costledger package.

Stdlib-only harness (no pytest). Each test asserts one statement from the
contract's behavioral spec, exercised through the public entrypoint
``costledger.api.CostLedger`` (and the owned types it composes).

Run directly: ``python3 tests/test_facade.py`` from the package root, or via the
isolated runner that injects the package root onto ``sys.path``.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback

# Ensure the package root (parent of this tests/ dir) is importable when run
# directly as a script.
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PKG_ROOT not in sys.path:
    sys.path.insert(0, _PKG_ROOT)

from costledger.api import CostLedger
from costledger.models import CapExceeded, Entry
from costledger.rates import Rate, RateTable, compute_cost
from costledger.store import LedgerStore


# --------------------------------------------------------------------------- #
# tiny assertion helpers
# --------------------------------------------------------------------------- #
def _eq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg}: expected {b!r}, got {a!r}")


def _close(a, b, msg="", tol=1e-9):
    if abs(a - b) > tol:
        raise AssertionError(f"{msg}: expected ~{b!r}, got {a!r}")


def _raises(exc_type, fn, msg=""):
    try:
        fn()
    except exc_type as e:
        return e
    except Exception as e:  # noqa: BLE001
        raise AssertionError(
            f"{msg}: expected {exc_type.__name__}, got {type(e).__name__}: {e}"
        )
    raise AssertionError(f"{msg}: expected {exc_type.__name__}, nothing raised")


def _tmp_ledger():
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    os.remove(path)  # facade/store create on first write; start absent
    return path


def _line_count(path):
    if not os.path.exists(path):
        return 0
    with open(path, "r", encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip())


GPT_RATES: RateTable = {"gpt": Rate(0.001, 0.002)}


# --------------------------------------------------------------------------- #
# spec 1
# --------------------------------------------------------------------------- #
def test_01_record_returns_entry_with_cost():
    path = _tmp_ledger()
    led = CostLedger(path, {"gpt": Rate(0.001, 0.002)})
    entry = led.record("gpt", 1000, 1000)
    assert isinstance(entry, Entry), "record must return an Entry"
    # 1000/1000*0.001 + 1000/1000*0.002 = 0.003
    _close(entry.cost, 0.003, "spec1 cost")


# spec 2
def test_02_compute_cost_zero_and_linear():
    _close(compute_cost(Rate(0.0, 0.0), 5000, 5000), 0.0, "spec2 zero rate")
    base = compute_cost(Rate(0.001, 0.002), 1000, 1000)
    doubled = compute_cost(Rate(0.001, 0.002), 2000, 2000)
    _close(doubled, base * 2, "spec2 linear scaling")
    # independent linearity in each token axis
    p1 = compute_cost(Rate(0.001, 0.002), 1000, 0)
    p2 = compute_cost(Rate(0.001, 0.002), 3000, 0)
    _close(p2, p1 * 3, "spec2 linear prompt axis")


# spec 3
def test_03_spent_today_sums_two_calls():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    e1 = led.record("gpt", 1000, 0)   # 0.001
    e2 = led.record("gpt", 0, 1000)   # 0.002
    _close(led.spent("today"), round(e1.cost + e2.cost, 6), "spec3 today sum")


# spec 4
def test_04_spent_total_empty_is_zero():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    _eq(led.spent("total"), 0.0, "spec4 empty total")


# spec 5
def test_05_negative_prompt_tokens_raises_no_write():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    _raises(ValueError, lambda: led.record("gpt", -1, 10), "spec5 negative tokens")
    _eq(_line_count(path), 0, "spec5 no ledger line written")


# spec 6
def test_06_unknown_model_raises_no_write():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    _raises(KeyError, lambda: led.record("unknown_model", 10, 10), "spec6 unknown model")
    _eq(_line_count(path), 0, "spec6 no ledger line written")


# spec 7
def test_07_by_model_sums_per_model():
    path = _tmp_ledger()
    rates = {"gpt": Rate(0.001, 0.002), "claude": Rate(0.003, 0.004)}
    led = CostLedger(path, rates)
    led.record("gpt", 1000, 0)      # 0.001
    led.record("gpt", 1000, 0)      # 0.001
    led.record("claude", 1000, 0)   # 0.003
    bm = led.by_model()
    _eq(set(bm.keys()), {"gpt", "claude"}, "spec7 model keys")
    _close(bm["gpt"], 0.002, "spec7 gpt sum")
    _close(bm["claude"], 0.003, "spec7 claude sum")


# spec 8
def test_08_by_model_empty_is_empty_dict():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    _eq(led.by_model(), {}, "spec8 empty by_model")


# spec 9
def test_09_check_returns_none_below_caps_or_none_caps():
    path = _tmp_ledger()
    # both caps None
    led_none = CostLedger(path, GPT_RATES, daily_cap=None, total_cap=None)
    _eq(led_none.check(), None, "spec9 none caps")
    _eq(led_none.check(estimated_cost=999.0), None, "spec9 none caps with est")
    # below caps
    led = CostLedger(_tmp_ledger(), GPT_RATES, daily_cap=1.0, total_cap=1.0)
    _eq(led.check(estimated_cost=0.5), None, "spec9 below caps")


# spec 10
def test_10_check_daily_cap_exceeded():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES, daily_cap=0.001)
    led.record("gpt", 1000, 0)  # 0.001 == cap, fine
    e = _raises(CapExceeded, lambda: led.check(estimated_cost=0.0005), "spec10 daily")
    _eq(e.cap_kind, "daily", "spec10 cap_kind")


# spec 11
def test_11_check_total_cap_exceeded():
    path = _tmp_ledger()
    # no daily cap so total is the one that trips
    led = CostLedger(path, GPT_RATES, daily_cap=None, total_cap=0.001)
    led.record("gpt", 1000, 0)  # 0.001 == cap
    e = _raises(CapExceeded, lambda: led.check(estimated_cost=0.0005), "spec11 total")
    _eq(e.cap_kind, "total", "spec11 cap_kind")


# spec 12
def test_12_capexceeded_attributes():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES, daily_cap=0.001)
    led.record("gpt", 1000, 0)  # current 0.001
    e = _raises(CapExceeded, lambda: led.check(estimated_cost=0.002), "spec12")
    assert e.cap_kind in {"daily", "total"}, "spec12 cap_kind domain"
    _close(e.cap, 0.001, "spec12 cap")
    _close(e.current, 0.001, "spec12 current")
    _close(e.projected, 0.003, "spec12 projected")
    # message includes all four
    s = str(e)
    for token in ("daily", "0.001", "0.003"):
        assert token in s, f"spec12 message missing {token!r}: {s!r}"


# spec 13
def test_13_record_over_total_cap_appends_no_line():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES, total_cap=0.0015)
    led.record("gpt", 1000, 0)  # 0.001, ok
    before = _line_count(path)
    _raises(CapExceeded, lambda: led.record("gpt", 1000, 0), "spec13 over total")
    after = _line_count(path)
    _eq(after, before, "spec13 ledger length unchanged")


# spec 14
def test_14_persistence_across_instances():
    path = _tmp_ledger()
    led_a = CostLedger(path, GPT_RATES)
    led_a.record("gpt", 1000, 0)  # 0.001
    led_a.record("gpt", 0, 1000)  # 0.002
    # fresh instance, same path
    led_b = CostLedger(path, GPT_RATES)
    _close(led_b.spent("total"), 0.003, "spec14 round-trip total")


# spec 15
def test_15_store_roundtrip_value_equal():
    path = _tmp_ledger()
    store = LedgerStore(path)
    original = Entry(
        model="gpt",
        prompt_tokens=10,
        completion_tokens=20,
        cost=0.000123,
        timestamp="2026-06-06T12:00:00+00:00",
    )
    store.append(original)
    fresh = LedgerStore(path)
    out = fresh.read_all()
    _eq(len(out), 1, "spec15 one entry")
    _eq(out[0].to_dict(), original.to_dict(), "spec15 value-equal to_dict")


# spec 16
def test_16_bad_window_raises():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES)
    _raises(ValueError, lambda: led.spent("yesterday"), "spec16 yesterday")
    _raises(ValueError, lambda: led.spent("week"), "spec16 week")


# spec 17
def test_17_no_caps_never_raises():
    path = _tmp_ledger()
    led = CostLedger(path, GPT_RATES, daily_cap=None, total_cap=None)
    for _ in range(50):
        led.record("gpt", 100000, 100000)  # large, repeated
    # if we got here, nothing raised
    assert led.spent("total") > 0, "spec17 sanity: recorded spend"


# spec 18
def test_18_jsonl_invariants():
    path = _tmp_ledger()
    rates = {"gpt": Rate(0.001, 0.002), "claude": Rate(0.003, 0.004)}
    led = CostLedger(path, rates)
    n_success = 0
    led.record("gpt", 1000, 1000); n_success += 1
    led.record("claude", 500, 500); n_success += 1
    led.record("gpt", 0, 0); n_success += 1
    # a failed record (unknown model) must not add a line
    _raises(KeyError, lambda: led.record("nope", 1, 1), "spec18 fail no-write")

    with open(path, "r", encoding="utf-8") as fh:
        lines = [ln for ln in fh if ln.strip()]
    _eq(len(lines), n_success, "spec18 line count == successful records")
    expected_keys = {"model", "prompt_tokens", "completion_tokens", "cost", "timestamp"}
    for ln in lines:
        obj = json.loads(ln)
        assert isinstance(obj, dict), "spec18 each line a JSON object"
        _eq(set(obj.keys()), expected_keys, "spec18 exactly five Entry keys")


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def main() -> int:
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
        else:
            passed += 1
            print(f"ok   {name}")
    print(f"\n{passed} passed, {failed} failed, {len(tests)} total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

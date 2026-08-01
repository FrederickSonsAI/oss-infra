"""End-to-end behavioral proof for the ``tokenbucket`` package.

Stdlib-only harness (no pytest). Every one of the 12 behavioral-spec statements
is asserted through the public entrypoint ``tokenbucket.RateLimiter`` (and, where
the spec names them explicitly, ``TokenBucket`` / ``SlidingWindow`` / the error
types / ``base.Limiter``). Time is driven by an injected fake clock so the
blocking and refill/expiry paths are deterministic and fast.

Run:  env -i PATH=/usr/bin:/bin python3 tests/test_facade.py
Exit code 0 == all specs pass.
"""

from __future__ import annotations

import sys
import threading
import time
import traceback


class FakeClock:
    """A manually advanced monotonic clock for deterministic time control."""

    def __init__(self, start: float = 1000.0) -> None:
        self._t = float(start)
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._t

    def advance(self, dt: float) -> None:
        with self._lock:
            self._t += dt


# --------------------------------------------------------------------------
# Minimal test harness
# --------------------------------------------------------------------------

_RESULTS: list[tuple[str, bool, str]] = []


def check(name, fn):
    try:
        fn()
        _RESULTS.append((name, True, ""))
    except Exception:  # noqa: BLE001 -- harness records every failure literally
        _RESULTS.append((name, False, traceback.format_exc()))


def aeq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg}: {a!r} != {b!r}")


def atrue(x, msg=""):
    if not x:
        raise AssertionError(f"{msg}: expected truthy, got {x!r}")


def afalse(x, msg=""):
    if x:
        raise AssertionError(f"{msg}: expected falsy, got {x!r}")


def aclose(a, b, tol=1e-9, msg=""):
    if abs(a - b) > tol:
        raise AssertionError(f"{msg}: {a!r} not within {tol} of {b!r}")


def araises(exc, fn, msg=""):
    try:
        fn()
    except exc:
        return
    except Exception as e:  # noqa: BLE001
        raise AssertionError(f"{msg}: expected {exc.__name__}, got {type(e).__name__}: {e}")
    raise AssertionError(f"{msg}: expected {exc.__name__}, nothing raised")


# --------------------------------------------------------------------------
# Imports under test (through the entrypoint)
# --------------------------------------------------------------------------

import tokenbucket
from tokenbucket import RateLimiter, TokenBucket, SlidingWindow, ConfigError, RateLimitError
from tokenbucket import base


# --------------------------------------------------------------------------
# Spec 1: RateLimiter(10, 5) starts full; acquire(5) True, next acquire(1) False
# --------------------------------------------------------------------------

def spec1():
    clk = FakeClock()
    rl = RateLimiter(10, 5, clock=clk)
    atrue(rl.acquire(5), "acquire(5) on full bucket")
    afalse(rl.acquire(1), "acquire(1) with no refill yet")


# --------------------------------------------------------------------------
# Spec 2: advancing time adds exactly min(cap, t*rate), never exceeds capacity
# --------------------------------------------------------------------------

def spec2():
    clk = FakeClock()
    # rate=2/s, cap=10, start empty so refill math is observable.
    tb = TokenBucket(2.0, 10.0, initial=0.0, clock=clk)
    aclose(tb.tokens(), 0.0, msg="starts empty")
    clk.advance(3.0)  # +6 tokens, below cap
    aclose(tb.tokens(), min(10.0, 3.0 * 2.0), msg="3s adds 6")
    clk.advance(100.0)  # would be +200, must clamp to capacity
    aclose(tb.tokens(), 10.0, msg="clamped at capacity")
    # never exceeds capacity even after huge advance
    clk.advance(1e6)
    aclose(tb.tokens(), 10.0, msg="still capped")


# --------------------------------------------------------------------------
# Spec 3: wait_time 0 when available, deficit/rate when not; never mutates tokens
# --------------------------------------------------------------------------

def spec3():
    clk = FakeClock()
    tb = TokenBucket(4.0, 10.0, initial=2.0, clock=clk)
    aclose(tb.wait_time(2), 0.0, msg="2 available -> 0 wait")
    before = tb.tokens()
    # need 6, have 2 -> deficit 4, rate 4 -> 1.0s
    aclose(tb.wait_time(6), (6 - 2) / 4.0, msg="deficit/rate")
    after = tb.tokens()
    aclose(before, after, msg="wait_time did not change tokens")
    aclose(after, 2.0, msg="tokens unchanged at 2")


# --------------------------------------------------------------------------
# Spec 4: blocking acquire returns False if wait>T, True if avail within T
# --------------------------------------------------------------------------

def spec4_timeout_false():
    clk = FakeClock()
    # rate=1/s, cap=10, empty. Need 5 -> wait 5s. timeout 1s -> False, no consume.
    rl = RateLimiter(1.0, 10.0, clock=clk)
    rl.acquire(10)  # drain
    aclose(rl.tokens(), 0.0, msg="drained")
    # wait_time(5) = 5s, timeout 1s -> False immediately (fake clock won't advance)
    afalse(rl.acquire(5, blocking=True, timeout=1.0), "wait>timeout returns False")
    aclose(rl.tokens(), 0.0, msg="failed blocking acquire consumed nothing")


def spec4_timeout_true():
    clk = FakeClock()
    rl = RateLimiter(1.0, 10.0, clock=clk)
    rl.acquire(10)  # drain to 0
    # Need 3 permits at rate 1/s -> 3s. Use a background thread to advance the
    # clock so the blocking loop sees permits within a generous wall-clock
    # timeout. Real time.sleep is used by the loop; we keep waits tiny by
    # jumping the fake clock forward immediately.
    advanced = threading.Event()

    def advancer():
        # Give the acquiring thread a moment to enter its sleep, then jump the
        # fake clock past the needed 3 seconds so the next loop pass succeeds.
        time.sleep(0.05)
        clk.advance(5.0)
        advanced.set()

    t = threading.Thread(target=advancer)
    t.start()
    # timeout is wall-clock seconds; 10s is ample for the 0.05s handoff.
    got = rl.acquire(3, blocking=True, timeout=10.0)
    t.join()
    atrue(advanced.is_set(), "advancer ran")
    atrue(got, "permits became available within timeout -> True")
    aclose(rl.tokens(), 2.0, msg="consumed exactly 3 of the 5 refilled")


# --------------------------------------------------------------------------
# Spec 5: acquire atomic across threads -- exactly C succeed before refill
# --------------------------------------------------------------------------

def spec5():
    clk = FakeClock()  # never advanced -> no refill during the race
    cap = 200
    rl = RateLimiter(1.0, float(cap), clock=clk)
    successes = []
    succ_lock = threading.Lock()
    start = threading.Event()

    def worker():
        start.wait()
        if rl.acquire(1):
            with succ_lock:
                successes.append(1)

    threads = [threading.Thread(target=worker) for _ in range(cap * 3)]
    for t in threads:
        t.start()
    start.set()
    for t in threads:
        t.join()
    aeq(sum(successes), cap, "exactly capacity single-permit acquires succeed")
    aclose(rl.tokens(), 0.0, msg="bucket fully drained, no over-grant")


# --------------------------------------------------------------------------
# Spec 6: guard acquires on enter; block raise propagates; no refund
# --------------------------------------------------------------------------

def spec6():
    clk = FakeClock()
    rl = RateLimiter(1.0, 10.0, clock=clk)
    before = rl.tokens()
    aclose(before, 10.0, msg="full")

    class Boom(Exception):
        pass

    raised = False
    try:
        with rl.guard(3):
            aclose(rl.tokens(), 7.0, msg="3 acquired on enter")
            raise Boom("inside guarded block")
    except Boom:
        raised = True
    atrue(raised, "exception propagated, not suppressed")
    aclose(rl.tokens(), 7.0, msg="permits NOT refunded after exception")


# --------------------------------------------------------------------------
# Spec 7: guard(n, timeout=T) raises TimeoutError on enter if unacquirable
# --------------------------------------------------------------------------

def spec7():
    clk = FakeClock()  # never advanced
    rl = RateLimiter(1.0, 5.0, clock=clk)
    rl.acquire(5)  # drain
    # Need 4 -> wait 4s, timeout 0.5s -> TimeoutError on enter.
    def enter():
        with rl.guard(4, timeout=0.5):
            pass
    araises(TimeoutError, enter, "guard timeout -> TimeoutError")
    aclose(rl.tokens(), 0.0, msg="failed guard consumed nothing")


# --------------------------------------------------------------------------
# Spec 8: SlidingWindow(3, 1.0) -- 3 succeed, 4th False; after window, succeeds
# --------------------------------------------------------------------------

def spec8():
    clk = FakeClock()
    rl = RateLimiter.sliding_window(3, 1.0, clock=clk)
    atrue(rl.acquire(1), "1st")
    atrue(rl.acquire(1), "2nd")
    atrue(rl.acquire(1), "3rd")
    afalse(rl.acquire(1), "4th blocked within window")
    clk.advance(1.0001)  # past window -> oldest expire
    atrue(rl.acquire(1), "succeeds after window slides")

    # Also assert the raw SlidingWindow class behaves identically.
    clk2 = FakeClock()
    sw = SlidingWindow(3, 1.0, clock=clk2)
    atrue(sw.acquire(1) and sw.acquire(1) and sw.acquire(1), "raw 3 ok")
    afalse(sw.acquire(1), "raw 4th blocked")
    clk2.advance(1.0001)
    atrue(sw.acquire(1), "raw succeeds after window")


# --------------------------------------------------------------------------
# Spec 9: ConfigError for bad rate/capacity/window; acquire(0)/acquire(-1)
# --------------------------------------------------------------------------

def spec9():
    inf = float("inf")
    nan = float("nan")
    # token bucket rate/capacity
    for bad in (0, -1, -0.5, nan, inf):
        araises(ConfigError, lambda b=bad: RateLimiter(b, 5), f"bad rate {bad}")
        araises(ConfigError, lambda b=bad: RateLimiter(5, b), f"bad capacity {bad}")
        araises(ConfigError, lambda b=bad: TokenBucket(b, 5), f"TB bad rate {bad}")
        araises(ConfigError, lambda b=bad: TokenBucket(5, b), f"TB bad cap {bad}")
    # sliding window capacity (int) / window (float)
    for badw in (0, -1, -0.5, nan, inf):
        araises(ConfigError, lambda b=badw: RateLimiter.sliding_window(3, b), f"bad window {badw}")
        araises(ConfigError, lambda b=badw: SlidingWindow(3, b), f"SW bad window {badw}")
    for badc in (0, -1, 2.5):  # non-positive or non-int capacity
        araises(ConfigError, lambda b=badc: SlidingWindow(b, 1.0), f"SW bad cap {badc}")
    # acquire(0) / acquire(-1) raise ConfigError
    rl = RateLimiter(10, 5)
    araises(ConfigError, lambda: rl.acquire(0), "acquire(0)")
    araises(ConfigError, lambda: rl.acquire(-1), "acquire(-1)")
    # ConfigError is a RateLimitError
    atrue(issubclass(ConfigError, RateLimitError), "ConfigError subclasses RateLimitError")


# --------------------------------------------------------------------------
# Spec 10: acquire(n) with n > capacity raises ConfigError (unsatisfiable)
# --------------------------------------------------------------------------

def spec10():
    rl = RateLimiter(10, 5)
    araises(ConfigError, lambda: rl.acquire(6), "n>cap non-blocking")
    araises(ConfigError, lambda: rl.acquire(6, blocking=True, timeout=0.1),
            "n>cap blocking does not hang -> ConfigError")
    araises(ConfigError, lambda: rl.wait_time(6), "wait_time n>cap")
    sw = RateLimiter.sliding_window(3, 1.0)
    araises(ConfigError, lambda: sw.acquire(4), "SW n>cap")


# --------------------------------------------------------------------------
# Spec 11: strategy strings + isinstance base.Limiter
# --------------------------------------------------------------------------

def spec11():
    sw = RateLimiter.sliding_window(3, 1.0)
    aeq(sw.strategy, "sliding_window", "sliding strategy")
    tb = RateLimiter(10, 5)
    aeq(tb.strategy, "token_bucket", "default strategy")
    tb2 = RateLimiter.token_bucket(10, 5)
    aeq(tb2.strategy, "token_bucket", "token_bucket classmethod strategy")
    atrue(isinstance(sw, base.Limiter), "sliding rl isinstance Limiter")
    atrue(isinstance(tb, base.Limiter), "token rl isinstance Limiter")


# --------------------------------------------------------------------------
# Spec 12: tokens() pure snapshot float, stable with no acquire/no clock advance
# --------------------------------------------------------------------------

def spec12():
    clk = FakeClock()
    rl = RateLimiter(10, 5, clock=clk)
    a = rl.tokens()
    b = rl.tokens()
    atrue(isinstance(a, float), "tokens returns float")
    aeq(a, b, "two consecutive tokens() equal with no advance")
    # sliding window too
    sw = RateLimiter.sliding_window(3, 1.0, clock=clk)
    x = sw.tokens()
    y = sw.tokens()
    atrue(isinstance(x, float), "sliding tokens float")
    aeq(x, y, "sliding tokens stable")


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------

def main():
    specs = [
        ("spec1_starts_full", spec1),
        ("spec2_refill_min_cap", spec2),
        ("spec3_wait_time_pure", spec3),
        ("spec4_blocking_timeout_false", spec4_timeout_false),
        ("spec4_blocking_timeout_true", spec4_timeout_true),
        ("spec5_atomic_concurrent", spec5),
        ("spec6_guard_propagates_no_refund", spec6),
        ("spec7_guard_timeout", spec7),
        ("spec8_sliding_window", spec8),
        ("spec9_configerror_constructors_and_acquire", spec9),
        ("spec10_n_gt_capacity", spec10),
        ("spec11_strategy_and_isinstance", spec11),
        ("spec12_tokens_pure_snapshot", spec12),
    ]
    for name, fn in specs:
        check(name, fn)

    passed = sum(1 for _, ok, _ in _RESULTS if ok)
    failed = len(_RESULTS) - passed
    for name, ok, tb in _RESULTS:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}")
        if not ok:
            print(tb)
    print(f"\n{passed}/{len(_RESULTS)} specs passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

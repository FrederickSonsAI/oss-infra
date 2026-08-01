"""End-to-end behavioral proof for the retrykit facade.

Stdlib-only test harness (no pytest). Every assertion drives the package
*through its public entrypoint* (`import retrykit`) — nothing imports a
submodule directly except where the spec explicitly requires proving symbol
identity between the facade and its owning module.

Run isolated:  env -i PATH=/usr/bin:/bin python3 tests/test_facade.py

Each ``check_*`` function corresponds to one numbered statement in the
behavioral spec. The runner reports per-check pass/fail and exits non-zero on
any failure (Hard Rule 2: fail loud).
"""

from __future__ import annotations

import random
import traceback

import retrykit


# --- tiny assertion helpers -------------------------------------------------

def _eq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg}: expected {b!r}, got {a!r}")


def _is(a, b, msg=""):
    if a is not b:
        raise AssertionError(f"{msg}: {a!r} is not {b!r}")


def _true(cond, msg=""):
    if not cond:
        raise AssertionError(f"{msg}: expected truthy, got {cond!r}")


def _raises(exc_type, fn, msg=""):
    try:
        fn()
    except exc_type as e:
        return e
    except BaseException as e:  # wrong exception type
        raise AssertionError(
            f"{msg}: expected {exc_type.__name__}, got {type(e).__name__}: {e!r}"
        )
    raise AssertionError(f"{msg}: expected {exc_type.__name__}, nothing raised")


# --- spec 1 -----------------------------------------------------------------

def check_01_raises_twice_then_returns():
    calls = {"n": 0}

    def f():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("transient")
        return 42

    result = retrykit.call(f, attempts=3, sleep=lambda d: None)
    _eq(result, 42, "spec1 return value")
    _eq(calls["n"], 3, "spec1 invocation count")


# --- spec 2 -----------------------------------------------------------------

def check_02_exhaustion_raises_retryerror():
    def f():
        raise ValueError("always")

    err = _raises(
        retrykit.RetryError,
        lambda: retrykit.call(f, attempts=3, sleep=lambda d: None),
        "spec2",
    )
    _eq(err.attempts, 3, "spec2 attempts")
    _true(isinstance(err.last_exception, ValueError), "spec2 last_exception type")
    # chained from the underlying exception
    _true(isinstance(err.__cause__, ValueError), "spec2 __cause__ chained")


# --- spec 3 -----------------------------------------------------------------

def check_03_non_matching_propagates_immediately():
    calls = {"n": 0}

    def f():
        calls["n"] += 1
        raise ValueError("not a KeyError")

    _raises(
        ValueError,
        lambda: retrykit.call(
            f, attempts=3, retry_on=KeyError, sleep=lambda d: None
        ),
        "spec3 propagates ValueError",
    )
    _eq(calls["n"], 1, "spec3 single invocation")


# --- spec 4 -----------------------------------------------------------------

def check_04_predicate_retry_on():
    class Coded(Exception):
        def __init__(self, code):
            self.code = code
            super().__init__(f"code={code}")

    pred = lambda e: getattr(e, "code", None) == 503

    # matching predicate -> retried to exhaustion
    matched = {"n": 0}

    def f_match():
        matched["n"] += 1
        raise Coded(503)

    _raises(
        retrykit.RetryError,
        lambda: retrykit.call(
            f_match, attempts=3, retry_on=pred, sleep=lambda d: None
        ),
        "spec4 matching predicate retries",
    )
    _eq(matched["n"], 3, "spec4 matching invocation count")

    # non-matching predicate -> propagate immediately, called once
    nomatch = {"n": 0}

    def f_nomatch():
        nomatch["n"] += 1
        raise Coded(400)

    _raises(
        Coded,
        lambda: retrykit.call(
            f_nomatch, attempts=3, retry_on=pred, sleep=lambda d: None
        ),
        "spec4 non-matching predicate propagates",
    )
    _eq(nomatch["n"], 1, "spec4 non-matching invocation count")


# --- spec 5 -----------------------------------------------------------------

def check_05_compute_delay_schedule():
    _eq(retrykit.compute_delay(1), 0.0, "spec5 attempt1 == 0.0")
    _eq(
        retrykit.compute_delay(2, base=0.1, factor=2.0, jitter=0.0),
        0.1,
        "spec5 attempt2 == 0.1",
    )
    _eq(
        retrykit.compute_delay(4, base=0.1, factor=2.0, jitter=0.0),
        0.4,
        "spec5 attempt4 == 0.4",
    )


# --- spec 6 -----------------------------------------------------------------

def check_06_compute_delay_clamped():
    _eq(
        retrykit.compute_delay(99, base=1, factor=2, max_delay=5, jitter=0.0),
        5.0,
        "spec6 clamp to max_delay",
    )


# --- spec 7 -----------------------------------------------------------------

def check_07_jitter_deterministic_and_bounded():
    clamped = 0.1 * (2.0 ** (4 - 2))  # 0.4
    r1 = random.Random(20260606)
    r2 = random.Random(20260606)
    v1 = retrykit.compute_delay(4, base=0.1, factor=2.0, jitter=0.5, rng=r1)
    v2 = retrykit.compute_delay(4, base=0.1, factor=2.0, jitter=0.5, rng=r2)
    _eq(v1, v2, "spec7 deterministic for equal seed")
    _true(v1 >= 0.0, "spec7 non-negative")
    _true(clamped * 0.5 <= v1 <= clamped, "spec7 within [clamped*0.5, clamped]")


# --- spec 8 -----------------------------------------------------------------

def check_08_wraps_metadata():
    @retrykit.retry(attempts=2, sleep=lambda d: None)
    def my_named_func():
        """the original docstring"""
        return 1

    _eq(my_named_func.__name__, "my_named_func", "spec8 __name__ preserved")
    _eq(my_named_func.__doc__, "the original docstring", "spec8 __doc__ preserved")


# --- spec 9 -----------------------------------------------------------------

def check_09_breaker_trips_on_threshold():
    cb = retrykit.CircuitBreaker(failure_threshold=3, reset_timeout=30.0)
    cb.record_failure()
    cb.record_failure()
    _is(cb.state, retrykit.BreakerState.CLOSED, "spec9 closed after 2")
    cb.record_failure()
    _is(cb.state, retrykit.BreakerState.OPEN, "spec9 open after 3")


# --- spec 10 ----------------------------------------------------------------

def check_10_open_rejects_before_elapse():
    clk = {"t": 0.0}
    cb = retrykit.CircuitBreaker(
        failure_threshold=1, reset_timeout=10.0, time_func=lambda: clk["t"]
    )
    cb.record_failure()  # opens at t=0
    clk["t"] = 5.0  # not yet elapsed
    _eq(cb.allow(), False, "spec10 allow() False while OPEN")
    err = _raises(
        retrykit.CircuitOpenError, cb.before_call, "spec10 before_call raises"
    )
    _true(err.retry_after > 0.0, "spec10 retry_after positive")


# --- spec 11 ----------------------------------------------------------------

def check_11_half_open_after_elapse():
    clk = {"t": 0.0}
    cb = retrykit.CircuitBreaker(
        failure_threshold=1, reset_timeout=10.0, time_func=lambda: clk["t"]
    )
    cb.record_failure()  # opens at t=0
    clk["t"] = 10.0  # exactly elapsed
    _is(cb.state, retrykit.BreakerState.HALF_OPEN, "spec11 HALF_OPEN reported")
    _eq(cb.allow(), True, "spec11 allow() True (probe permitted)")


# --- spec 12 ----------------------------------------------------------------

def check_12_half_open_transitions():
    # success path: HALF_OPEN -> CLOSED
    clk = {"t": 0.0}
    cb = retrykit.CircuitBreaker(
        failure_threshold=1, reset_timeout=10.0, time_func=lambda: clk["t"]
    )
    cb.record_failure()
    clk["t"] = 10.0
    _is(cb.state, retrykit.BreakerState.HALF_OPEN, "spec12 half-open (success)")
    cb.record_success()
    _is(cb.state, retrykit.BreakerState.CLOSED, "spec12 success -> CLOSED")
    _eq(cb.failure_count, 0, "spec12 failure_count 0 after success")

    # failure path: HALF_OPEN -> OPEN + restart timeout
    clk2 = {"t": 0.0}
    cb2 = retrykit.CircuitBreaker(
        failure_threshold=1, reset_timeout=10.0, time_func=lambda: clk2["t"]
    )
    cb2.record_failure()  # open at t=0
    clk2["t"] = 10.0  # half-open
    _is(cb2.state, retrykit.BreakerState.HALF_OPEN, "spec12 half-open (failure)")
    cb2.record_failure()  # re-open, restart timeout at t=10
    _is(cb2.state, retrykit.BreakerState.OPEN, "spec12 failure -> OPEN")
    clk2["t"] = 15.0  # only 5s of the restarted 10s elapsed
    _is(cb2.state, retrykit.BreakerState.OPEN, "spec12 timeout restarted (still OPEN)")
    clk2["t"] = 20.0  # now 10s elapsed since re-open
    _is(cb2.state, retrykit.BreakerState.HALF_OPEN, "spec12 half-open again after restart")


# --- spec 13 ----------------------------------------------------------------

def check_13_call_with_open_breaker_skips_func():
    clk = {"t": 0.0}
    cb = retrykit.CircuitBreaker(
        failure_threshold=1, reset_timeout=100.0, time_func=lambda: clk["t"]
    )
    cb.record_failure()  # opens; far from elapsing
    invoked = {"n": 0}

    def f():
        invoked["n"] += 1
        return "should not run"

    _raises(
        retrykit.CircuitOpenError,
        lambda: retrykit.call(f, breaker=cb, sleep=lambda d: None),
        "spec13 open breaker raises",
    )
    _eq(invoked["n"], 0, "spec13 func not invoked")


# --- spec 14 ----------------------------------------------------------------

def check_14_injected_sleep_matches_policy():
    # Deterministic jitter: the delays passed to sleep must equal the policy's
    # delay_for(next_attempt) computed with an identically-seeded RNG, in order.
    policy = retrykit.BackoffPolicy(base=0.1, factor=2.0, jitter=0.5)
    recorded = []
    rng_engine = random.Random(4242)
    rng_oracle = random.Random(4242)

    def always_fail():
        raise ValueError("x")

    _raises(
        retrykit.RetryError,
        lambda: retrykit.call(
            always_fail,
            attempts=4,
            policy=policy,
            sleep=lambda d: recorded.append(d),
            rng=rng_engine,
        ),
        "spec14 exhaustion",
    )
    # The engine sleeps before attempts 2, 3, 4 -> delay_for(2), (3), (4).
    expected = [
        policy.delay_for(2, rng=rng_oracle),
        policy.delay_for(3, rng=rng_oracle),
        policy.delay_for(4, rng=rng_oracle),
    ]
    _eq(recorded, expected, "spec14 sleeps equal policy.delay_for(next) for seeded rng")


# --- spec 15 ----------------------------------------------------------------

def check_15_on_retry_callback_semantics():
    # Called once per retry, with (attempt, exception, delay); not on the final
    # successful attempt.
    events = []
    state = {"n": 0}

    def f():
        state["n"] += 1
        if state["n"] < 3:
            raise ValueError(f"fail{state['n']}")
        return "ok"

    res = retrykit.call(
        f,
        attempts=5,
        policy=retrykit.BackoffPolicy(base=0.1, factor=2.0, jitter=0.0),
        on_retry=lambda a, e, d: events.append((a, type(e).__name__, d)),
        sleep=lambda d: None,
    )
    _eq(res, "ok", "spec15 eventual success")
    _eq(len(events), 2, "spec15 two retries -> two callbacks (not on success)")
    _eq(events[0], (1, "ValueError", 0.1), "spec15 first callback args")
    _eq(events[1], (2, "ValueError", 0.2), "spec15 second callback args")

    # Not called after exhaustion (last failing attempt has no retry).
    exhaust_events = []

    def g():
        raise ValueError("boom")

    _raises(
        retrykit.RetryError,
        lambda: retrykit.call(
            g,
            attempts=3,
            on_retry=lambda a, e, d: exhaust_events.append(a),
            sleep=lambda d: None,
        ),
        "spec15 exhaustion",
    )
    # attempts 1 and 2 each precede a retry; attempt 3 exhausts (no callback).
    _eq(exhaust_events, [1, 2], "spec15 no callback after exhaustion")


# --- spec 16 ----------------------------------------------------------------

def check_16_facade_symbols_identity():
    import retrykit.core
    import retrykit.backoff
    import retrykit.breaker
    import retrykit.errors

    owners = {
        "retry": retrykit.core,
        "call": retrykit.core,
        "BackoffPolicy": retrykit.backoff,
        "compute_delay": retrykit.backoff,
        "CircuitBreaker": retrykit.breaker,
        "BreakerState": retrykit.breaker,
        "RetryError": retrykit.errors,
        "CircuitOpenError": retrykit.errors,
    }
    expected_all = sorted(owners.keys())
    _eq(sorted(retrykit.__all__), expected_all, "spec16 __all__ contents")
    for name in retrykit.__all__:
        _true(hasattr(retrykit, name), f"spec16 {name} importable from retrykit")
        facade_obj = getattr(retrykit, name)
        owner_mod = owners[name]
        _is(
            facade_obj,
            getattr(owner_mod, name),
            f"spec16 {name} is the same object as in {owner_mod.__name__}",
        )


# --- spec 17 ----------------------------------------------------------------

def check_17_construction_validation():
    _raises(
        ValueError,
        lambda: retrykit.BackoffPolicy(factor=0.5),
        "spec17 BackoffPolicy factor<1",
    )
    _raises(
        ValueError,
        lambda: retrykit.CircuitBreaker(failure_threshold=0),
        "spec17 CircuitBreaker threshold<1",
    )


# --- runner -----------------------------------------------------------------

CHECKS = [
    check_01_raises_twice_then_returns,
    check_02_exhaustion_raises_retryerror,
    check_03_non_matching_propagates_immediately,
    check_04_predicate_retry_on,
    check_05_compute_delay_schedule,
    check_06_compute_delay_clamped,
    check_07_jitter_deterministic_and_bounded,
    check_08_wraps_metadata,
    check_09_breaker_trips_on_threshold,
    check_10_open_rejects_before_elapse,
    check_11_half_open_after_elapse,
    check_12_half_open_transitions,
    check_13_call_with_open_breaker_skips_func,
    check_14_injected_sleep_matches_policy,
    check_15_on_retry_callback_semantics,
    check_16_facade_symbols_identity,
    check_17_construction_validation,
]


def main() -> int:
    passed = 0
    failed = 0
    for chk in CHECKS:
        try:
            chk()
        except Exception:
            failed += 1
            print(f"FAIL  {chk.__name__}")
            traceback.print_exc()
        else:
            passed += 1
            print(f"ok    {chk.__name__}")
    print(f"\n{passed} passed, {failed} failed, {len(CHECKS)} total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

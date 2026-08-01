# retrykit

Stdlib-only retry for Python: exponential backoff with jitter, plus a 3-state
circuit breaker. No dependencies.

## Install

```
pip install fs-retrykit
```

The PyPI distribution is named `fs-retrykit` (plain `retrykit` was already
taken). The import name is unchanged:

```python
import retrykit
```

Requires Python 3.9+.

## What it does

- `retrykit.call(func, ...)` / `@retrykit.retry(...)` — invoke a callable up
  to `attempts` times, sleeping between tries on an exponential-backoff
  schedule. Only exceptions matched by `retry_on` (an exception class, a
  tuple of classes, or a predicate `(exc) -> bool`) are retried; anything
  else propagates immediately. On exhaustion it raises `RetryError`
  (`.attempts`, `.last_exception`), chained from the last underlying
  exception.
- `retrykit.CircuitBreaker` — a thread-safe 3-state breaker (`CLOSED` ->
  `OPEN` -> `HALF_OPEN`). It opens after `failure_threshold` consecutive
  failures, stays open for `reset_timeout` seconds, then allows exactly one
  probe call. Pass an instance to `call()`/`retry()` via `breaker=` and it
  gates every attempt, raising `CircuitOpenError` (`.retry_after` seconds)
  instead of calling your function while open.
- `retrykit.BackoffPolicy` / `retrykit.compute_delay` — the delay schedule
  itself, usable standalone if you want the math without the retry loop.

## Usage

```python
import retrykit

attempts = {"n": 0}

@retrykit.retry(
    attempts=4,
    retry_on=ConnectionError,
    policy=retrykit.BackoffPolicy(base=0.05, factor=2.0, jitter=0.3),
)
def flaky():
    attempts["n"] += 1
    if attempts["n"] < 3:
        raise ConnectionError("upstream not ready")
    return "ok"

print(flaky())  # "ok" -- 2 retries, 3 calls total
```

`policy` controls the schedule: attempt 2 waits `~base` seconds, attempt 3
waits `~base * factor`, each sampled uniformly from `[delay * (1 - jitter),
delay]` because `jitter=0.3`. Non-matching exceptions (anything that isn't a
`ConnectionError` here) are never retried — they propagate on the first try.

Circuit breaker, composed with `call()`:

```python
breaker = retrykit.CircuitBreaker(failure_threshold=2, reset_timeout=30.0)

def call_upstream():
    raise ConnectionError("upstream down")

for _ in range(3):
    try:
        retrykit.call(call_upstream, attempts=1, breaker=breaker, retry_on=ConnectionError)
    except retrykit.CircuitOpenError as e:
        print(f"breaker open, retry in {e.retry_after:.1f}s")  # call_upstream not invoked
    except retrykit.RetryError as e:
        print(f"failed: {e.last_exception!r}")
```

The first two calls fail and trip the breaker (`failure_threshold=2`); the
third is rejected by the breaker before `call_upstream` ever runs. A breaker
passed to `@retrykit.retry(...)` is shared across every call of the decorated
function, so its state persists between invocations.

## Dependencies

None. `retrykit` imports only from the standard library — `functools`,
`random`, `time`, `typing`, `dataclasses`, `enum`, `threading` — no
third-party packages, in the library or in the test suite.

## Testing

The test suite is a stdlib-only harness (no pytest, no test-framework
dependency): 17 checks, one per statement in the package's behavioral spec,
each driving the package end-to-end through the public `import retrykit`
entrypoint. It uses **injected** `sleep`, `rng`, and clock (`time_func`)
callables throughout — every `call()`/`retry()` invocation in the suite
passes its own `sleep=` stub, several pass a seeded `random.Random()` as
`rng=`, and every `CircuitBreaker` in the breaker tests is constructed with a
fake `time_func=` — so timing, jitter, and breaker timeouts assert exact
values instead of sleeping in real time or tolerating flaky ranges. That's a
real, checkable property of the test file, not a claim to take on faith.

Run it:

```
pip install -e .
python3 tests/test_facade.py
```

or, without installing, from the repo root:

```
PYTHONPATH=. python3 tests/test_facade.py
```

(Plain `python3 tests/test_facade.py` with no `PYTHONPATH` and no install
will fail with `ModuleNotFoundError` — the script's own directory, not the
repo root, is what Python puts on `sys.path` by default.)

## Should you use this?

If you just need retries, [`tenacity`](https://github.com/jd/tenacity) is
the more widely-adopted choice for most projects and does more than this
does. The reason to reach for `retrykit` instead is narrower: zero
dependencies and a small, fully-auditable surface — 537 lines across 5
source files (`errors.py`, `backoff.py`, `breaker.py`, `core.py`,
`__init__.py`) — not novel functionality or a bigger feature set.

## License

MIT — see [LICENSE](LICENSE).

# fs-tokenbucket

A rate limiter. Two algorithms — a continuous token bucket and a
sliding-window counter — behind one thread-safe interface. Stdlib only, zero
dependencies.

```bash
pip install fs-tokenbucket
```

The distribution name is `fs-tokenbucket` (plain `tokenbucket` is already
taken on PyPI by an unrelated package). The import name is unaffected:

```python
import tokenbucket
```

## Usage

```python
from tokenbucket import RateLimiter

# 5 tokens/second refill, burst up to 20.
limiter = RateLimiter(rate=5, capacity=20)

# Non-blocking: try to take 1 permit right now.
if limiter.acquire():
    call_the_api()
else:
    reject_or_queue()

# Blocking: wait up to 2 seconds for 3 permits, then give up.
if limiter.acquire(3, blocking=True, timeout=2.0):
    call_the_api()

# Context-manager form: blocks on entry, permits are spent on exit either way
# (an exception in the block propagates; it does not refund the permit).
with limiter.guard(timeout=5.0):
    call_the_api()

limiter.wait_time(3)   # seconds until 3 permits would be available, spends nothing
limiter.tokens()       # current permits available, as a float
```

Sliding-window instead of token bucket — same interface, different admission
rule (at most `capacity` permits in any trailing `window` seconds):

```python
# At most 100 requests in any trailing 60-second window.
limiter = RateLimiter.sliding_window(capacity=100, window=60.0)
if limiter.acquire():
    call_the_api()
```

Invalid configuration raises `ConfigError` (a `RateLimitError` subclass) at
construction or call time, never a silent no-op:

```python
from tokenbucket import ConfigError

try:
    RateLimiter(rate=0, capacity=10)   # rate must be > 0
except ConfigError as e:
    print(e)
```

## API

- `RateLimiter(rate, capacity, *, clock=time.monotonic)` — token-bucket
  limiter (the default constructor).
- `RateLimiter.token_bucket(rate, capacity, *, initial=None, clock=...)` —
  same, with an explicit starting token count.
- `RateLimiter.sliding_window(capacity, window, *, clock=...)` —
  sliding-window limiter.
- `.acquire(n=1, *, blocking=False, timeout=None) -> bool`
- `.wait_time(n=1) -> float` — seconds until `acquire(n)` would succeed; pure
  read, spends nothing.
- `.guard(n=1, *, timeout=None)` — context manager; blocks on `__enter__`,
  raises `TimeoutError` if `timeout` elapses first.
- `.tokens() -> float` — current available permits, as a snapshot.
- `.strategy` — `"token_bucket"` or `"sliding_window"`, read-only.

`TokenBucket` and `SlidingWindow` (the two concrete strategies `RateLimiter`
wraps) are also importable directly from `tokenbucket` if you want one
without the facade. Every class in the package — `RateLimiter`, `TokenBucket`,
`SlidingWindow` — is an instance of `tokenbucket.base.Limiter`, so code that
type-hints against the ABC works with either strategy.

Every constructor takes an injectable `clock: Callable[[], float]` (defaults
to `time.monotonic`, never wall-clock time). That's what makes the test suite
deterministic — see below — and it's there for your tests too.

## Design

- **One ABC, two strategies.** `tokenbucket/base.py` owns `acquire` /
  `wait_time` / `guard` and all locking as concrete, inherited methods.
  `TokenBucket` and `SlidingWindow` each implement exactly four things: a
  `tokens()` snapshot and three protected hooks run under the lock
  (`_capacity_limit`, `_wait_time_locked`, `_consume_locked`). Neither
  strategy re-implements locking, validation, or the blocking retry loop —
  there's one copy of that logic in the codebase, not two.
- **`threading.RLock`, not `Lock`.** Reentrant on purpose: `acquire`'s
  fast path and the blocking retry loop both re-enter the lock from methods
  that call other locked methods; a plain `Lock` would deadlock the second
  acquisition attempt from the same thread.
- **Rejects the inputs that quietly corrupt other rate limiters.** `n` must
  be a positive `int` that doesn't exceed capacity — `NaN`, infinity, and
  non-positive values are rejected at construction (`rate` / `capacity` /
  `window`), and `bool` is explicitly rejected as a permit count even though
  `bool` is an `int` subclass in Python (`acquire(True)` raises `ConfigError`
  instead of silently meaning `acquire(1)`). A request for more permits than
  the limiter could ever grant raises immediately instead of blocking
  forever.

## Tested

`tests/test_facade.py` is a small stdlib-only harness — no pytest, no
third-party test dependencies — asserting 13 cases end-to-end through the
public `RateLimiter` entrypoint, with an injected fake clock so refill,
expiry, blocking, and timeout paths are all deterministic. From a clone:

```bash
pip install -e .
python3 tests/test_facade.py
```

(The editable install is what puts `tokenbucket` on the import path — the
test file is run directly, not via pytest, so without it `import tokenbucket`
fails with `ModuleNotFoundError` since Python puts the script's own directory,
not the repo root, on `sys.path[0]`.)

Exit code `0` means every case passed; each one prints `[PASS]` or `[FAIL]`
individually, with a traceback on failure.

The concurrency guarantee specifically: `spec5_atomic_concurrent` builds a
`RateLimiter` on a 200-capacity token bucket with the clock held fixed (no
refill can happen mid-race), then starts 600 threads (`capacity * 3`) that
each call `acquire(1)` exactly once, released together via a
`threading.Event` so they race the lock concurrently. The assertion:
`sum(successes) == 200` and the bucket reads back `0.0` tokens — exactly
capacity permits granted out of 600 attempts, no over-grant, no lost permit,
no double-spend. That's what "thread-safe" means here — proven under an
actual race, not just documented.

## Alternatives

If you don't need "stdlib only," the `limits` and `pyrate-limiter` packages
on PyPI cover similar ground and are equally good choices for most use
cases — they're more widely used and have more storage backends (Redis,
memcached) for multi-process/multi-host limiting. This package doesn't do
anything novel; it's single-process only. The reason to reach for it instead
is zero dependencies and that the entire implementation is six modules,
under 800 non-blank lines total (`base.py`, `bucket.py`, `sliding.py`,
`limiter.py`, `errors.py`, `__init__.py`) — small enough to read start to
finish and audit yourself, rather than trust.

## License

MIT. See `LICENSE`.

# fs-promptcache

Content-addressed cache for LLM prompt/response pairs. Backed by an append-only JSONL
file on disk, with TTL-based expiry. Originally built for internal use at Frederick &
Sons; open-sourced as a small, well-tested primitive that might be useful to anyone
building their own LLM call sites.

## Install

```bash
pip install fs-promptcache
```

The PyPI distribution name is `fs-promptcache` (the plain `promptcache` name was already
taken). The importable package is still `promptcache`:

```python
import promptcache
```

No third-party dependencies — standard library only.

## What it does

Given `(model, system, prompt, params)`, `promptcache` computes a deterministic SHA-256
key — order-independent in `params`, with `system=None`/`""` and `params=None`/`{}`
collapsing to the same key — and uses it to store/retrieve a response string. Identical
logical requests hit the same cache entry regardless of process, host, or dict key
ordering.

Storage is one JSON object per line appended to a file you choose. The newest line for a
given key wins on read, so re-`put`-ting a key overwrites its value and resets its TTL
clock. `purge_expired()` compacts the file (atomically — temp file + `os.replace`),
dropping expired and superseded lines.

## Usage

```python
from promptcache import PromptCache

cache = PromptCache("cache.jsonl", ttl_s=3600)  # 1 hour TTL; ttl_s=0 means never expire

def call_model():
    # stand-in for a real LLM call — only invoked on a cache miss
    return "The capital of France is Paris."

# First call: miss, calls call_model(), stores the result.
answer = cache.get_or_set(
    model="gpt-4o-mini",
    prompt="What is the capital of France?",
    producer=call_model,
)
print(answer)  # "The capital of France is Paris."

# Second call, identical args: hit — call_model() is NOT invoked.
answer = cache.get_or_set(
    model="gpt-4o-mini",
    prompt="What is the capital of France?",
    producer=call_model,
)
print(answer)  # "The capital of France is Paris."

print(cache.stats())
# CacheStats(hits=1, misses=1, puts=1, live_entries=1, expired_entries=0, corrupt_lines=0)
```

Lower-level calls if you want to control the miss path yourself instead of
`get_or_set`: `cache.get(model, prompt, system=None, params=None)` and
`cache.put(model, prompt, response, system=None, params=None)`. `cache.key_for(...)`
returns the cache key without touching disk. Every public method is docstringed in
`promptcache/api.py`.

## Layout

```
promptcache/
  keys.py      deterministic cache-key hashing      (stdlib only, no in-package imports)
  models.py    Record + CacheStats dataclasses       (stdlib only, no in-package imports)
  store.py     append-only JSONL persistence + TTL   (imports models)
  api.py       PromptCache facade                    (imports keys, models, store)
  __init__.py  re-exports PromptCache, Record, CacheStats, make_key
```

Acyclic import graph, each module owns exactly one concern. `tests/test_facade.py`
asserts the graph shape at runtime (not just by convention).

## Performance

`get()` and `stats()` used to fully re-parse the entire JSONL file on every call — an
"anti-cache" that got *slower* as the store filled up (measured ~92ms/call at 20,000
entries vs. ~0.3ms/call at 50). That's fixed: the store now keeps an in-memory index
(key → newest `Record`) and only re-parses the file when its size or mtime has changed,
checked with a single `os.stat()` call before each read.

- **First read** after the process starts (or after any writer touches the file): O(n) —
  the whole file is parsed once.
- **Every subsequent read**, as long as the file is unchanged: O(1) amortized — a dict
  lookup plus one `os.stat()` call. Measured: ~1.7ms/call after the first parse, versus
  ~92ms/call before this fix, at 20,000 entries.
- **Correctness across writers**: the stat check catches changes made by *any* process
  writing to the file, not just the instance holding the in-memory index — a read is
  served from the cache only when size and mtime are provably unchanged since the last
  full parse. `put()` additionally keeps the index in sync with its own write rather than
  invalidating it, so an immediate `get()` right after a `put()` — the common
  `get_or_set` miss-then-store path — doesn't pay for a redundant reparse.

This is a measured property, not a marketing claim, and it is not "instant": the first
read of a file that's changed since the last parse still costs a full parse. It's an
in-memory index with a cheap staleness check, not a distributed cache — `PromptCache`
reads and writes one local JSONL file, with no server process, no network protocol, and
no cross-host coherence beyond "processes reading the same file see each other's writes
after they happen." If you need a cache shared across machines, this isn't a Redis
replacement — it's a durable, single-process-facing cache for one machine's call site(s).

## Tests

`tests/test_facade.py` is a stdlib-only behavioral harness — no pytest, no test
framework, just a `check()`/assert loop. It runs 20 end-to-end checks against the
public `PromptCache` facade (determinism, TTL expiry, param-order independence,
`None`-collapsing, persistence across instances, malformed-line tolerance,
purge/compaction, import-graph acyclicity, and more), each mapped to a numbered
statement in the package's original interface contract. Run it directly:

```bash
python3 tests/test_facade.py
```

A clean run prints `PASS` for all 20 checks, ends with `20/20 passed`, and exits 0.

## License

MIT. See `LICENSE`.

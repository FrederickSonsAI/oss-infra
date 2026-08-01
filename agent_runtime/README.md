# agent_runtime

A composite mini agent-runtime. It does not implement its own billing,
caching, retry, or memory logic — it wires together five independently
published sibling packages from this same repository into one `turn()` call:

- [`costledger`](https://github.com/FrederickSonsAI/oss-infra/tree/main/costledger) —
  pre-call budget check plus post-call spend recording, with optional daily/total
  USD caps.
- [`promptcache`](https://github.com/FrederickSonsAI/oss-infra/tree/main/promptcache) —
  content-addressed cache lookup before billing, store after.
- [`retrykit`](https://github.com/FrederickSonsAI/oss-infra/tree/main/retrykit) —
  resilient (retry-with-backoff) invocation of your model callable.
- [`amem`](https://github.com/FrederickSonsAI/oss-infra/tree/main/amem) —
  durable memory: every turn is remembered and semantically recallable.
- [`jsonlstore`](https://github.com/FrederickSonsAI/oss-infra/tree/main/jsonlstore) —
  an append-only JSONL event log of everything that happened.

Published on PyPI as `fs-agent-runtime`; the import name stays
`agent_runtime`. Installing it pulls in all five packages above as ordinary
dependencies (see [Install](#install)) — there is no vendoring and no path
hacking.

## What it does

`Runtime(llm, config).turn(prompt, model)` runs one agent turn:

1. **Cache lookup.** A live cache hit returns immediately — no model call,
   no bill (`cost == 0.0`, `cached is True`). The hit is still logged and
   remembered so observability and memory stay complete.
2. **Pre-call budget guard.** A cost estimate (from `config.estimate_tokens`)
   is checked against your configured caps *before* the model is invoked. If
   it would breach a cap, `CapExceeded` is raised and the model is never
   called — the turn is blocked, and the block is logged as an event.
3. **Resilient model call.** Your injected `llm` callable is invoked through
   a retry-with-backoff wrapper, so a transient failure gets a second (and
   third, by default) attempt before giving up.
4. **Spend record.** The *actual* token usage your `llm` reports is billed
   to the ledger. This runs its own cap check first — a breach here still
   writes nothing and raises `CapExceeded`, even though the model was
   already called.
5. **Cache store.** The fresh response is cached for next time.
6. **Memory + event log.** The turn is remembered (semantically recallable
   later) and appended to the structured event log.

**The runtime itself performs no network I/O.** The model is a callable you
inject: `llm(prompt: str, model: str) -> (response_text, prompt_tokens,
completion_tokens)`. You decide how it actually talks to a model (or, for
testing, how it doesn't). This keeps the whole runtime deterministic and
unit-testable without mocking anything.

## Install

```bash
pip install fs-agent-runtime
```

This pulls in `fs-amem`, `fs-costledger`, `fs-promptcache`, `fs-retrykit`,
and `fs-jsonlstore` automatically as dependencies.

## Usage

```python
from agent_runtime import Runtime, RuntimeConfig, Rate, CapExceeded

rates = {"demo-model": Rate(prompt_per_1k=1.0, completion_per_1k=2.0)}

config = RuntimeConfig(
    rates=rates,
    ledger_path="ledger.jsonl",     # costledger's on-disk spend ledger
    cache_path="cache.jsonl",       # promptcache's on-disk cache
    memory_path="memory.db",        # amem's sqlite-backed memory store
    events_path="events.jsonl",     # jsonlstore's on-disk event log
    daily_cap=None,                 # or a USD float to cap daily spend
    total_cap=None,                 # or a USD float to cap total spend
    cache_ttl_s=0.0,                # 0 = cached responses never expire
    attempts=3,                     # retrykit attempts per model call
    estimate_tokens=(20, 40),       # pre-call budget-guard estimate
)

def my_llm(prompt: str, model: str) -> tuple[str, int, int]:
    # Call whatever you want here — a hosted API, a local model, anything.
    # Must return (response_text, prompt_tokens_used, completion_tokens_used).
    return "a response", 20, 40

runtime = Runtime(my_llm, config)

result = runtime.turn("Draft a proposal for Acme", "demo-model")
print(result.response)        # "a response"
print(result.cached)          # False (first call)
print(result.cost)            # 0.1  (20/1000*1.0 + 40/1000*2.0)

again = runtime.turn("Draft a proposal for Acme", "demo-model")
print(again.cached)           # True — same prompt+model, served from cache
print(again.cost)             # 0.0    — cache hits never re-bill

print(runtime.spent("total"))          # cumulative USD billed
print(runtime.cache_stats())           # {"hits": 1, "misses": 1, "puts": 1}
print(runtime.event_count())           # 2
print(runtime.recall("proposal"))      # semantically recall past turns

runtime.close()
```

`Runtime` also supports use as a context manager (`with Runtime(...) as rt:`),
which calls `close()` for you on exit.

### `RuntimeConfig` fields

| Field | Type | Meaning |
|---|---|---|
| `rates` | `dict[str, Rate]` | Per-model `Rate(prompt_per_1k, completion_per_1k)` USD pricing. |
| `ledger_path` | `str` | JSONL spend-ledger path (costledger). |
| `cache_path` | `str` | JSONL cache path (promptcache). |
| `memory_path` | `str` | Sqlite-backed memory path (amem). |
| `events_path` | `str` | JSONL event-log path (jsonlstore). |
| `daily_cap` / `total_cap` | `float \| None` | Optional USD spend caps. `None` = uncapped. |
| `cache_ttl_s` | `float` | Cache TTL in seconds; `0` = never expire. |
| `attempts` | `int` | Max retry attempts per model call (`>= 1`). |
| `estimate_tokens` | `(int, int)` | `(prompt, completion)` tokens assumed for the pre-call budget guard — a guard estimate, not the bill. |

### `TurnResult` fields

`response`, `model`, `cached` (`bool`), `cost` (USD, `0.0` on a cache hit),
`prompt_tokens`, `completion_tokens` (both `0` on a cache hit).

### A deterministic demo agent

The package also ships `agent_runtime.demo_agent`, a small, fully
network-free sales-proposal agent built on `Runtime`, useful as a worked
example or for exercising the runtime in a test without writing your own
`llm` callable:

```python
from agent_runtime.demo_agent import Lead, make_runtime, proposal_prompt, qualify

lead = Lead(name="Acme", budget=5000.0, quote_total=3200.0)
print(qualify(lead))  # "GO" — budget covers the quote

runtime = make_runtime(config)  # a RuntimeConfig, as above
result = runtime.turn(proposal_prompt(lead), "demo-model")
print(result.response)
# PROPOSAL for Acme
# VERDICT: GO
# SETTLEMENT: total due $3200.00
runtime.close()
```

A `NO_GO` lead (budget below the quote) produces a proposal with no
`SETTLEMENT` section instead.

## Fail-loud behavior

- `KeyError` if `model` is not a key in `config.rates`.
- `CapExceeded` if a spend cap would be breached — either at the pre-call
  guard (model never called) or at the post-call bill (model was called, but
  nothing is billed or written to the ledger).
- `RetryError` if the injected `llm` raises on every retry attempt.
- `ValueError` at construction if `llm` isn't callable or `attempts < 1`.

## Known limitations

- **Requires Python 3.10+.** This floor comes from `amem`, the strictest of
  the five composed dependencies — see each dependency's own README for its
  own limitations (in particular `amem`'s default embedder, `HashEmbedder`,
  is lexical, not a trained semantic model; see its README for what
  "semantic recall" means there).
- The pre-call budget guard uses `config.estimate_tokens`, a single fixed
  estimate for every call to a given `Runtime` instance — it does not scale
  with the actual prompt length. Size it for your worst-case call, or accept
  that very large prompts might slip past the guard (they will still be
  correctly billed and capped by the *post-call* check in step 4).
- No pruning is wired in for the on-disk files: the event log and memory
  store grow without bound over the life of a `Runtime` instance. The
  underlying `promptcache` package does expose a `purge_expired()` method,
  but this facade does not call or expose it — reach for the dependency
  directly if you need that.
- Single-writer-per-file: nothing here coordinates multiple `Runtime`
  instances (e.g. from separate processes) writing to the same set of
  paths.

## Tests

`tests/test_facade.py` is a pytest-discoverable, end-to-end contract proof —
9 tests exercising the real composed dependencies (no mocks of
amem/costledger/promptcache/retrykit/jsonlstore): an import-all check across
the composite and all five deps, a qualified (GO) lead producing a proposal
containing its quote total, a NO_GO lead producing no settlement section, a
fresh turn billing exactly the expected cost and that cost showing up in
`spent("total")`, a repeated identical turn being served from cache with
`cost == 0.0` and no re-billing, a low `total_cap` blocking a turn with
`CapExceeded` and nothing billed, two completed turns producing exactly two
events and two recallable memories, a transient model failure recovering on
retry, and an unknown model name raising `KeyError`. The only intentional
changes from the original source: removing an internal path-wiring module
(`_deps.py`) that prepended private filesystem locations onto `sys.path` —
no longer needed now that the five composed packages install as ordinary
pip dependencies — and rewording two code comments that referenced that
now-removed mechanism, without changing any test's code or assertions.
Verified end-to-end against this exact packaged source, with the five
dependencies installed as genuinely separate pip packages (editable installs
of each, `agent_runtime` itself installed with no path hacking) into a
clean virtualenv, then `pytest -q`: **9 passed, 0 failed.**

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

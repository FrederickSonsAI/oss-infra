# zerocost-gateway

Stdlib-only, OpenAI-compatible LLM HTTP gateway. Routes chat-completion
requests to the lowest-`cost_rank` provider available, falling back to the
next one on failure, with a quality gate that rejects empty/too-short/
refusal-like responses.

Published on PyPI as `fs-zerocost-gateway`; the import name is
`zerocost_gateway`.

**Only one provider ships in this package: `NousProvider`**, which calls
Nous Research's free inference API. Everything else (the router, the HTTP
server, the SQLite cache, and the JSONL cost ledger) is real, tested, stdlib
code — but if you want more providers, you write and register them
yourself (see [Adding a provider](#adding-a-provider)).

## Install

```bash
pip install fs-zerocost-gateway
```

## Quickstart

```bash
# The one provider that ships: Nous Research's free inference API.
export ZGW_NOUS_TOKEN=your-nous-api-token
export ZGW_PROVIDER_NOUS_ENABLED=true

python -m zerocost_gateway.server
# Starting ZGW server on 0.0.0.0:8080
# Enabled providers: nous
```

```bash
curl -s http://localhost:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Say hello in one sentence."}]}' \
  | python -m json.tool
```

Response shape matches OpenAI's chat-completion format, plus two extra
top-level fields (`provider`, `cost_usd`):

```json
{
  "id": "chatcmpl-1234567890",
  "object": "chat.completion",
  "created": 1725000000,
  "model": "nvidia/nemotron-3-ultra:free",
  "choices": [{
    "index": 0,
    "message": {"role": "assistant", "content": "Hello! How can I help you today?"},
    "finish_reason": "stop"
  }],
  "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
  "provider": "nous",
  "cost_usd": 0.0
}
```

## Architecture

```
Client -> POST /v1/chat/completions -> ZGWRequestHandler
                                             |
                                             v
                                     Router.route(messages, ...)
                                             |
                            tries providers in ascending cost_rank order,
                            catches ProviderError, falls back to the next
                                             |
                                             v
                                    QualityGate (regex/length heuristic)
                                             |
                                             v
                                        ChatResult
```

**Key invariants**

- Providers are tried lowest-`cost_rank` first; `ProviderError` (any
  failure — timeout, HTTP error, malformed response) is caught and the
  router falls through to the next provider.
- The quality gate runs *after* a provider succeeds. A rejected result
  (too short, or matching a refusal pattern) is treated the same as a
  failure — the router moves on to the next provider.
- `model: "auto"` (or omitting `model` entirely) is resolved to `None`
  before being sent to a provider, so each provider falls back to its own
  default model instead of a literal `"auto"` string reaching an upstream API.
- Streaming (`"stream": true`) is not implemented; the server responds
  `501 Not Implemented`.

## What ships vs. what's cache/ledger-capable

`zerocost_gateway.router.Router` accepts optional `cache` and `ledger`
arguments and will use them when given — but **`create_server()` /
`python -m zerocost_gateway.server` constructs `Router(providers)` with
neither.** Running the HTTP server as shipped does **not** populate a
response cache or a cost ledger; those only activate if you build the
pieces yourself:

```python
from zerocost_gateway.router import Router
from zerocost_gateway.cache import Cache
from zerocost_gateway.ledger import Ledger
from zerocost_gateway.providers.nous import NousProvider

router = Router(
    providers=[NousProvider()],       # reads ZGW_NOUS_TOKEN itself
    cache=Cache(),                    # defaults to ~/.zgw/cache.db (or $ZGW_CACHE_PATH)
    ledger=Ledger(),                  # defaults to ~/.zgw/ledger.jsonl (or $ZGW_LEDGER_PATH)
)

result = router.route([{"role": "user", "content": "hi"}])
print(result.text, result.cost_usd)

print(router._ledger.prove_zero_spend())   # True — every shipped provider is free
print(router._ledger.summary())            # totals + per-provider breakdown
```

A second identical `router.route(...)` call (same messages/model/params)
returns the cached result from SQLite without calling the provider again —
`Cache` keys entries by a SHA-256 hash of the messages, model, and extra
params (`zerocost_gateway.base.messages_hash`).

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat completion. `stream: true` returns 501. |
| `GET`  | `/v1/models` | Lists each enabled, successfully-initialized provider's configured `models`. |
| `GET`  | `/healthz` | `{"status": "ok", "timestamp": <float>}` |

`OPTIONS` is handled for CORS preflight on all paths; every response carries
permissive CORS headers (`Access-Control-Allow-Origin: *`).

## Configuration

`zerocost_gateway.config.load()` reads an optional `zgw.yaml` (checked in
the current directory, then `/etc/zgw/zgw.yaml`) merged with `ZGW_*`
environment variables (env wins). Pass a `Config` directly to
`create_server(config=...)` instead if you don't want file/env loading.

| Field | Env var | Wired into behavior? |
|---|---|---|
| `host`, `port` | `ZGW_HOST`, `ZGW_PORT` | Yes (also read independently by `main()`) |
| `request_timeout` | `ZGW_REQUEST_TIMEOUT` | Yes — passed as the provider `timeout` kwarg |
| `default_model` | `ZGW_DEFAULT_MODEL` | No |
| `max_retries` | `ZGW_MAX_RETRIES` | No — the router does not retry a provider, it moves to the next one |
| `log_level` | `ZGW_LOG_LEVEL` | No — nothing calls `logging.basicConfig` with it |
| `extra` | — | No |

Per-provider fields (`ZGW_PROVIDER_<NAME>_<FIELD>`, e.g.
`ZGW_PROVIDER_NOUS_ENABLED=true`):

| Field | Wired into behavior? |
|---|---|
| `name`, `enabled` | Yes — selects which registered providers get instantiated |
| `models` | Yes — what `/v1/models` lists for that provider |
| `cost_rank` | **No** — every registered provider class (e.g. `NousProvider.cost_rank = 0`) is instantiated with **zero constructor arguments**, so `Router` sorts by each provider's own hardcoded class attribute, never by `ProviderConfig.cost_rank` from config. With only one shipped provider this has no visible effect; it matters the moment you register a second one. |
| `api_key`, `base_url`, `extra` | **No** — providers are always constructed as `provider_cls()`; a provider must read its own settings from the environment (as `NousProvider` reads `ZGW_NOUS_TOKEN`) rather than receiving them from `ProviderConfig`. |

If no providers are configured at all (no matching env vars, no YAML),
`load()` fills in four **disabled, non-functional placeholders**
(`openai`, `anthropic`, `groq`, `ollama`) so `Config.providers` isn't empty
— none of these names are in `PROVIDER_REGISTRY`, so enabling one without
also registering a matching provider class logs `Warning: Unknown
provider '<name>'` and skips it.

## Adding a provider

1. Write a class matching the `Provider` protocol — a zero-argument
   constructor (read your own secrets from the environment inside
   `__init__`), a `name: str` class attribute, a `cost_rank: int` class
   attribute, and a `chat(messages, *, model=None, max_tokens=1024,
   temperature=0.7, timeout=60) -> ChatResult` method that raises
   `ProviderError` on any failure:

   ```python
   # yourpkg/yourprovider.py
   import os
   from zerocost_gateway.base import ChatResult, ProviderError

   class YourProvider:
       name = "yourname"
       cost_rank = 0  # 0 = free tier

       def __init__(self):
           self.api_key = os.getenv("ZGW_YOURNAME_KEY")
           if not self.api_key:
               raise ProviderError("ZGW_YOURNAME_KEY not set")

       def chat(self, messages, *, model=None, max_tokens=1024,
                temperature=0.7, timeout=60) -> ChatResult:
           ...  # call your API; on failure: raise ProviderError(...)
           return ChatResult(
               text=..., usage={...}, cost_usd=0.0,
               provider=self.name, model=model or "your-default-model",
           )
   ```

2. Register it before starting the server:

   ```python
   from zerocost_gateway.providers import PROVIDER_REGISTRY
   from yourpkg.yourprovider import YourProvider

   PROVIDER_REGISTRY[YourProvider.name] = YourProvider
   ```

3. Enable it: `ZGW_PROVIDER_YOURNAME_ENABLED=true` (plus whatever secret
   env var your `__init__` reads).

## Known limitations

- Only `NousProvider` ships. It requires `ZGW_NOUS_TOKEN`, calls
  `https://inference-api.nousresearch.com/v1/chat/completions`, and
  defaults to the `nvidia/nemotron-3-ultra:free` model when no `model` is
  given.
- Running the HTTP server does **not** use the cache or the cost ledger —
  see [What ships vs. what's cache/ledger-capable](#what-ships-vs-whats-cacheledger-capable).
  Both are fully implemented and usable if you build a `Router` yourself.
- `ProviderConfig.cost_rank`, `.api_key`, `.base_url`, and `.extra` are
  parsed from config but never reach the provider instance (see the
  configuration table above) — every provider is constructed with zero
  arguments and must read its own settings from the environment.
- `max_retries`, `default_model`, and `log_level` are parsed but not
  currently applied anywhere.
- No streaming support (`stream: true` returns `501`).
- The YAML loader is a minimal stdlib-only subset, not a general YAML
  parser.
- `Router._cache`/`Router._ledger` writes are best-effort — a cache or
  ledger fault is swallowed (`except Exception: pass`) so it never breaks
  routing, but that also means a broken cache/ledger fails silently rather
  than surfacing an error.

## Tests

`tests/test_router.py` (6 tests) exercises `Router` in isolation with fake
in-memory providers: fallback past a failing provider, quality-gate
rejection triggering fallback, cost-rank ordering, all-providers-fail
raising `ProviderError`, the `model` parameter passing through, and an
empty provider list raising immediately.

`tests/test_facade.py` (1 test, `test_facade_end_to_end`) is the coverage
the router-only suite lacks: it registers a network-free fake provider,
builds a `Config`, starts the real `ThreadingHTTPServer` via
`create_server()` on an OS-assigned port, and drives live HTTP requests
against every endpoint — the chat-completion happy path, `model: "auto"`
resolving to the provider's own default, a 400 on a missing `messages`
field, `/v1/models` listing only the enabled provider's models, `/healthz`,
and a 404 on an unknown route. A prior internal verification run against
this same source is documented as 7 passed / 0 failed (6 router + 1
facade). While preparing this release the shipped test suite was also run
locally (Python 3.12 + pytest) against the exact files in this package,
independently confirming 7 passed / 0 failed.

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

# oss-infra

Eight small, stdlib-only Python packages, extracted from production use at
[Frederick & Sons](https://frederickandsons.xyz) and open-sourced as standalone
libraries. Each has its own `pyproject.toml`, test suite, and README — install
only the ones you need.

None of these depend on each other or on any Frederick & Sons product; they're
independently usable, zero-dependency building blocks.

| Package | PyPI | What it does |
|---|---|---|
| [`costledger`](costledger/) | `fs-costledger` | Append-only JSONL ledger for LLM API spend, with optional budget caps enforced before a call is recorded. |
| [`promptcache`](promptcache/) | `fs-promptcache` | Content-addressed cache for LLM prompt/response pairs, JSONL-backed with TTL expiry. |
| [`tokenbucket`](tokenbucket/) | `fs-tokenbucket` | Rate limiting: token bucket + sliding-window counter behind one thread-safe interface. |
| [`retrykit`](retrykit/) | `fs-retrykit` | Retry with exponential backoff + jitter, plus a 3-state circuit breaker. |
| [`jsonlstore`](jsonlstore/) | `fs-jsonlstore` | Append-only JSONL event store with atomic appends and query/tail/aggregate. |
| [`mdreport`](mdreport/) | `fs-mdreport` | Fluent builder for Markdown reports — headings, tables, code blocks, deterministic output. |
| [`vecmemo`](vecmemo/) | `fs-vecmemo` | Tiny in-memory vector index: cosine-ranked recall, no network calls. |
| [`amem`](amem/) | `fs-amem` | Durable agent memory: store, recall, consolidate, reflect. Ships a lexical `HashEmbedder` by default — see its README for the honesty note on what "semantic recall" means here. |

## Install

Each package lives in its own subdirectory with its own `pyproject.toml`. Until
they're on PyPI, install directly from a subdirectory of this repo:

```bash
pip install "git+https://github.com/FrederickSonsAI/oss-infra.git#subdirectory=costledger"
```

Swap `costledger` for any of the eight directory names above.

## Why these exist

Each was built to solve a specific, narrow production problem (LLM cost
tracking, prompt caching, rate limiting, etc.) with zero third-party
dependencies, then tested in isolation with its own contract-style test suite.
They're genuinely useful on their own, so we're releasing them separately
rather than leaving them buried inside a larger private codebase.

## License

MIT, per-package (see each package's own `LICENSE`). Copyright (c) 2026
Frederick & Sons.

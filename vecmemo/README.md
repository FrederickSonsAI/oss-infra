# vecmemo

A tiny, dependency-free in-memory vector index for Python: add text or
vectors under an id, get cosine-ranked recall back. No network calls, no
model downloads, no config.

## What this actually does (read this before you reach for "search")

vecmemo's default embedder (`hash_embed`) turns text into a vector by
extracting tokens and hashing each one into a fixed bucket with
`hashlib.blake2b` — feature hashing, sometimes called "the hashing trick" —
then L2-normalizing the result. It works via **deterministic, dependency-free,
hash-based feature vectors scored with cosine similarity** — not a learned
model, and not semantic search: two pieces of text score high
together only when they share tokens (or coincidentally collide into the same
hash buckets). It has no notion that "hates onboarding modals" and "dislikes
intro popups" mean the same thing — those phrases share zero tokens, so their
vectors land close to orthogonal.

That makes vecmemo genuinely useful for exact/near-exact matching,
keyword-overlap recall, fast in-memory deduplication, and as a pluggable
fallback when a real embedding model isn't available or isn't worth the
dependency. It is **not** a replacement for a real embedding model (OpenAI,
Sentence-Transformers, etc.) when true semantic matching is what you actually
need — in that case, compute your own vectors and hand them to `add`/`search`
directly (see below); the rest of vecmemo (storage, ranking, tie-breaking)
works identically either way.

## Install

```bash
pip install fs-vecmemo
```

The distribution name has the `fs-` prefix; the import name does not:

```python
import vecmemo
```

## Quickstart

```python
from vecmemo import VecMemo

memo = VecMemo(dim=64)  # every record and query is a length-64 vector

memo.add("note-1", "user prefers dark mode and hates onboarding modals", meta={"source": "chat"})
memo.add("note-2", "checkout button is misaligned on mobile safari", meta={"source": "bug-report"})

# Exact/near-exact text match: searching the same text back returns that id
# as the top hit, with score ~1.0 (identical tokens -> identical vector).
hits = memo.search("user prefers dark mode and hates onboarding modals", k=2)
print(hits[0].id, round(hits[0].score, 3), hits[0].meta)
# -> note-1 1.0 {'source': 'chat'}

# note-2 shares no tokens with that query, so it scores far lower -- there's
# no semantic understanding here, just token/hash overlap.

memo.get("note-2")     # direct lookup by id -- score is always exactly 1.0
len(memo)               # -> 2
memo.delete("note-2")   # -> True
```

You can skip the built-in embedder entirely and hand vecmemo precomputed
vectors instead (from a real embedding model, or anything else) — `add` and
`search` both accept a `list[float]` of length `dim` in place of a string:

```python
raw = VecMemo(dim=3)
raw.add("doc-a", [0.0, 1.0, 0.0])
raw.add("doc-b", [1.0, 0.0, 0.0])
raw.search([0.0, 1.0, 0.0], k=1)[0].id
# -> 'doc-a'
```

## API

- `VecMemo(dim: int)` — construct a fixed-dimension index. Raises `ValueError` if `dim < 1`.
- `.add(id, item, meta=None, *, salience=0.0) -> None` — upsert, last-writer-wins by `id`. `item` is `str` (embedded via `hash_embed`) or `list[float]` of length `dim` (L2-normalized and stored as-is).
- `.search(query, k=5) -> list[Hit]` — top-`k` by cosine similarity; ties broken by recency, then `salience`, then `id` ascending — fully deterministic.
- `.get(id: str) -> Hit | None` — direct lookup; `score` is always `1.0`.
- `.delete(id: str) -> bool`
- `len(memo)` — record count.
- `Hit` — dataclass: `id: str`, `score: float`, `meta: dict`.

The package is four small modules composed by one facade: `vecmemo/embed.py`
(hashing + L2 normalization), `vecmemo/similarity.py` (cosine + ranking),
`vecmemo/store.py` (id-keyed record storage, last-writer-wins), and
`vecmemo/index.py` (the `VecMemo` facade above). `embed`, `similarity`, and
`store` don't import each other — `index` is the only module that wires them
together.

## Stdlib-only

Zero runtime dependencies. The whole package imports only `hashlib`, `math`,
`re`, `time`, `dataclasses`, and `typing` — all standard library. Nothing to
vendor, nothing to pin, nothing that can go stale under you. Python 3.8+.

## Tests

12 tests in `tests/test_facade.py`, one per behavioral spec statement
(dimension validation, deterministic hashing, upsert semantics, `k`
semantics, recency/salience/id tie-breaking, cosine edge cases, stdlib-only
import). The suite is a plain stdlib harness with no pytest dependency to
run it, though it's also pytest-collectible:

```bash
pip install -e .
python3 tests/test_facade.py     # stdlib harness; exit 0 == all green
# or
pytest -q                        # same tests, pytest runner
```

## Pairs with fs-amem

vecmemo's hash-embedding approach is also the default, swappable embedder
inside `fs-amem`, a related Frederick & Sons open-source release (an agent
memory substrate). Same honesty caveat applies there: solid for
zero-dependency lexical recall, swap in a real embedder when semantic
matching is what you actually need.

## License

MIT — see [LICENSE](LICENSE).

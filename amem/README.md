# agent-memory-substrate

Every agent is amnesiac by default. This library gives it durable, queryable memory and a self-improvement loop — with **zero external dependencies** and a clean injection point for real embedders/LLMs.

**Honesty note on the default embedder:** out of the box, recall runs on `HashEmbedder` — a
deterministic bag-of-tokens hash (see "Swapping in a Real Embedder" below), which is *lexical*
keyword-overlap, not learned semantic similarity. It will not know that "hates onboarding
modals" and "dislikes intro popups" mean the same thing. That's a real, useful property (zero
deps, zero network calls, fully deterministic and testable) — just not what "semantic recall"
usually implies. Plug in a real embedder (one line, shown below) when you need actual semantic
matching; the store/recall/consolidation logic is identical either way.

`pip install fs-amem` (or vendor the `amem/` directory directly).

---

## Quickstart

`AgentMemory` is the one class most callers need — it wires storage, recall,
consolidation, and reflection together with sane defaults (`HashEmbedder`,
no LLM). Every line below is copy-paste runnable against the actual package,
not illustrative pseudocode.

```python
from amem import AgentMemory

# 1. Open a store (sqlite file, created if missing). HashEmbedder(dim=256) and
#    llm=None are the defaults — pass embedder=/llm= to override (see below).
mem = AgentMemory("agent.db")

# 2. Remember something
m = mem.remember(
    "User prefers dark mode and hates onboarding modals.",
    kind="fact",
    metadata={"source": "chat", "session": "abc-123"},
    salience=0.8,
)
print(f"Stored {m.id}")

# 3. Recall (top-k by blended score — lexical with the default HashEmbedder,
#    semantic once you swap in a real embedder, see below)
results = mem.recall("What UI prefs does the user have?", k=5)
for r in results:
    print(f"[{r.score:.3f}] {r.memory.text}")

# 4. Consolidate: merge near-duplicate memories (cosine >= 0.92), decay old
#    ones' salience. Returns the number of memories removed by dedup.
removed = mem.consolidate()
print(f"Consolidated: removed {removed} near-duplicate memories")

# 5. Reflect: turn action->outcome records into durable "lesson" memories.
#    Needs a real llm= (see LLM Protocol below) — with llm=None this is a
#    no-op that returns [] rather than raising, so don't expect lessons
#    until you inject one.
lessons = mem.reflect([
    {"action": "sent onboarding email", "outcome": "user unsubscribed", "success": False},
])

mem.close()  # or: with AgentMemory("agent.db") as mem: ...
```

**That's it.** No API keys, no network calls, no heavy deps by default. Swap in
a real embedder/LLM (one line each) when you want actual semantic recall or
working reflection — shown below.

For direct access to the lower-level pieces (`MemoryStore`, `Recaller`,
`Consolidator`, `Reflector`, `HashEmbedder`) instead of the `AgentMemory`
facade, they're re-exported from the top-level package too:
`from amem import MemoryStore, Recaller, Consolidator, Reflector, HashEmbedder`.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        MemoryStore                            │
│  SQLite (id, kind, text, metadata_json, ts, salience, vec)   │
│  add()  get()  all()  by_kind()  delete()                    │
└─────────────────────────────────────────────────────────────┘
                              ▲
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
       ┌────────────┐ ┌─────────────┐ ┌──────────────┐
       │  Recaller  │ │Consolidator │ │  Reflector   │
       │            │ │             │ │              │
       │ cosine +   │ │ pairwise    │ │ LLM prompt   │
       │ recency +  │ │ cosine      │ │ over caller- │
       │ salience   │ │ dedup +     │ │ supplied     │
       │ → score    │ │ decay       │ │ outcomes     │
       └────────────┘ └─────────────┘ └──────────────┘
              ▲               ▲               ▲
              │               │               │
              └───────────────┼───────────────┘
                              │
                     ┌────────┴────────┐
                     │   Embedder      │
                     │  (protocol)     │
                     │  HashEmbedder   │
                     │  (stdlib)       │
                     └─────────────────┘
```

### Components

| Component | Responsibility | Depends On |
|-----------|----------------|------------|
| `MemoryStore` | Durable persistence, CRUD, vector JSON storage | `sqlite3` (stdlib) |
| `Recaller` | `recall(query, k)` → blended cosine + recency + salience score | `MemoryStore`, `Embedder` |
| `Consolidator` | `dedup()` merges near-duplicates (pairwise cosine), `decay()` ages salience down, `summarize_cluster()` (opt-in, needs `LLM`) | `MemoryStore`, `Embedder`, optional `LLM` |
| `Reflector` | `reflect(outcomes)` — prompts an `LLM` with caller-supplied action→outcome records, writes lesson memories | `MemoryStore`, `LLM` (required — silently returns `[]` without one) |
| `HashEmbedder` | Deterministic bag-of-tokens → fixed-dim L2-normalized vector | `hashlib`, `math` (stdlib) |

### Blended Recall Score

```python
score = (w_sim * cosine_sim) + (w_rec * exp(-recency_lambda * age_seconds)) + (w_sal * salience)
# defaults: w_sim=1.0, w_rec=1e-3, w_sal=1e-4, recency_lambda=8e-6 (~1-day half-life)
```

- `cosine_sim`: query vector · memory vector (both L2-normalized)
- the exponential recency term and salience are deliberately small relative to
  `w_sim` — they're tie-breakers among similarity-relevant results, not
  co-equal ranking factors. Equal weights would let a fresh, irrelevant memory
  outrank an old, on-topic one.

Weights are per-instance fields on `Recaller` (`w_sim`, `w_rec`, `w_sal`,
`recency_lambda`) — set them when constructing it, e.g.
`Recaller(store, embedder, w_rec=1e-2)`.

---

## Swapping in a Real Embedder / LLM

### Embedder Protocol

```python
class Embedder:
    def embed(self, text: str) -> list[float]: ...
```

`HashEmbedder(dim=256)` is the default. Implement your own:

```python
class OpenAIEmbedder:
    def __init__(self, client, model="text-embedding-3-small"):
        self.client = client
        self.model = model

    def embed(self, text: str) -> list[float]:
        resp = self.client.embeddings.create(model=self.model, input=text)
        return resp.data[0].embedding

# Use it
from openai import OpenAI
from amem import AgentMemory

mem = AgentMemory("agent.db", embedder=OpenAIEmbedder(OpenAI()))
```

### LLM Protocol

```python
class LLM:
    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str: ...
```

Only used by `Reflector` (`mem.reflect(...)`, to generate lesson memories from
outcomes) and, if you call it directly, `Consolidator.summarize_cluster()`
(narrative cluster summaries — not invoked automatically by `mem.consolidate()`,
which only dedups + decays; see the Architecture section).

```python
class OpenAIClient:
    def __init__(self, client, model="gpt-4o-mini"):
        self.client = client
        self.model = model

    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str:
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        resp = self.client.chat.completions.create(
            model=self.model, messages=msgs, max_tokens=max_tokens
        )
        return resp.choices[0].message.content

# Use it
from openai import OpenAI
from amem import AgentMemory

mem = AgentMemory("agent.db", llm=OpenAIClient(OpenAI()))
lessons = mem.reflect([{"action": "...", "outcome": "...", "success": True}])
```

**No other changes required.** The store, recall, and consolidation logic stay identical.

---

## Data Model

```python
@dataclass
class Memory:
    id: str                 # uuid4
    kind: str               # e.g., "fact", "episode", "preference", "reflection"
    text: str               # human-readable content
    metadata: dict          # arbitrary JSON-serializable context
    ts: float               # unix epoch (time.time())
    salience: float         # 0.0–1.0, importance weight
    vector: list[float] | None  # L2-normalized embedding

@dataclass
class Recall:
    memory: Memory
    score: float            # blended recall score (higher = better match)
```

Vectors stored as JSON arrays in sqlite. `vector` is `None` until `remember()` embeds it.

---

## Testing Without External Deps

The entire test suite runs with `HashEmbedder` and `llm=None`. No mocks needed for core logic.

```bash
pytest -v
```

---

## License

MIT. Use it, fork it, embed it.

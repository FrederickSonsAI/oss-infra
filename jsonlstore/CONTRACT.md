# jsonlstore — Interface Contract (stdlib-only, contract-first)

An append-only JSONL event store for agent observability. Every record is one
JSON object on one line. Appends are atomic (one `write()` of a single
newline-terminated line under an exclusive lock, so concurrent writers never
interleave partial lines). Reads stream the file lazily. Aggregation counts
records grouped by a field. The package is **stdlib-only** (`json`, `os`,
`fcntl`, `time`, `pathlib`, `typing` — verified against the actual import
statements in `jsonlstore/*.py`; no third-party dependency).

## Design rules honored
- Acyclic import graph; exactly ONE owning module per public symbol.
- Single facade entrypoint: `jsonlstore.JsonlStore`.
- Fail loud: malformed lines raise `CorruptRecordError` (no silent skip) unless
  the caller opts into `skip_corrupt=True`.
- Forward-slash / `pathlib` paths only (Hard Rule 7). No backslash separators.

## Module graph (import direction → points at dependency)

```
errors.py        (leaf, no intra-package imports)
record.py        -> errors
io_atomic.py     -> errors
query.py         -> record
store.py         -> errors, record, io_atomic, query     (FACADE)
__init__.py      -> store, query, record, errors          (re-exports)
```

`store.py` is the only module that wires the others together. No module imports
from a module that (transitively) imports it back.

---

## Module: `jsonlstore/errors.py`
Purpose: Exception types shared package-wide. Leaf module, imports nothing
from the package.

| Symbol | Kind | Signature | Doc |
|---|---|---|---|
| `JsonlStoreError` | class | `class JsonlStoreError(Exception)` | Base class for all package errors. |
| `CorruptRecordError` | class | `class CorruptRecordError(JsonlStoreError)` | Raised when a stored line is not valid JSON or not a JSON object. Carries `.lineno: int` and `.raw: str`. |

---

## Module: `jsonlstore/record.py`
Purpose: Serialize/deserialize a single record and assign a monotonic-ish
timestamp. Imports: `errors`.

| Symbol | Kind | Signature | Doc |
|---|---|---|---|
| `Record` | type alias | `Record = dict[str, object]` | A stored event: a plain JSON-object dict. |
| `now_ts` | function | `def now_ts() -> float` | Current Unix epoch seconds (`time.time()`). Used to stamp `ts` when absent. |
| `encode` | function | `def encode(record: Record, *, ts_field: str = "ts") -> str` | Return a single JSON line (no trailing newline) for `record`. If `ts_field` not present, injects `now_ts()`. Raises `TypeError` if `record` is not a dict or not JSON-serializable. |
| `decode` | function | `def decode(line: str, lineno: int = -1) -> Record` | Parse one JSONL line into a `Record`. Raises `CorruptRecordError(lineno, raw=line)` if not valid JSON or not a JSON object. |

---

## Module: `jsonlstore/io_atomic.py`
Purpose: Atomic append and lazy line iteration over a JSONL file. Imports:
`errors`.

| Symbol | Kind | Signature | Doc |
|---|---|---|---|
| `atomic_append_line` | function | `def atomic_append_line(path: pathlib.Path, line: str) -> None` | Append `line + "\n"` to `path` as ONE locked write (`fcntl.flock` LOCK_EX, `O_APPEND`). Creates the file and parent dirs if missing. The newline is always written so partial lines are impossible. |
| `iter_lines` | function | `def iter_lines(path: pathlib.Path) -> Iterator[tuple[int, str]]` | Yield `(lineno, line_without_newline)` for each non-empty line, 1-based, in file order. Missing file yields nothing (empty store, not an error). Blank lines are skipped. |
| `count_lines` | function | `def count_lines(path: pathlib.Path) -> int` | Number of non-empty lines. Missing file → 0. |
| `tail_lines` | function | `def tail_lines(path: pathlib.Path, n: int) -> list[str]` | Last `n` non-empty lines (without newline), in file order. `n <= 0` → `[]`. Missing file → `[]`. Reads from the end without loading the whole file when feasible. |

---

## Module: `jsonlstore/query.py`
Purpose: Pure predicates and selectors over decoded records — no I/O. Imports:
`record`.

| Symbol | Kind | Signature | Doc |
|---|---|---|---|
| `Predicate` | type alias | `Predicate = Callable[[Record], bool]` | A record filter. |
| `match_field` | function | `def match_field(field: str, value: object) -> Predicate` | Predicate true when `record.get(field) == value`. |
| `match_since` | function | `def match_since(since: float, *, ts_field: str = "ts") -> Predicate` | Predicate true when `float(record.get(ts_field, 0)) >= since`. |
| `match_all` | function | `def match_all(*predicates: Predicate) -> Predicate` | AND-combine predicates; empty → always true. |
| `count_by` | function | `def count_by(records: Iterable[Record], field: str) -> dict[object, int]` | Group `records` by `record.get(field)` and count. Records missing `field` count under key `None`. Insertion-ordered (uses `collections.Counter` semantics, returned as a plain dict). |

---

## Module: `jsonlstore/store.py`  (FACADE — entrypoint)
Purpose: `JsonlStore(path)` facade wiring record codec + atomic I/O + query.
Imports: `errors`, `record`, `io_atomic`, `query`.

| Symbol | Kind | Signature | Doc |
|---|---|---|---|
| `JsonlStore` | class | `class JsonlStore` | Append-only JSONL event store at a single path. |
| `JsonlStore.__init__` | method | `def __init__(self, path: str \| pathlib.Path, *, ts_field: str = "ts") -> None` | Bind to `path` (not opened/created until first append). `ts_field` names the timestamp key stamped on append and read by `since`. |
| `JsonlStore.path` | property | `def path(self) -> pathlib.Path` | The resolved store path. |
| `JsonlStore.append` | method | `def append(self, record: Record) -> Record` | Atomically append one record. Stamps `ts_field` with `now_ts()` if absent and returns the stored record (with `ts`). Raises `TypeError` on non-dict / non-serializable. |
| `JsonlStore.extend` | method | `def extend(self, records: Iterable[Record]) -> int` | Append many records (each atomic); returns count appended. |
| `JsonlStore.query` | method | `def query(self, predicate: Predicate \| None = None, *, since: float \| None = None, field: str \| None = None, value: object = None, skip_corrupt: bool = False) -> list[Record]` | Return matching records in file order. `predicate`, `since`, and (`field`,`value`) are AND-combined; all-None returns every record. Corrupt lines raise `CorruptRecordError` unless `skip_corrupt=True`. |
| `JsonlStore.iter` | method | `def iter(self, predicate: Predicate \| None = None, *, skip_corrupt: bool = False) -> Iterator[Record]` | Lazy streaming variant of `query` (predicate-only). |
| `JsonlStore.tail` | method | `def tail(self, n: int) -> list[Record]` | Last `n` records in file order. `n <= 0` → `[]`. Corrupt tail lines raise `CorruptRecordError`. |
| `JsonlStore.count` | method | `def count(self) -> int` | Total record count (non-empty lines). |
| `JsonlStore.aggregate` | method | `def aggregate(self, field: str, *, predicate: Predicate \| None = None) -> dict[object, int]` | Count records grouped by `field` (missing → `None`), optionally pre-filtered by `predicate`. |

---

## Module: `jsonlstore/__init__.py`
Purpose: Public surface. Re-exports the facade and helpers. Imports: `store`,
`query`, `record`, `errors`.

`__all__ = ["JsonlStore", "Record", "Predicate", "match_field", "match_since",
"match_all", "count_by", "now_ts", "JsonlStoreError", "CorruptRecordError"]`

Entrypoint: `jsonlstore.JsonlStore`.

---

## Behavioral spec (end-to-end assertable)

1. `JsonlStore(p).append({"event": "x"})` returns a dict containing key `"ts"` with a float value, and creates file `p` with exactly one line.
2. Each `append` adds exactly one newline-terminated line; after N appends `count()` == N and the file has N non-empty lines.
3. A record passed to `append` with an explicit `ts` keeps that value (not overwritten).
4. `query()` with no filter returns all appended records in append order.
5. `query(field="event", value="login")` returns only records whose `event` field equals `"login"`.
6. `query(since=t)` returns only records with `ts >= t`; records appended before `t` are excluded.
7. `query(predicate=lambda r: r["n"] > 5)` returns only records satisfying the predicate.
8. Combined `query(field="kind", value="err", since=t)` AND-combines: a record must match both to be returned.
9. `tail(3)` returns the last 3 appended records in file order; `tail(0)` returns `[]`; `tail(n)` with n > count returns all records.
10. `aggregate("level")` returns a dict mapping each distinct `level` value to its count, summing to `count()`; records missing `level` are counted under key `None`.
11. `aggregate("level", predicate=match_since(t))` counts only records matching the predicate.
12. A file line that is not valid JSON causes `query()`/`tail()` to raise `CorruptRecordError` with the offending `.lineno` and `.raw`; `query(skip_corrupt=True)` returns the valid records and omits the bad line.
13. A JSON line that parses to a non-object (e.g. `[1,2]` or `"str"`) is treated as corrupt and raises `CorruptRecordError`.
14. Operating on a `JsonlStore` whose path does not yet exist: `count()` == 0, `query()` == `[]`, `tail(5)` == `[]` (missing file is an empty store, never an error).
15. Two `JsonlStore` instances appending concurrently to the same path produce a file whose every line is independently valid JSON (no interleaved/torn lines), and total line count equals total appends.
16. `extend([r1, r2, r3])` returns 3 and is observable as 3 records via `query()`.
17. `append` of a non-dict (e.g. a list or string) raises `TypeError` and writes nothing.
18. `store.path` is a `pathlib.Path` and equals the resolved input path.

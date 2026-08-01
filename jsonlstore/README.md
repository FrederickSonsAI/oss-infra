# jsonlstore

Append-only JSONL event store: atomic appends, and query/tail/aggregate over
the result. One JSON object per line, one file per store. No server, no
schema migration, no third-party dependencies.

## Install

```bash
pip install fs-jsonlstore
```

The PyPI distribution name is `fs-jsonlstore`; the import name is `jsonlstore`:

```python
import jsonlstore
```

Requires Python 3.9+. **POSIX only** (Linux, macOS, WSL) — the durability
mechanism below is built on `fcntl.flock`, which does not exist on native
Windows, so `import jsonlstore` will fail there.

## Usage

```python
from jsonlstore import JsonlStore

store = JsonlStore("events.jsonl")

store.append({"event": "login", "user": "alice"})
store.append({"event": "logout", "user": "alice"})

store.count()
# -> 2

store.query(field="event", value="login")
# -> [{"event": "login", "user": "alice", "ts": 1755000000.123456}]

store.tail(1)
# -> [{"event": "logout", "user": "alice", "ts": 1755000000.234567}]

store.aggregate("event")
# -> {"login": 1, "logout": 1}
```

`append()` stamps a `ts` key (`time.time()`, a float) onto any record that
doesn't already carry one, and returns the exact dict that was written —
including the stamped timestamp — so the caller never has to guess what
landed on disk. A store bound to a file that doesn't exist yet behaves as an
empty store: `count() == 0`, `query() == []`, `tail(n) == []`, no exception.

Other entry points on `JsonlStore`:

| Method | Does |
|---|---|
| `extend(records)` | Append many records (each its own atomic write); returns the count appended. |
| `query(predicate=None, *, since=None, field=None, value=None, skip_corrupt=False)` | Return matching records in file order. `predicate` / `since` / `(field, value)` AND-combine. |
| `iter(predicate=None, *, skip_corrupt=False)` | Same filtering as `query`, but a generator — the file is streamed, never loaded whole. |
| `tail(n)` | Last `n` records, in file order. |
| `aggregate(field, *, predicate=None)` | `{value: count}` grouped by `field`; records missing `field` count under key `None`. |

A line that isn't valid JSON, or that parses to something other than a JSON
object, raises `CorruptRecordError` (carrying `.lineno` and `.raw`) from
`query`/`iter`/`tail`, unless you pass `skip_corrupt=True`. Also re-exported
from the top-level package: `Record`, `Predicate`, `match_field`,
`match_since`, `match_all`, `count_by`, `now_ts`, `JsonlStoreError`.

## Durability

Every `append()` goes through one call to `atomic_append_line()`
(`jsonlstore/io_atomic.py`):

- the file descriptor is opened with `O_APPEND`, so the kernel — not the
  application — positions each write at end-of-file;
- an exclusive `fcntl.flock(LOCK_EX)` is held around that single write, so
  two `JsonlStore` instances (threads or processes) appending to the same
  path never interleave;
- the line and its trailing newline are encoded as one `bytes` payload
  *before* the lock is taken, and written in a `while view:` loop that keeps
  calling `os.write()` on the remaining `memoryview` slice until the whole
  payload has landed — so a short write (the kernel accepting fewer bytes
  than requested) can't leave a truncated, newline-less line on disk.

The result: there is no window in which a partial or interleaved line is
observable, even under concurrent writers. This is asserted directly —
`tests/test_facade.py` spins up 4 threads each appending 200 records
concurrently to one file and checks that all 800 lines parse as independent
JSON objects with none torn or interleaved.

`tail(n)` (`io_atomic.tail_lines`) reads backward from the end of the file in
8 KiB chunks via `os.lseek`/`os.read`, stopping as soon as it has buffered
enough newline-separated segments to satisfy `n` — it never loads the whole
file into memory to return the last few records, however large the file is.

## Dependencies

None. Every import across `jsonlstore/*.py` is standard library: `json`,
`os`, `fcntl`, `pathlib`, `time`, `typing`.

## Tests

`tests/test_facade.py` is a small stdlib-only harness (no pytest) that
asserts 18 numbered behavioral specs end-to-end through the public
`jsonlstore.JsonlStore` entrypoint only — append/query/tail/aggregate
semantics, corrupt-line handling, missing-file-as-empty-store, and the
concurrent-writer torn-line check described above. Run it from the package
root:

```bash
pip install -e .
python3 tests/test_facade.py
```

Exit code `0` means all 18 passed; the script also prints a `[PASS]`/`[FAIL]`
line per spec. Each spec is one numbered statement in `CONTRACT.md`, which
also has the full module graph and symbol table if you want the API surface
without reading the source.

## Note on sibling F&S packages

Two other F&S packages — `fs-costledger` and `fs-promptcache` — currently
implement their own JSONL append/parse logic independently (plain
`open(path, "a")`, no file lock) instead of depending on this package. That's
duplicated ground with a weaker durability guarantee than the mechanism
above, and worth collapsing onto `jsonlstore` — not something that's already
been done.

## License

MIT — see `LICENSE`.

"""End-to-end behavioral proof for jsonlstore through the public entrypoint.

Stdlib-only harness (no pytest). Each test asserts exactly one numbered
behavioral_spec statement from CONTRACT.md, driven entirely through
``jsonlstore.JsonlStore`` and the public re-exports.

Run:  python3 tests/test_facade.py     (from the package root)
Exit code 0 == all specs green.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import traceback
from pathlib import Path

# Import strictly through the public surface (the entrypoint contract).
import jsonlstore
from jsonlstore import (
    JsonlStore,
    CorruptRecordError,
    match_since,
)


# --------------------------------------------------------------------------
# tiny test scaffolding
# --------------------------------------------------------------------------
_RESULTS: list[tuple[str, bool, str]] = []


def _tmp_path() -> Path:
    d = tempfile.mkdtemp(prefix="jsonlstore_test_")
    return Path(d) / "events.jsonl"


def _nonempty_lines(p: Path) -> list[str]:
    if not p.exists():
        return []
    with p.open("r", encoding="utf-8") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.rstrip("\n") != ""]


def run(name: str, fn) -> None:
    try:
        fn()
        _RESULTS.append((name, True, ""))
    except Exception:
        _RESULTS.append((name, False, traceback.format_exc()))


# --------------------------------------------------------------------------
# spec 1
# --------------------------------------------------------------------------
def spec_01_append_returns_ts_and_creates_one_line():
    p = _tmp_path()
    s = JsonlStore(p)
    out = s.append({"event": "x"})
    assert isinstance(out, dict), out
    assert "ts" in out, out
    assert isinstance(out["ts"], float), type(out["ts"])
    assert s.path.exists(), "file not created"
    assert len(_nonempty_lines(s.path)) == 1, _nonempty_lines(s.path)


# --------------------------------------------------------------------------
# spec 2
# --------------------------------------------------------------------------
def spec_02_each_append_one_line():
    p = _tmp_path()
    s = JsonlStore(p)
    N = 7
    for i in range(N):
        s.append({"i": i})
    assert s.count() == N, s.count()
    assert len(_nonempty_lines(s.path)) == N, _nonempty_lines(s.path)


# --------------------------------------------------------------------------
# spec 3
# --------------------------------------------------------------------------
def spec_03_explicit_ts_preserved():
    p = _tmp_path()
    s = JsonlStore(p)
    out = s.append({"event": "x", "ts": 123.5})
    assert out["ts"] == 123.5, out
    got = s.query()[0]
    assert got["ts"] == 123.5, got


# --------------------------------------------------------------------------
# spec 4
# --------------------------------------------------------------------------
def spec_04_query_all_in_order():
    p = _tmp_path()
    s = JsonlStore(p)
    for i in range(5):
        s.append({"i": i})
    got = [r["i"] for r in s.query()]
    assert got == [0, 1, 2, 3, 4], got


# --------------------------------------------------------------------------
# spec 5
# --------------------------------------------------------------------------
def spec_05_query_field_value():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"event": "login", "u": 1})
    s.append({"event": "logout", "u": 2})
    s.append({"event": "login", "u": 3})
    got = s.query(field="event", value="login")
    assert len(got) == 2, got
    assert all(r["event"] == "login" for r in got), got
    assert [r["u"] for r in got] == [1, 3], got


# --------------------------------------------------------------------------
# spec 6
# --------------------------------------------------------------------------
def spec_06_query_since():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"event": "a", "ts": 100.0})
    s.append({"event": "b", "ts": 200.0})
    s.append({"event": "c", "ts": 300.0})
    got = s.query(since=200.0)
    assert [r["event"] for r in got] == ["b", "c"], got


# --------------------------------------------------------------------------
# spec 7
# --------------------------------------------------------------------------
def spec_07_query_predicate():
    p = _tmp_path()
    s = JsonlStore(p)
    for n in [3, 6, 9, 1, 8]:
        s.append({"n": n})
    got = s.query(predicate=lambda r: r["n"] > 5)
    assert sorted(r["n"] for r in got) == [6, 8, 9], got


# --------------------------------------------------------------------------
# spec 8
# --------------------------------------------------------------------------
def spec_08_combined_and():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"kind": "err", "ts": 50.0})    # fails since
    s.append({"kind": "ok", "ts": 500.0})    # fails field
    s.append({"kind": "err", "ts": 500.0})   # matches both
    got = s.query(field="kind", value="err", since=100.0)
    assert len(got) == 1, got
    assert got[0]["ts"] == 500.0 and got[0]["kind"] == "err", got


# --------------------------------------------------------------------------
# spec 9
# --------------------------------------------------------------------------
def spec_09_tail():
    p = _tmp_path()
    s = JsonlStore(p)
    for i in range(6):
        s.append({"i": i})
    last3 = [r["i"] for r in s.tail(3)]
    assert last3 == [3, 4, 5], last3
    assert s.tail(0) == [], s.tail(0)
    over = [r["i"] for r in s.tail(100)]
    assert over == [0, 1, 2, 3, 4, 5], over


# --------------------------------------------------------------------------
# spec 10
# --------------------------------------------------------------------------
def spec_10_aggregate():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"level": "info"})
    s.append({"level": "info"})
    s.append({"level": "warn"})
    s.append({"other": 1})  # missing level -> None
    agg = s.aggregate("level")
    assert agg == {"info": 2, "warn": 1, None: 1}, agg
    assert sum(agg.values()) == s.count(), (agg, s.count())


# --------------------------------------------------------------------------
# spec 11
# --------------------------------------------------------------------------
def spec_11_aggregate_predicate():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"level": "info", "ts": 10.0})
    s.append({"level": "info", "ts": 500.0})
    s.append({"level": "warn", "ts": 600.0})
    agg = s.aggregate("level", predicate=match_since(100.0))
    assert agg == {"info": 1, "warn": 1}, agg


# --------------------------------------------------------------------------
# spec 12
# --------------------------------------------------------------------------
def spec_12_corrupt_raises_and_skip():
    p = _tmp_path()
    s = JsonlStore(p)
    s.append({"event": "good1"})
    # append a raw bad line directly to the file
    with p.open("a", encoding="utf-8") as fh:
        fh.write("this is not json\n")
    s.append({"event": "good2"})

    raised = False
    try:
        s.query()
    except CorruptRecordError as e:
        raised = True
        assert e.lineno == 2, e.lineno
        assert e.raw == "this is not json", repr(e.raw)
    assert raised, "query() did not raise on corrupt line"

    # tail also raises
    raised = False
    try:
        s.tail(3)
    except CorruptRecordError:
        raised = True
    assert raised, "tail() did not raise on corrupt line"

    # skip_corrupt yields the valid records, omits the bad line
    got = s.query(skip_corrupt=True)
    assert [r["event"] for r in got] == ["good1", "good2"], got


# --------------------------------------------------------------------------
# spec 13
# --------------------------------------------------------------------------
def spec_13_non_object_is_corrupt():
    for bad in ("[1,2]", '"str"', "42"):
        p = _tmp_path()
        s = JsonlStore(p)
        with p.open("w", encoding="utf-8") as fh:
            fh.write(bad + "\n")
        raised = False
        try:
            s.query()
        except CorruptRecordError as e:
            raised = True
            assert e.raw == bad, (bad, e.raw)
        assert raised, f"non-object {bad!r} did not raise"


# --------------------------------------------------------------------------
# spec 14
# --------------------------------------------------------------------------
def spec_14_missing_file_is_empty_store():
    d = tempfile.mkdtemp(prefix="jsonlstore_test_")
    p = Path(d) / "nope.jsonl"
    assert not p.exists()
    s = JsonlStore(p)
    assert s.count() == 0, s.count()
    assert s.query() == [], s.query()
    assert s.tail(5) == [], s.tail(5)


# --------------------------------------------------------------------------
# spec 15
# --------------------------------------------------------------------------
def spec_15_concurrent_appends_no_torn_lines():
    p = _tmp_path()
    writers = 4
    per_writer = 200
    payload = {"data": "x" * 200}  # big-ish to provoke tearing if unsafe

    def work(wid: int):
        s = JsonlStore(p)
        for i in range(per_writer):
            s.append({"w": wid, "i": i, **payload})

    threads = [threading.Thread(target=work, args=(w,)) for w in range(writers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    lines = _nonempty_lines(p)
    assert len(lines) == writers * per_writer, len(lines)
    # every line independently valid JSON object
    import json
    for ln in lines:
        obj = json.loads(ln)
        assert isinstance(obj, dict), ln
    # store agrees
    assert JsonlStore(p).count() == writers * per_writer


# --------------------------------------------------------------------------
# spec 16
# --------------------------------------------------------------------------
def spec_16_extend():
    p = _tmp_path()
    s = JsonlStore(p)
    n = s.extend([{"a": 1}, {"a": 2}, {"a": 3}])
    assert n == 3, n
    assert len(s.query()) == 3, s.query()


# --------------------------------------------------------------------------
# spec 17
# --------------------------------------------------------------------------
def spec_17_non_dict_raises_writes_nothing():
    for bad in ([1, 2, 3], "a string", 42, None):
        p = _tmp_path()
        s = JsonlStore(p)
        raised = False
        try:
            s.append(bad)  # type: ignore[arg-type]
        except TypeError:
            raised = True
        assert raised, f"append({bad!r}) did not raise TypeError"
        # nothing written
        assert s.count() == 0, (bad, s.count())
        assert _nonempty_lines(p) == [], (bad, _nonempty_lines(p))


# --------------------------------------------------------------------------
# spec 18
# --------------------------------------------------------------------------
def spec_18_path_is_resolved_pathlib():
    d = tempfile.mkdtemp(prefix="jsonlstore_test_")
    raw = os.path.join(d, "sub", "..", "events.jsonl")
    s = JsonlStore(raw)
    assert isinstance(s.path, Path), type(s.path)
    assert s.path == Path(raw).resolve(), (s.path, Path(raw).resolve())


# --------------------------------------------------------------------------
# driver
# --------------------------------------------------------------------------
def main() -> int:
    tests = [
        ("01 append returns ts float + one line", spec_01_append_returns_ts_and_creates_one_line),
        ("02 N appends -> N lines / count", spec_02_each_append_one_line),
        ("03 explicit ts preserved", spec_03_explicit_ts_preserved),
        ("04 query() all in order", spec_04_query_all_in_order),
        ("05 query field/value", spec_05_query_field_value),
        ("06 query since", spec_06_query_since),
        ("07 query predicate", spec_07_query_predicate),
        ("08 combined AND", spec_08_combined_and),
        ("09 tail(3)/tail(0)/tail(>count)", spec_09_tail),
        ("10 aggregate + None bucket", spec_10_aggregate),
        ("11 aggregate predicate", spec_11_aggregate_predicate),
        ("12 corrupt raises + skip_corrupt", spec_12_corrupt_raises_and_skip),
        ("13 non-object is corrupt", spec_13_non_object_is_corrupt),
        ("14 missing file = empty store", spec_14_missing_file_is_empty_store),
        ("15 concurrent appends no torn lines", spec_15_concurrent_appends_no_torn_lines),
        ("16 extend returns 3", spec_16_extend),
        ("17 non-dict raises, writes nothing", spec_17_non_dict_raises_writes_nothing),
        ("18 path is resolved pathlib.Path", spec_18_path_is_resolved_pathlib),
    ]
    for name, fn in tests:
        run(name, fn)

    passed = sum(1 for _, ok, _ in _RESULTS if ok)
    failed = len(_RESULTS) - passed
    for name, ok, tb in _RESULTS:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name}")
        if not ok:
            print(tb)
    print(f"\n{passed}/{len(_RESULTS)} specs passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

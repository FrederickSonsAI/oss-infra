"""End-to-end behavioral verification of the promptcache contract.

Stdlib-only harness (no pytest). Every assertion maps to a numbered statement
in the behavioral spec (see CONTRACT.md). Run with:

    env -i PATH=/usr/bin:/bin python3 tests/test_facade.py

Exit code 0 means every spec statement passed end-to-end through the
``promptcache.api.PromptCache`` entrypoint.
"""

import importlib
import os
import subprocess
import sys
import tempfile

# Ensure the package root is importable when run directly.
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PKG_ROOT not in sys.path:
    sys.path.insert(0, _PKG_ROOT)

from promptcache.api import PromptCache  # entrypoint under test
from promptcache import PromptCache as PromptCacheReexport
from promptcache import Record, CacheStats, make_key
from promptcache.keys import make_key as keys_make_key


_RESULTS = []


def check(name, fn):
    try:
        fn()
    except AssertionError as e:
        _RESULTS.append((name, False, str(e)))
    except Exception as e:  # surface the literal error, never swallow
        _RESULTS.append((name, False, "%s: %s" % (type(e).__name__, e)))
    else:
        _RESULTS.append((name, True, ""))


def _tmp_path():
    d = tempfile.mkdtemp(prefix="pcache_")
    return os.path.join(d, "cache.jsonl")


# --- Spec 1: deterministic across calls AND processes ---------------------
def spec_01_deterministic():
    k1 = make_key("m", "sys", "hello", {"t": 0.2, "n": 5})
    k2 = make_key("m", "sys", "hello", {"t": 0.2, "n": 5})
    assert k1 == k2, "same inputs gave different keys"
    assert len(k1) == 64, "key not 64 chars: %d" % len(k1)
    assert k1 == k1.lower(), "key not lowercase"
    assert all(c in "0123456789abcdef" for c in k1), "key not hex"
    # cross-process determinism: compute the same key in a fresh interpreter
    code = (
        "import sys; sys.path.insert(0, %r);"
        "from promptcache import make_key;"
        "print(make_key('m','sys','hello',{'t':0.2,'n':5}))" % _PKG_ROOT
    )
    out = subprocess.check_output(
        [sys.executable, "-c", code],
        env={"PATH": "/usr/bin:/bin"},
    ).decode().strip()
    assert out == k1, "cross-process key mismatch: %r != %r" % (out, k1)


# --- Spec 2: order-independent params -------------------------------------
def spec_02_order_independent():
    a = make_key("m", "s", "p", {"a": 1, "b": 2})
    b = make_key("m", "s", "p", {"b": 2, "a": 1})
    assert a == b, "param order changed the key"


# --- Spec 3: None==='' system and None==={} params ------------------------
def spec_03_none_collisions():
    assert make_key("m", None, "p") == make_key("m", "", "p"), "system None != ''"
    assert make_key("m", "s", "p", None) == make_key("m", "s", "p", {}), "params None != {}"


# --- Spec 4: different inputs -> different keys ----------------------------
def spec_04_distinct():
    base = make_key("m", "s", "p", {"a": 1})
    assert make_key("m2", "s", "p", {"a": 1}) != base, "model collision"
    assert make_key("m", "s2", "p", {"a": 1}) != base, "system collision"
    assert make_key("m", "s", "p2", {"a": 1}) != base, "prompt collision"
    assert make_key("m", "s", "p", {"a": 2}) != base, "params collision"


# --- Spec 5: ttl validation -----------------------------------------------
def spec_05_ttl_validation():
    try:
        PromptCache(_tmp_path(), -1.0)
    except ValueError:
        pass
    else:
        raise AssertionError("negative ttl_s did not raise ValueError")
    # ttl_s=0 constructs fine (infinite)
    PromptCache(_tmp_path(), 0)


# --- Spec 6: fresh cache on nonexistent path ------------------------------
def spec_06_fresh_nonexistent():
    p = _tmp_path()
    os.unlink(os.path.join(os.path.dirname(p), os.path.basename(p))) if os.path.exists(p) else None
    assert not os.path.exists(p), "precondition: file should not exist"
    c = PromptCache(p, 100)
    assert c.get("m", "p") is None, "get on empty returned non-None"
    assert not os.path.exists(p), "get() created the file"
    s = c.stats()
    assert s.live_entries == 0, "live_entries != 0: %r" % s.live_entries
    assert s.corrupt_lines == 0, "corrupt_lines != 0: %r" % s.corrupt_lines
    assert not os.path.exists(p), "stats() created the file"


# --- Spec 7: put then get returns exact response --------------------------
def spec_07_put_get():
    c = PromptCache(_tmp_path(), 100)
    c.put("m", "hi", "world", system="s", params={"x": 1})
    got = c.get("m", "hi", system="s", params={"x": 1})
    assert got == "world", "expected 'world', got %r" % got


# --- Spec 8: differing key dims miss --------------------------------------
def spec_08_miss_on_diff():
    c = PromptCache(_tmp_path(), 100)
    c.put("m", "hi", "world", system="s", params={"x": 1})
    assert c.get("m", "hi", system="s", params={"x": 2}) is None, "params diff hit"
    assert c.get("m", "hi", system="z", params={"x": 1}) is None, "system diff hit"
    assert c.get("z", "hi", system="s", params={"x": 1}) is None, "model diff hit"
    assert c.get("m", "bye", system="s", params={"x": 1}) is None, "prompt diff hit"


# --- Spec 9: TTL expiry ----------------------------------------------------
def spec_09_ttl_expiry():
    c = PromptCache(_tmp_path(), 10)
    c.put("m", "p", "v", now_s=1000)
    assert c.get("m", "p", now_s=1011) is None, "expired record returned"
    assert c.get("m", "p", now_s=1009) == "v", "non-expired record not returned"


# --- Spec 10: infinite ttl -------------------------------------------------
def spec_10_infinite_ttl():
    c = PromptCache(_tmp_path(), 0)
    c.put("m", "p", "v", now_s=0)
    assert c.get("m", "p", now_s=1e18) == "v", "infinite ttl expired"


# --- Spec 11: get_or_set producer-once ------------------------------------
def spec_11_get_or_set():
    c = PromptCache(_tmp_path(), 100)
    calls = {"n": 0}

    def producer():
        calls["n"] += 1
        return "made"

    v1 = c.get_or_set("m", "p", producer)
    assert v1 == "made", "first get_or_set wrong value: %r" % v1
    assert calls["n"] == 1, "producer not called once: %d" % calls["n"]
    v2 = c.get_or_set("m", "p", producer)
    assert v2 == "made", "second get_or_set wrong value: %r" % v2
    assert calls["n"] == 1, "producer called on hit: %d" % calls["n"]
    assert c.get("m", "p") == "made", "subsequent get miss"
    assert calls["n"] == 1, "producer called by get"


# --- Spec 12: re-put last-line-wins + TTL reset ---------------------------
def spec_12_reput():
    c = PromptCache(_tmp_path(), 10)
    c.put("m", "p", "old", now_s=1000)
    c.put("m", "p", "new", now_s=1005)
    assert c.get("m", "p", now_s=1006) == "new", "last line did not win"
    # original would have expired at 1010; new clock resets to 1005, expires 1015
    assert c.get("m", "p", now_s=1014) == "new", "TTL clock not reset"
    assert c.get("m", "p", now_s=1015) is None, "did not expire on new clock"


# --- Spec 13: stats counters ----------------------------------------------
def spec_13_counters():
    c = PromptCache(_tmp_path(), 100)
    c.put("m", "p", "v")          # puts=1
    c.get("m", "p")               # hit=1
    c.get("m", "p")               # hit=2
    c.get("m", "absent")          # miss=1
    c.get("z", "absent")          # miss=2
    c.get("y", "absent")          # miss=3
    s = c.stats()
    assert s.hits == 2, "hits=%d" % s.hits
    assert s.misses == 3, "misses=%d" % s.misses
    assert s.puts == 1, "puts=%d" % s.puts


# --- Spec 14: live/expired entries ----------------------------------------
def spec_14_live_expired():
    c = PromptCache(_tmp_path(), 10)
    c.put("m", "a", "va", now_s=1000)   # expires 1010
    c.put("m", "b", "vb", now_s=1005)   # expires 1015
    c.put("m", "c", "vc", now_s=1008)   # expires 1018
    s = c.stats(now_s=1012)             # a expired; b,c live
    assert s.live_entries == 2, "live_entries=%d" % s.live_entries
    assert s.expired_entries == 1, "expired_entries=%d" % s.expired_entries


# --- Spec 15: persistence across instances --------------------------------
def spec_15_persistence():
    p = _tmp_path()
    c1 = PromptCache(p, 100)
    c1.put("m", "p", "persisted", params={"k": 1})
    c2 = PromptCache(p, 100)
    assert c2.get("m", "p", params={"k": 1}) == "persisted", "data did not survive"


# --- Spec 16: malformed line tolerated ------------------------------------
def spec_16_malformed():
    p = _tmp_path()
    c = PromptCache(p, 100)
    c.put("m", "p", "good")
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("this is not json\n")
        fh.write('{"partial": true}\n')   # valid json, missing record fields
    assert c.get("m", "p") == "good", "valid line not readable after corruption"
    s = c.stats()
    assert s.corrupt_lines == 2, "corrupt_lines=%d (expected 2)" % s.corrupt_lines


# --- Spec 17: purge_expired -----------------------------------------------
def spec_17_purge():
    p = _tmp_path()
    c = PromptCache(p, 10)
    c.put("m", "a", "v1", now_s=1000)   # superseded
    c.put("m", "a", "v2", now_s=1005)   # newest live (at 1012)
    c.put("m", "b", "vb", now_s=1000)   # expired at 1012
    # file has 3 lines now
    with open(p, "r", encoding="utf-8") as fh:
        lines_before = sum(1 for ln in fh if ln.strip())
    assert lines_before == 3, "lines_before=%d" % lines_before
    live_before = c.stats(now_s=1012).live_entries
    dropped = c.purge_expired(now_s=1012)
    # dropped: superseded 'a' v1 + expired 'b' = 2
    assert dropped == 2, "dropped=%d (expected 2)" % dropped
    with open(p, "r", encoding="utf-8") as fh:
        lines_after = sum(1 for ln in fh if ln.strip())
    assert lines_after < lines_before, "line count did not shrink: %d" % lines_after
    live_after = c.stats(now_s=1012).live_entries
    assert live_after == live_before, "live changed: %d -> %d" % (live_before, live_after)
    assert c.get("m", "a", now_s=1012) == "v2", "live value lost after purge"


# --- Spec 18: key_for matches internal key + no I/O -----------------------
def spec_18_key_for():
    p = _tmp_path()
    c = PromptCache(p, 100)
    k = c.key_for("m", "p", system="s", params={"x": 1})
    assert k == make_key("m", "s", "p", {"x": 1}), "key_for != make_key"
    assert not os.path.exists(p), "key_for created the file"
    # And it equals the key put() files under:
    returned = c.put("m", "p", "v", system="s", params={"x": 1})
    assert returned == k, "put key != key_for"


# --- Spec 19: Record round-trip -------------------------------------------
def spec_19_record_roundtrip():
    r = Record(
        key="abc", model="m", system=None, prompt="p",
        params={"a": 1}, response="resp", created_s=12.5,
    )
    assert Record.from_dict(r.to_dict()) == r, "Record round-trip failed"
    r2 = Record(
        key="def", model="m2", system="s", prompt="p2",
        params={}, response="r2", created_s=0.0,
    )
    assert Record.from_dict(r2.to_dict()) == r2, "Record round-trip 2 failed"


# --- Spec 20: import graph acyclic + correct edges ------------------------
def spec_20_import_graph():
    import ast

    def imported_inpkg(modname):
        mod = importlib.import_module("promptcache.%s" % modname)
        src_path = mod.__file__
        with open(src_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        deps = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("promptcache"):
                    parts = node.module.split(".")
                    if len(parts) >= 2:
                        deps.add(parts[1])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("promptcache."):
                        deps.add(alias.name.split(".")[1])
        return deps

    assert imported_inpkg("keys") == set(), "keys imports in-package: %r" % imported_inpkg("keys")
    assert imported_inpkg("models") == set(), "models imports in-package: %r" % imported_inpkg("models")
    assert imported_inpkg("store") == {"models"}, "store deps: %r" % imported_inpkg("store")
    assert imported_inpkg("api") == {"keys", "models", "store"}, "api deps: %r" % imported_inpkg("api")
    # Re-export sanity: facade reachable both ways, same object.
    assert PromptCacheReexport is PromptCache, "re-export is a different class"
    assert keys_make_key is make_key, "make_key re-export mismatch"
    # Acyclicity: a topological order exists for the declared DAG.
    graph = {
        "keys": set(),
        "models": set(),
        "store": {"models"},
        "api": {"keys", "models", "store"},
    }
    visited, stack = set(), set()

    def dfs(n):
        stack.add(n)
        for m in graph[n]:
            assert m not in stack, "cycle through %s" % m
            if m not in visited:
                dfs(m)
        stack.discard(n)
        visited.add(n)

    for n in graph:
        if n not in visited:
            dfs(n)


def main():
    specs = [
        ("spec_01_deterministic", spec_01_deterministic),
        ("spec_02_order_independent", spec_02_order_independent),
        ("spec_03_none_collisions", spec_03_none_collisions),
        ("spec_04_distinct", spec_04_distinct),
        ("spec_05_ttl_validation", spec_05_ttl_validation),
        ("spec_06_fresh_nonexistent", spec_06_fresh_nonexistent),
        ("spec_07_put_get", spec_07_put_get),
        ("spec_08_miss_on_diff", spec_08_miss_on_diff),
        ("spec_09_ttl_expiry", spec_09_ttl_expiry),
        ("spec_10_infinite_ttl", spec_10_infinite_ttl),
        ("spec_11_get_or_set", spec_11_get_or_set),
        ("spec_12_reput", spec_12_reput),
        ("spec_13_counters", spec_13_counters),
        ("spec_14_live_expired", spec_14_live_expired),
        ("spec_15_persistence", spec_15_persistence),
        ("spec_16_malformed", spec_16_malformed),
        ("spec_17_purge", spec_17_purge),
        ("spec_18_key_for", spec_18_key_for),
        ("spec_19_record_roundtrip", spec_19_record_roundtrip),
        ("spec_20_import_graph", spec_20_import_graph),
    ]
    for name, fn in specs:
        check(name, fn)

    passed = sum(1 for _, ok, _ in _RESULTS if ok)
    failed = [(n, msg) for n, ok, msg in _RESULTS if not ok]
    for name, ok, msg in _RESULTS:
        print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("  -- " + msg) if msg else ""))
    print("\n%d/%d passed" % (passed, len(_RESULTS)))
    if failed:
        print("FAILURES:")
        for n, msg in failed:
            print("  %s: %s" % (n, msg))
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()

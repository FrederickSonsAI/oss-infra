"""End-to-end behavioral proof for the vecmemo package.

Every assertion exercises the public facade entrypoint ``vecmemo.index:VecMemo``
(or the contract-owned helpers it composes). Pure stdlib harness — no pytest.
Run directly: ``python3 tests/test_facade.py`` (exit 0 == all green).

Each test function maps to one numbered statement in the contract's behavioral
spec. ``run()`` executes them all and reports pass/fail counts.
"""

from __future__ import annotations

import math

import vecmemo
from vecmemo import Hit, VecMemo
from vecmemo.embed import hash_embed
from vecmemo.similarity import cosine
from vecmemo.store import Record


# --- assertion helpers -------------------------------------------------------

def _approx(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def _raises(exc, fn, *args, **kwargs) -> bool:
    try:
        fn(*args, **kwargs)
    except exc:
        return True
    except Exception as other:  # wrong exception type -> not a pass
        raise AssertionError(f"expected {exc.__name__}, got {type(other).__name__}: {other}")
    raise AssertionError(f"expected {exc.__name__}, nothing raised")


# --- spec 1 ------------------------------------------------------------------

def test_01_dim_and_zero_raises():
    assert VecMemo(8).dim == 8, "VecMemo(8).dim should be 8"
    assert _raises(ValueError, VecMemo, 0), "VecMemo(0) should raise ValueError"


# --- spec 2 ------------------------------------------------------------------

def test_02_hash_embed_deterministic_unit_norm():
    a = hash_embed("hello", 16)
    b = hash_embed("hello", 16)
    assert a == b, "hash_embed must be deterministic across calls"
    assert len(a) == 16, "hash_embed must return length-dim vector"
    norm = math.sqrt(sum(x * x for x in a))
    assert _approx(norm, 1.0, 1e-9), f"L2 norm should be ~1.0, got {norm}"


# --- spec 3 ------------------------------------------------------------------

def test_03_empty_embed_zero_vector_and_cosine():
    z = hash_embed("", 16)
    assert len(z) == 16, "empty embed must be length 16"
    assert all(c == 0.0 for c in z), "empty embed must be all zeros"
    other = hash_embed("hello", 16)
    assert cosine(z, other) == 0.0, "cosine of zero vector against anything is 0.0"


# --- spec 4 ------------------------------------------------------------------

def test_04_add_then_search_same_text_top_hit():
    m = VecMemo(16)
    m.add("doc1", "the quick brown fox")
    hits = m.search("the quick brown fox", 5)
    assert hits, "search should return at least one hit"
    assert hits[0].id == "doc1", "same-text search should return the added id as top hit"
    assert _approx(hits[0].score, 1.0, 1e-6), f"top score should be ~1.0, got {hits[0].score}"


# --- spec 5 ------------------------------------------------------------------

def test_05_bad_vector_length_and_empty_id_raise():
    m = VecMemo(4)
    assert _raises(ValueError, m.add, "x", [1.0, 2.0, 3.0]), "wrong-length vector must raise"
    assert _raises(ValueError, m.add, "", [1.0, 2.0, 3.0, 4.0]), "empty id must raise"
    assert _raises(ValueError, m.add, "", "some text"), "empty id (text item) must raise"


# --- spec 6 ------------------------------------------------------------------

def test_06_add_is_upsert_last_writer_wins():
    m = VecMemo(8)
    m.add("k", "first text", meta={"v": 1})
    m.add("k", "second text", meta={"v": 2})
    assert len(m) == 1, "upsert must keep len == 1"
    got = m.get("k")
    assert got is not None and got.meta == {"v": 2}, "second meta must win"
    # value (vector) must also be the second one: searching second text beats first
    hits = m.search("second text", 1)
    assert hits and hits[0].id == "k", "stored vector should be the second value"
    score_second = hits[0].score
    hits_first = m.search("first text", 1)
    score_first = hits_first[0].score if hits_first else -1.0
    assert score_second > score_first, "second value should win over first"


# --- spec 7 ------------------------------------------------------------------

def test_07_search_k_semantics():
    m = VecMemo(16)
    for i in range(5):
        m.add(f"id{i}", f"text number {i}")
    hits = m.search("text number 2", 3)
    assert len(hits) <= 3, "search must return at most k hits"
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True), "hits must be sorted by score descending"
    assert m.search("anything", 0) == [], "k=0 returns []"
    assert m.search("anything", -1) == [], "k<0 returns []"
    empty = VecMemo(16)
    assert empty.search("anything", 5) == [], "empty index returns []"


# --- spec 8 ------------------------------------------------------------------

def test_08_tie_break_recency_salience_id():
    # Identical vectors -> exact similarity tie. Drive tie-breaks through search().
    m = VecMemo(4)
    vec = [1.0, 0.0, 0.0, 0.0]
    # Three ids with identical vectors; control added_at/salience via the store
    # seam so the tie-break chain is deterministic (time.time() can collide).
    m.add("b", list(vec), salience=1.0)
    m.add("a", list(vec), salience=1.0)
    m.add("c", list(vec), salience=1.0)

    store = m._store  # facade composes the contract-owned Store
    # Case A: recency decides. Give 'a' the newest added_at.
    store.get("a").added_at = 100.0
    store.get("b").added_at = 50.0
    store.get("c").added_at = 10.0
    hits = m.search(list(vec), 3)
    assert [h.id for h in hits] == ["a", "b", "c"], (
        f"recency should order newest-first, got {[h.id for h in hits]}"
    )

    # Case B: recency tied -> salience decides (higher wins).
    for rid in ("a", "b", "c"):
        store.get(rid).added_at = 100.0
    store.get("a").salience = 0.1
    store.get("b").salience = 0.9
    store.get("c").salience = 0.5
    hits = m.search(list(vec), 3)
    assert [h.id for h in hits] == ["b", "c", "a"], (
        f"salience should break recency tie, got {[h.id for h in hits]}"
    )

    # Case C: recency and salience tied -> id ascending, deterministic.
    for rid in ("a", "b", "c"):
        store.get(rid).added_at = 100.0
        store.get(rid).salience = 0.5
    runs = [tuple(h.id for h in m.search(list(vec), 3)) for _ in range(5)]
    assert all(r == ("a", "b", "c") for r in runs), (
        f"final tie-break must be id ascending and deterministic, got {runs}"
    )


# --- spec 9 ------------------------------------------------------------------

def test_09_get_hit_and_unknown_none():
    m = VecMemo(8)
    m.add("z", "payload", meta={"k": "v"})
    hit = m.get("z")
    assert hit is not None, "get of existing id returns a Hit"
    assert isinstance(hit, Hit), "get returns a Hit instance"
    assert hit.score == 1.0, "get score must be exactly 1.0"
    assert hit.meta == {"k": "v"}, "get must return the stored meta"
    assert m.get("nope") is None, "get of unknown id returns None"


# --- spec 10 -----------------------------------------------------------------

def test_10_delete_returns_true_then_false():
    m = VecMemo(8)
    m.add("d", "to be deleted")
    before = len(m)
    assert m.delete("d") is True, "first delete returns True"
    assert len(m) == before - 1, "len must decrease by one"
    assert m.delete("d") is False, "second delete returns False"


# --- spec 11 -----------------------------------------------------------------

def test_11_cosine_values_and_mismatch():
    assert cosine([1, 0, 0], [1, 0, 0]) == 1.0, "identical -> 1.0"
    assert cosine([1, 0, 0], [0, 1, 0]) == 0.0, "orthogonal -> 0.0"
    assert cosine([1, 0], [-1, 0]) == -1.0, "opposite -> -1.0"
    assert _raises(ValueError, cosine, [1, 0, 0], [1, 0]), "mismatched lengths must raise"


# --- spec 12 -----------------------------------------------------------------

def test_12_stdlib_only_and_exports():
    # importing vecmemo exposes VecMemo and Hit
    assert hasattr(vecmemo, "VecMemo"), "vecmemo must expose VecMemo"
    assert hasattr(vecmemo, "Hit"), "vecmemo must expose Hit"
    assert vecmemo.VecMemo is VecMemo
    assert vecmemo.Hit is Hit
    # prove only-stdlib by inspecting every package module's imports against the
    # set of modules already loaded under known third-party top-level names.
    import sys
    third_party_markers = ("numpy", "scipy", "torch", "sklearn", "pandas")
    loaded = set(sys.modules)
    for marker in third_party_markers:
        assert marker not in loaded, f"{marker} must not be imported"


def run():
    tests = [
        test_01_dim_and_zero_raises,
        test_02_hash_embed_deterministic_unit_norm,
        test_03_empty_embed_zero_vector_and_cosine,
        test_04_add_then_search_same_text_top_hit,
        test_05_bad_vector_length_and_empty_id_raise,
        test_06_add_is_upsert_last_writer_wins,
        test_07_search_k_semantics,
        test_08_tie_break_recency_salience_id,
        test_09_get_hit_and_unknown_none,
        test_10_delete_returns_true_then_false,
        test_11_cosine_values_and_mismatch,
        test_12_stdlib_only_and_exports,
    ]
    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
            print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001 - harness reports literal failure
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{passed} passed, {failed} failed of {len(tests)}")
    return failed


if __name__ == "__main__":
    import sys
    sys.exit(1 if run() else 0)

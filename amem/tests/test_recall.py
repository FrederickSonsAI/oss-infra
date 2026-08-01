"""Tests for recall, consolidation, and storage round-trips using HashEmbedder."""

import time
import tempfile
import os
from amem.base import Memory, Recall, cosine, l2_normalize
from amem.embedder import HashEmbedder
from amem.store import MemoryStore
from amem.recall import recall
from amem.consolidate import dedup
from amem.api import AgentMemory


def test_recall_returns_most_relevant_first():
    """Query should rank memories by cosine similarity to the query vector."""
    embedder = HashEmbedder(dim=64)
    store = MemoryStore(":memory:")

    # Add memories with distinct content
    m1 = Memory(
        id="m1",
        kind="fact",
        text="The capital of France is Paris.",
        metadata={},
        ts=time.time(),
        salience=0.5,
        vector=embedder.embed("The capital of France is Paris."),
    )
    m2 = Memory(
        id="m2",
        kind="fact",
        text="The capital of Germany is Berlin.",
        metadata={},
        ts=time.time(),
        salience=0.5,
        vector=embedder.embed("The capital of Germany is Berlin."),
    )
    m3 = Memory(
        id="m3",
        kind="fact",
        text="The capital of Italy is Rome.",
        metadata={},
        ts=time.time(),
        salience=0.5,
        vector=embedder.embed("The capital of Italy is Rome."),
    )
    store.add(m1)
    store.add(m2)
    store.add(m3)

    # Query for France - should match m1 best
    query_vec = embedder.embed("What is the capital of France?")
    results = recall(store.all(), query_vec, k=3)

    assert len(results) == 3
    assert results[0].memory.id == "m1"
    assert results[0].score > results[1].score
    assert results[1].score > results[2].score


def test_recency_boosts_newer_memory():
    """When similarity is equal, newer memory should rank higher due to recency."""
    embedder = HashEmbedder(dim=64)
    store = MemoryStore(":memory:")

    base_time = time.time()

    # Two memories with identical text (same vector), different timestamps
    m_old = Memory(
        id="old",
        kind="note",
        text="Project deadline is Friday.",
        metadata={},
        ts=base_time - 86400,  # 1 day ago
        salience=0.5,
        vector=embedder.embed("Project deadline is Friday."),
    )
    m_new = Memory(
        id="new",
        kind="note",
        text="Project deadline is Friday.",
        metadata={},
        ts=base_time,  # now
        salience=0.5,
        vector=embedder.embed("Project deadline is Friday."),
    )
    store.add(m_old)
    store.add(m_new)

    query_vec = embedder.embed("When is the project deadline?")
    results = recall(store.all(), query_vec, k=2)

    # Both have same cosine similarity, but newer should win on recency
    assert results[0].memory.id == "new"
    assert results[1].memory.id == "old"


def test_consolidate_dedup_merges_near_duplicates():
    """dedup should merge memories with very high cosine similarity."""
    embedder = HashEmbedder(dim=64)
    store = MemoryStore(":memory:")

    # Add near-duplicate memories
    m1 = Memory(
        id="dup1",
        kind="fact",
        text="The sky is blue.",
        metadata={"source": "user"},
        ts=time.time() - 100,
        salience=0.6,
        vector=embedder.embed("The sky is blue."),
    )
    m2 = Memory(
        id="dup2",
        kind="fact",
        text="The sky is blue.",  # identical text = identical vector
        metadata={"source": "assistant"},
        ts=time.time(),
        salience=0.4,
        vector=embedder.embed("The sky is blue."),
    )
    m3 = Memory(
        id="unique",
        kind="fact",
        text="Grass is green.",
        metadata={},
        ts=time.time(),
        salience=0.5,
        vector=embedder.embed("Grass is green."),
    )
    store.add(m1)
    store.add(m2)
    store.add(m3)

    # Run dedup with high threshold (0.99) - should merge dup1 and dup2
    merged_count = dedup(store, embedder, threshold=0.99)

    assert merged_count == 1  # one pair merged
    all_memories = store.all()
    assert len(all_memories) == 2  # dup1+dup2 merged into one, plus unique

    # The merged memory should have combined metadata and higher salience
    merged = [m for m in all_memories if m.text == "The sky is blue."][0]
    assert merged.salience >= 0.6  # max of the two
    assert "source" in merged.metadata
    assert merged.metadata["source"] in ("user", "assistant") or "merged" in str(merged.metadata)


def test_store_roundtrip_memory():
    """Memory should survive sqlite round-trip with all fields intact."""
    embedder = HashEmbedder(dim=32)

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        store = MemoryStore(db_path)

        original = Memory(
            id="roundtrip-1",
            kind="test",
            text="Round-trip test content.",
            metadata={"key": "value", "num": 42, "nested": {"a": 1}},
            ts=1234567890.0,
            salience=0.75,
            vector=embedder.embed("Round-trip test content."),
        )
        store.add(original)

        # Retrieve and verify
        retrieved = store.get("roundtrip-1")
        assert retrieved is not None
        assert retrieved.id == original.id
        assert retrieved.kind == original.kind
        assert retrieved.text == original.text
        assert retrieved.metadata == original.metadata
        assert retrieved.ts == original.ts
        assert retrieved.salience == original.salience
        assert retrieved.vector == original.vector

        # Verify all() works
        all_mems = store.all()
        assert len(all_mems) == 1
        assert all_mems[0].id == "roundtrip-1"

        # Verify by_kind
        by_kind = store.by_kind("test")
        assert len(by_kind) == 1
        assert by_kind[0].id == "roundtrip-1"

        # Verify delete
        store.delete("roundtrip-1")
        assert store.get("roundtrip-1") is None
        assert len(store.all()) == 0

    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)


def test_recall_blends_similarity_recency_salience():
    """Recall score should combine cosine, recency, and salience."""
    embedder = HashEmbedder(dim=64)
    store = MemoryStore(":memory:")

    base_time = time.time()

    # High salience, old, medium similarity
    m1 = Memory(
        id="m1",
        kind="note",
        text="Python is a programming language.",
        metadata={},
        ts=base_time - 86400 * 10,  # 10 days ago
        salience=0.9,
        vector=embedder.embed("Python is a programming language."),
    )
    # Low salience, new, high similarity
    m2 = Memory(
        id="m2",
        kind="note",
        text="Python programming language guide.",
        metadata={},
        ts=base_time,  # now
        salience=0.2,
        vector=embedder.embed("Python programming language guide."),
    )
    # Medium salience, medium age, low similarity
    m3 = Memory(
        id="m3",
        kind="note",
        text="Java is a different language.",
        metadata={},
        ts=base_time - 86400 * 5,  # 5 days ago
        salience=0.5,
        vector=embedder.embed("Java is a different language."),
    )
    store.add(m1)
    store.add(m2)
    store.add(m3)

    query_vec = embedder.embed("Tell me about Python programming.")
    results = recall(store.all(), query_vec, k=3)

    # m2 should rank highest due to high similarity + recency despite low salience
    # m1 second due to high salience + decent similarity
    # m3 last due to low similarity
    assert results[0].memory.id == "m2"
    assert results[1].memory.id == "m1"
    assert results[2].memory.id == "m3"

    # Scores should be in descending order
    assert results[0].score > results[1].score > results[2].score


def test_recall_respects_k_parameter():
    """recall should return at most k results."""
    embedder = HashEmbedder(dim=64)
    store = MemoryStore(":memory:")

    for i in range(10):
        m = Memory(
            id=f"m{i}",
            kind="fact",
            text=f"Fact number {i}.",
            metadata={},
            ts=time.time(),
            salience=0.5,
            vector=embedder.embed(f"Fact number {i}."),
        )
        store.add(m)

    query_vec = embedder.embed("Fact number 5.")
    results = recall(store.all(), query_vec, k=3)

    assert len(results) == 3


def test_cosine_and_l2_normalize():
    """Base math functions work correctly."""
    v1 = [1.0, 0.0, 0.0]
    v2 = [0.0, 1.0, 0.0]
    v3 = [1.0, 0.0, 0.0]

    # Orthogonal vectors have cosine 0
    assert abs(cosine(v1, v2) - 0.0) < 1e-6

    # Identical vectors have cosine 1
    assert abs(cosine(v1, v3) - 1.0) < 1e-6

    # l2_normalize produces unit vectors
    v = [3.0, 4.0]
    normalized = l2_normalize(v)
    norm = sum(x * x for x in normalized) ** 0.5
    assert abs(norm - 1.0) < 1e-6

    # Zero vector stays zero
    zero = l2_normalize([0.0, 0.0])
    assert zero == [0.0, 0.0]


def test_hash_embedder_deterministic():
    """HashEmbedder produces same vector for same input."""
    embedder = HashEmbedder(dim=128)

    v1 = embedder.embed("consistent input")
    v2 = embedder.embed("consistent input")

    assert v1 == v2
    assert len(v1) == 128

    # Different input produces different vector (with very high probability)
    v3 = embedder.embed("different input")
    assert v1 != v3


def test_store_by_kind_filters_correctly():
    """by_kind returns only memories of the specified kind."""
    embedder = HashEmbedder(dim=32)
    store = MemoryStore(":memory:")

    store.add(Memory("1", "fact", "Fact 1", {}, time.time(), 0.5, embedder.embed("Fact 1")))
    store.add(Memory("2", "fact", "Fact 2", {}, time.time(), 0.5, embedder.embed("Fact 2")))
    store.add(Memory("3", "episode", "Episode 1", {}, time.time(), 0.5, embedder.embed("Episode 1")))
    store.add(Memory("4", "skill", "Skill 1", {}, time.time(), 0.5, embedder.embed("Skill 1")))

    facts = store.by_kind("fact")
    episodes = store.by_kind("episode")
    skills = store.by_kind("skill")
    missing = store.by_kind("missing")

    assert len(facts) == 2
    assert all(m.kind == "fact" for m in facts)
    assert len(episodes) == 1
    assert episodes[0].kind == "episode"
    assert len(skills) == 1
    assert skills[0].kind == "skill"
    assert len(missing) == 0


def test_agent_memory_consolidate_facade_does_not_raise():
    """Regression: AgentMemory.consolidate() must not AttributeError.

    Consolidator previously had no consolidate() method, so the facade's
    consolidate() (self._consolidator.consolidate()) crashed on every call —
    caught while auditing before the OSS release, never exercised by a test.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "agent.db")
        mem = AgentMemory(db_path)
        try:
            mem.remember("The sky is blue.", kind="fact")
            mem.remember("The sky is blue.", kind="fact")  # near-duplicate
            mem.remember("Grass is green.", kind="fact")

            removed = mem.consolidate()

            assert removed == 1
            assert len(mem.all()) == 2
        finally:
            mem.close()

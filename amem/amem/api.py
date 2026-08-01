"""AgentMemory facade — simple plug-in API for agents.

Provides a high-level interface that wires together storage, recall,
consolidation, and reflection. Uses stdlib-first defaults (HashEmbedder)
but accepts injected embedder/LLM implementations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Optional, Any

from amem.base import Memory, Recall, cosine, l2_normalize
from amem.store import MemoryStore
from amem.recall import Recaller
from amem.consolidate import Consolidator
from amem.reflect import Reflector
from amem.embed import HashEmbedder, Embedder


class LLM(Protocol):
    """Protocol for LLM completion — injected by the host application."""

    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str: ...


@dataclass
class AgentMemory:
    """Main entry point for agents to persist and retrieve memories.

    Example:
        mem = AgentMemory("agent.db")
        mem.remember("User prefers dark mode", kind="preference")
        results = mem.recall("dark mode")
    """

    db_path: str
    embedder: Embedder
    llm: Optional[LLM]

    _store: MemoryStore
    _recaller: Recaller
    _consolidator: Consolidator
    _reflector: Reflector

    def __init__(
        self,
        db_path: str,
        *,
        embedder: Optional[Embedder] = None,
        llm: Optional[LLM] = None,
    ) -> None:
        self.db_path = db_path
        self.embedder = embedder or HashEmbedder()
        self.llm = llm

        self._store = MemoryStore(db_path)
        self._recaller = Recaller(self._store, self.embedder)
        self._consolidator = Consolidator(self._store, self.embedder, self.llm)
        self._reflector = Reflector(self._store, self.llm)

    def remember(
        self,
        text: str,
        *,
        kind: str = "note",
        metadata: Optional[dict[str, Any]] = None,
        salience: float = 1.0,
    ) -> Memory:
        """Embed `text`, wrap as Memory, and persist. Returns the stored Memory."""
        vector = self.embedder.embed(text)
        memory = Memory(
            id="",  # assigned by store
            kind=kind,
            text=text,
            metadata=metadata or {},
            ts=0.0,  # assigned by store
            salience=salience,
            vector=vector,
        )
        return self._store.add(memory)

    def recall(self, query: str, k: int = 8) -> list[Recall]:
        """Semantic recall blended with recency and salience."""
        return self._recaller.recall(query, k=k)

    def consolidate(self) -> int:
        """Run a consolidation pass: merge near-duplicate memories, decay salience.

        Returns the number of memories removed via deduplication. Does not
        generate LLM summaries — call ``Consolidator.summarize_cluster()``
        directly for that.
        """
        return self._consolidator.consolidate()

    def reflect(self, outcomes: list[dict[str, Any]]) -> list[Memory]:
        """Reflect on recent outcomes, generating insight memories.

        Args:
            outcomes: List of dicts with keys like 'action', 'result', 'context'.

        Returns:
            List of newly created insight Memory objects.
        """
        return self._reflector.reflect(outcomes)

    # Convenience passthroughs
    def get(self, id: str) -> Optional[Memory]:
        return self._store.get(id)

    def all(self) -> list[Memory]:
        return self._store.all()

    def by_kind(self, kind: str) -> list[Memory]:
        return self._store.by_kind(kind)

    def delete(self, id: str) -> bool:
        return self._store.delete(id)

    def close(self) -> None:
        self._store.close()

    def __enter__(self) -> AgentMemory:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

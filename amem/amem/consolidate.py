"""Consolidation operations for agent memory: deduplication, salience decay, and summarization."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Protocol

from amem.base import Memory, cosine, l2_normalize


class Embedder(Protocol):
    """Protocol for text embedding providers."""

    def embed(self, text: str) -> list[float]: ...


class LLM(Protocol):
    """Protocol for language model completion providers."""

    def complete(self, prompt: str, *, system: str | None = None, max_tokens: int = 1000) -> str: ...


class MemoryStore(Protocol):
    """Protocol for memory persistence."""

    def add(self, memory: Memory) -> None: ...
    def get(self, id: str) -> Memory | None: ...
    def all(self) -> list[Memory]: ...
    def by_kind(self, kind: str) -> list[Memory]: ...
    def delete(self, id: str) -> None: ...


@dataclass
class Consolidator:
    """Consolidates memories via deduplication, decay, and summarization."""

    store: MemoryStore
    embedder: Embedder
    llm: LLM | None = None

    def dedup(self, threshold: float = 0.92) -> int:
        """Merge near-duplicate memories, keeping the higher-salience one.

        Args:
            threshold: Cosine similarity threshold for considering memories as duplicates.

        Returns:
            Number of memories removed.
        """
        memories = self.store.all()
        if len(memories) < 2:
            return 0

        # Ensure all memories have vectors
        for mem in memories:
            if mem.vector is None:
                mem.vector = self.embedder.embed(mem.text)
                self.store.add(mem)  # Update with vector

        removed = 0
        kept: list[Memory] = []

        for mem in memories:
            is_dup = False
            for kept_mem in kept:
                sim = cosine(mem.vector, kept_mem.vector)
                if sim >= threshold:
                    # Keep the higher salience memory
                    if mem.salience > kept_mem.salience:
                        self.store.delete(kept_mem.id)
                        kept.remove(kept_mem)
                        kept.append(mem)
                    else:
                        self.store.delete(mem.id)
                    removed += 1
                    is_dup = True
                    break
            if not is_dup:
                kept.append(mem)

        return removed

    def decay(self, half_life_days: float) -> int:
        """Reduce salience of memories based on age using exponential decay.

        Args:
            half_life_days: Time in days for salience to halve.

        Returns:
            Number of memories updated.
        """
        if half_life_days <= 0:
            return 0

        now = time.time()
        half_life_seconds = half_life_days * 86400.0
        decay_rate = math.log(2) / half_life_seconds
        updated = 0

        for mem in self.store.all():
            age = now - mem.ts
            if age <= 0:
                continue
            new_salience = mem.salience * math.exp(-decay_rate * age)
            if new_salience < mem.salience - 1e-6:
                mem.salience = new_salience
                self.store.add(mem)  # Update in store
                updated += 1

        return updated

    def consolidate(
        self,
        *,
        dedup_threshold: float = 0.92,
        decay_half_life_days: float = 30.0,
    ) -> int:
        """Run a full consolidation pass: merge near-duplicates, then decay salience.

        This is what :class:`~amem.api.AgentMemory`'s ``consolidate()`` facade
        method calls. It does not invoke :meth:`summarize_cluster` — LLM-backed
        narrative summarization stays opt-in; call it directly with an explicit
        memory list when you want it.

        Args:
            dedup_threshold: Cosine similarity threshold passed to :meth:`dedup`.
            decay_half_life_days: Half-life in days passed to :meth:`decay`.

        Returns:
            Number of memories removed via deduplication.
        """
        removed = self.dedup(threshold=dedup_threshold)
        self.decay(half_life_days=decay_half_life_days)
        return removed

    def summarize_cluster(self, memories: list[Memory]) -> str:
        """Summarize a cluster of memories into a single narrative.

        Args:
            memories: List of memories to summarize.

        Returns:
            Summary text.
        """
        if not memories:
            return ""

        if self.llm is not None:
            # Build prompt for LLM summarization
            texts = "\n- ".join(m.text for m in memories)
            prompt = f"Summarize the following memories into a concise narrative:\n- {texts}"
            system = "You are a memory consolidation agent. Produce a clear, concise summary."
            return self.llm.complete(prompt, system=system, max_tokens=500)

        # Stdlib fallback: join with semantic separators
        return " | ".join(m.text for m in memories)


def dedup(store, embedder=None, threshold=0.92):
    """Merge near-duplicate memories in *store* (cosine >= threshold): keep the
    first, take max salience + combined metadata, delete the duplicate. Returns
    the number of merges."""
    from amem.base import cosine as _cos
    kept, removed = [], 0
    for m in store.all():
        match = None
        for kp in kept:
            if getattr(m, "vector", None) and getattr(kp, "vector", None) \
                    and _cos(m.vector, kp.vector) >= threshold:
                match = kp
                break
        if match is None:
            kept.append(m)
            continue
        match.salience = max(float(match.salience or 0.0), float(m.salience or 0.0))
        md = {**(match.metadata or {}), **(m.metadata or {})}
        md["merged"] = True
        match.metadata = md
        store.add(match)
        store.delete(m.id)
        removed += 1
    return removed

"""agent-memory-substrate: durable, queryable memory + a self-improvement loop for agents.

Re-exports the public facade so ``from amem import AgentMemory`` works, matching
the README quickstart. Submodule imports (``from amem.api import AgentMemory``,
``from amem.recall import Recaller``, etc.) keep working unchanged.
"""

from amem.api import AgentMemory, LLM
from amem.base import Embedder, HashEmbedder, Memory, Recall, cosine, l2_normalize
from amem.consolidate import Consolidator
from amem.recall import Recaller
from amem.reflect import Reflector
from amem.store import MemoryStore

__all__ = [
    "AgentMemory",
    "LLM",
    "Embedder",
    "HashEmbedder",
    "Memory",
    "Recall",
    "cosine",
    "l2_normalize",
    "Consolidator",
    "Recaller",
    "Reflector",
    "MemoryStore",
]

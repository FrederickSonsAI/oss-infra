"""Re-export the embedder API (canonical home).

HashEmbedder/Embedder are implemented in amem.base; this module gives them a
stable import path (amem.embedder) used by tests and callers.
"""
from amem.base import Embedder, HashEmbedder  # noqa: F401

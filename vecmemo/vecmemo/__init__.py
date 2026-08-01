"""vecmemo — a stdlib-only, deterministic in-memory vector memory store.

Package root: re-exports the public facade so that ``import vecmemo``
exposes the public API directly.

Public API:
    VecMemo  — the facade class composing embedder + store + similarity.
    Hit      — the search/get result dataclass.
"""

from vecmemo.index import Hit, VecMemo

__all__ = ["VecMemo", "Hit"]

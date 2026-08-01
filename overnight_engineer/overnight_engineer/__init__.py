"""overnight-engineer.

Point it at a git repo + a backlog; it builds each item with an injected LLM,
runs your tests, self-reviews the diff, and opens a review-only PR. Never merges.

The README quickstart imports the facade from the package root::

    from overnight_engineer import Orchestrator, RepoAdapter
    from overnight_engineer.contracts import BacklogItem

so the key entrypoints are re-exported here.
"""

from __future__ import annotations

from overnight_engineer.base import (
    LLM,
    BacklogItem,
    BuildResult,
    Diff,
    ReviewVerdict,
    VerifyResult,
    is_sensitive,
)
from overnight_engineer.orchestrator import Orchestrator
from overnight_engineer.repo import RepoAdapter, RepoError

__all__ = [
    "Orchestrator",
    "RepoAdapter",
    "RepoError",
    "LLM",
    "BacklogItem",
    "BuildResult",
    "Diff",
    "ReviewVerdict",
    "VerifyResult",
    "is_sensitive",
]

"""Re-export shim.

The generated tests import ``RepoAdapter`` / ``RepoError`` from
``overnight_engineer.repo_adapter``, but the real implementation lives in
``overnight_engineer.repo``. This module re-exports them so the
documented/test import path works.
"""

from __future__ import annotations

from overnight_engineer.repo import RepoAdapter, RepoError  # noqa: F401

__all__ = ["RepoAdapter", "RepoError"]

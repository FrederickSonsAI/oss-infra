"""Re-export shim.

The README and the generated tests import the shared contracts from
``overnight_engineer.contracts``, but they actually live in
``overnight_engineer.base``. This module re-exports them so the documented
import path works. ``overnight_engineer.base`` remains the single source of
truth.
"""

from __future__ import annotations

from overnight_engineer.base import (  # noqa: F401
    LLM,
    BacklogItem,
    BuildResult,
    Diff,
    ReviewVerdict,
    VerifyResult,
    is_sensitive,
)

__all__ = [
    "LLM",
    "BacklogItem",
    "BuildResult",
    "Diff",
    "ReviewVerdict",
    "VerifyResult",
    "is_sensitive",
]

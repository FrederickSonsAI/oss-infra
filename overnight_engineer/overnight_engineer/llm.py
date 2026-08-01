"""Re-export shim for the LLM Protocol.

The README's quickstart imports ``from overnight_engineer.llm import LLM``.
The Protocol is defined in ``overnight_engineer.base``; this module
re-exports it so the documented path works.
"""

from __future__ import annotations

from overnight_engineer.base import LLM  # noqa: F401

__all__ = ["LLM"]

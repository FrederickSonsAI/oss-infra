"""Quality gate for LLM responses.

Provides a simple heuristic to filter out empty, too-short, or obviously
refusal-like answers before they are returned to the caller.
"""

from __future__ import annotations

import re

from zerocost_gateway.base import ChatResult


_REFUSAL_PATTERNS = [
    r"\bi cannot\b",
    r"\bi'm unable\b",
    r"\bi am unable\b",
    r"\bas an ai\b",
    r"\bas a language model\b",
    r"\bI don't have\b",
    r"\bI do not have\b",
    r"\bnot able to\b",
    r"\bunable to\b",
    r"\bI must decline\b",
    r"\bI cannot comply\b",
    r"\bagainst my programming\b",
    r"\bviolates? (?:policy|guidelines?)\b",
    r"\bI'm not allowed\b",
    r"\bI am not allowed\b",
]

_REFUSAL_RE = re.compile("|".join(_REFUSAL_PATTERNS), re.IGNORECASE)


def acceptable(
    result: ChatResult,
    *,
    min_chars: int = 8,
    forbid_refusals: bool = True,
) -> tuple[bool, str]:
    """Check if a ChatResult passes basic quality thresholds.

    Args:
        result: The ChatResult to evaluate.
        min_chars: Minimum non-whitespace characters required. Defaults to 8 so
            the length gate is a real check rather than a near-noop (the original
            default of 1 let any single non-whitespace character through).
        forbid_refusals: If True, reject responses matching common refusal patterns.

    Returns:
        A tuple of (ok, reason). If ok is False, reason explains why.
    """
    text = (result.text or "").strip()

    if len(text) < min_chars:
        return False, f"response too short ({len(text)} chars < {min_chars})"

    if forbid_refusals and _REFUSAL_RE.search(text):
        return False, "response matches refusal pattern"

    return True, "ok"

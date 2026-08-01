"""Core shared contracts for the overnight-engineer agent.

This module defines the immutable data structures and protocols that all
other modules depend on. Keep changes minimal and backwards-compatible.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class BacklogItem:
    """A single unit of work from the backlog."""
    id: str
    title: str
    detail: str
    files_hint: list[str]


@dataclass(frozen=True, slots=True)
class Diff:
    """A whole-file replacement diff — simplest reliable unit."""
    path: str
    new_content: str


@dataclass(frozen=True, slots=True)
class BuildResult:
    """Result of the build/planning phase for one backlog item."""
    item_id: str
    diffs: list[Diff]
    notes: str


@dataclass(frozen=True, slots=True)
class VerifyResult:
    """Result of running the repo's verification (tests, lints, etc.)."""
    ok: bool
    output: str


@dataclass(frozen=True, slots=True)
class ReviewVerdict:
    """Result of the automated code review."""
    approve: bool
    reasons: list[str]


class LLM(Protocol):
    """Provider-agnostic LLM interface — injected everywhere."""
    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        max_tokens: int = 4000,
    ) -> str:
        """Return the model's completion for the given prompt."""
        ...


# --- Guardrail helpers ------------------------------------------------------


def is_sensitive(path: str) -> bool:
    """Return True if the path looks like a secret/credential file.

    Used by guardrails to refuse diffs that would modify sensitive files.

    NOTE: this is the single, authoritative guardrail definition for the whole
    package. The orchestrator imports this function rather than carrying its own
    copy (the two used to disagree — the original base.is_sensitive flagged any
    path containing the bare substring "key", producing false positives on
    innocent paths like src/monkey.py / app/keyboard.py). The pattern set below
    is the narrower, correct one: it only matches real credential markers.
    """
    name = path.lower()
    sensitive_patterns = (
        ".env",
        ".secret",
        "secrets",
        ".key",
        ".pem",
        ".p12",
        ".pfx",
        ".cer",
        ".crt",
        "id_rsa",
        "id_ed25519",
        "credential",
        "password",
        "passwd",
        "private_key",
        "api_key",
        "apikey",
        "access_key",
        "secret_key",
        "token",
    )
    return any(pat in name for pat in sensitive_patterns)

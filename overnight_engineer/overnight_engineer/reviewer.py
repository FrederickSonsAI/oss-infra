"""Adversarial code review for generated diffs.

This module provides a Reviewer class that uses an injected LLM to perform
security-focused, bug-hunting review of proposed changes. It defaults to
rejection on any uncertainty.
"""

from __future__ import annotations

import json

from overnight_engineer.base import BacklogItem, Diff, LLM, ReviewVerdict


class Reviewer:
    """Adversarial reviewer that defaults to rejection on uncertainty."""

    _SYSTEM_PROMPT = (
        "You are a senior security engineer and code reviewer. "
        "Your job is to find reasons to REJECT the proposed changes. "
        "Look for: secrets/credentials, scope creep beyond the backlog item, "
        "obvious bugs, regressions, missing error handling, performance issues, "
        "and any deviation from the stated task. "
        "If you are uncertain, vote REJECT. "
        "Respond with a JSON object only: "
        '{"approve": boolean, "reasons": ["reason1", "reason2", ...]}'
    )

    _USER_PROMPT_TEMPLATE = """review the proposed diffs.
Backlog Item:
ID: {item_id}
Title: {title}
Detail: {detail}
Files Hint: {files_hint}

Proposed Diffs:
{diffs}

Review these diffs adversarially. Return ONLY the JSON verdict."""

    def __init__(self, llm: LLM) -> None:
        self._llm = llm

    def review(self, item: BacklogItem, diffs: list[Diff]) -> ReviewVerdict:
        """Review diffs for the given backlog item.

        Args:
            item: The backlog item being implemented.
            diffs: List of whole-file diffs to review.

        Returns:
            ReviewVerdict with approve=False on any uncertainty.
        """
        diffs_text = self._format_diffs(diffs)
        prompt = self._USER_PROMPT_TEMPLATE.format(
            item_id=item.id,
            title=item.title,
            detail=item.detail,
            files_hint=", ".join(item.files_hint) if item.files_hint else "(none)",
            diffs=diffs_text,
        )

        response = self._llm.complete(
            prompt,
            system=self._SYSTEM_PROMPT,
            max_tokens=2000,
        )

        return self._parse_verdict(response)

    def _format_diffs(self, diffs: list[Diff]) -> str:
        """Format diffs for the prompt."""
        if not diffs:
            return "(no diffs provided)"

        parts = []
        for diff in diffs:
            parts.append(f"=== FILE: {diff.path} ===")
            parts.append(diff.new_content)
            parts.append("")
        return "\n".join(parts)

    def _parse_verdict(self, response: str) -> ReviewVerdict:
        """Parse the LLM response into a ReviewVerdict.

        Defaults to reject on any parsing failure.
        """
        try:
            data = json.loads(response.strip())
            approve = bool(data.get("approve", False))
            reasons = data.get("reasons", [])
            if not isinstance(reasons, list):
                reasons = [str(reasons)]
            reasons = [str(r) for r in reasons]
            return ReviewVerdict(approve=approve, reasons=reasons)
        except (json.JSONDecodeError, AttributeError, TypeError) as e:
            return ReviewVerdict(
                approve=False,
                reasons=[
                    f"Failed to parse review response: {e}",
                    "Defaulting to reject on uncertainty",
                ],
            )

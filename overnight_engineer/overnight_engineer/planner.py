"""Planner module: selects target files for a backlog item using an LLM."""

from __future__ import annotations

import json
import re
from typing import List

from overnight_engineer.base import BacklogItem, LLM


class Planner:
    """Selects which repository files to modify for a given backlog item."""

    def __init__(self, llm: LLM) -> None:
        self._llm = llm

    def plan(self, item: BacklogItem, repo_files: list[str]) -> list[str]:
        """Return a list of file paths to change for the given backlog item.

        Args:
            item: The backlog item to plan for.
            repo_files: List of all files in the repository (candidate files).

        Returns:
            List of file paths that should be modified. Falls back to the
            item's files_hint when the LLM yields nothing usable.
        """
        prompt = self._build_prompt(item, repo_files)
        response = self._llm.complete(prompt, system=self._system_prompt())
        paths = self._parse_response(response)
        if not paths:
            # Never return an empty plan if the item told us what it touches.
            return list(item.files_hint or [])
        return paths

    def _system_prompt(self) -> str:
        return (
            "You are a senior software engineer. Given a backlog item and a list of "
            "repository files, select which files need to be modified to implement the "
            "item. Return ONLY a JSON array of file paths, a JSON object "
            '{"files": [...]}, or a newline-separated list of file paths. '
            "No explanation, no markdown."
        )

    def _build_prompt(self, item: BacklogItem, repo_files: list[str]) -> str:
        files_list = "\n".join(f"- {f}" for f in repo_files)
        hint = ", ".join(item.files_hint) if item.files_hint else "none"
        return (
            f"plan: select the files to change for backlog item {item.id}\n"
            f"  Title: {item.title}\n"
            f"  Detail: {item.detail}\n"
            f"  Files Hint: {hint}\n\n"
            f"Candidate repository files:\n{files_list}\n\n"
            f"Which files need to be changed? Return as JSON array, "
            f'JSON object {{"files":[..]}}, or newline-separated list.'
        )

    def _parse_response(self, response: str) -> list[str]:
        """Parse LLM response into a list of file paths.

        Tries JSON (array or {"files":[...]}) first, then newline-separated,
        then comma-separated.
        """
        response = response.strip()

        # Try JSON (array or object with a "files" key)
        try:
            parsed = json.loads(response)
            if isinstance(parsed, list):
                return [str(p).strip() for p in parsed if str(p).strip()]
            if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
                return [str(p).strip() for p in parsed["files"] if str(p).strip()]
        except json.JSONDecodeError:
            pass

        # Try newline-separated, stripping bullets / numbering
        lines = [line.strip() for line in response.splitlines() if line.strip()]
        if lines:
            cleaned: List[str] = []
            for line in lines:
                line = re.sub(r"^[-*•\d.\s]+", "", line).strip()
                if line:
                    cleaned.append(line)
            if cleaned:
                return cleaned

        # Fallback: comma-separated
        return [p.strip() for p in response.split(",") if p.strip()]

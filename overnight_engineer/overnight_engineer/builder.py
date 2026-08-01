"""Builder module: generates whole-file diffs for backlog items using an LLM.

The builder asks the LLM for a structured set of whole-file diffs and parses the
response into a :class:`BuildResult`. It honors the documented contract:

    build(item, targets, read_file) -> BuildResult

``targets`` is the list of file paths the planner selected; ``read_file`` is a
callable returning the current content of a path (used to give the model
existing-file context). The LLM is expected to return JSON of the shape
``{"diffs": [{"path": ..., "new_content": ...}], "notes": ...}``; a lenient
regex fallback recovers paths/notes from non-strict JSON.
"""

from __future__ import annotations

import json
import re
from typing import Callable, List

from overnight_engineer.base import BacklogItem, BuildResult, Diff, LLM


class Builder:
    """Produces whole-file diffs for a backlog item by prompting an LLM."""

    def __init__(self, llm: LLM) -> None:
        self._llm = llm

    def build(
        self,
        item: BacklogItem,
        targets: list[str],
        read_file: Callable[[str], str],
    ) -> BuildResult:
        """Generate whole-file diffs for the given backlog item.

        Args:
            item: BacklogItem describing the work.
            targets: List of file paths the planner selected to modify/create.
            read_file: Callable(path) -> str returning existing file content
                (returns "" / raises FileNotFoundError for new files). Used to
                give the model context about the current state of each target.

        Returns:
            BuildResult with one Diff per file the model proposes to change.
        """
        existing_context = self._gather_existing(targets, read_file)
        prompt = self._make_prompt(item, targets, existing_context)
        raw = self._llm.complete(prompt, system=self._system_prompt())
        diffs, notes = self._parse(raw)
        return BuildResult(item_id=item.id, diffs=diffs, notes=notes)

    # -- internals ----------------------------------------------------------

    def _gather_existing(
        self, targets: list[str], read_file: Callable[[str], str]
    ) -> dict[str, str]:
        ctx: dict[str, str] = {}
        for path in targets:
            try:
                ctx[path] = read_file(path)
            except FileNotFoundError:
                ctx[path] = ""
        return ctx

    def _system_prompt(self) -> str:
        return (
            "You are a senior software engineer. Implement the backlog item by "
            "producing whole-file replacements. Respond with ONLY a JSON object: "
            '{"diffs": [{"path": "...", "new_content": "..."}], "notes": "..."}. '
            "No markdown, no code fences, no commentary."
        )

    def _make_prompt(
        self, item: BacklogItem, targets: list[str], existing: dict[str, str]
    ) -> str:
        existing_block = "\n\n".join(
            f"--- existing {p} ---\n{content}" for p, content in existing.items()
        ) or "(no existing files; all targets are new)"
        return (
            f"build: produce whole-file diffs for backlog item {item.id}\n"
            f"  Title: {item.title}\n"
            f"  Detail: {item.detail}\n"
            f"  Files hint: {item.files_hint}\n"
            f"  Targets: {targets}\n\n"
            f"{existing_block}\n\n"
            'Return JSON {"diffs":[{"path","new_content"}],"notes"}.'
        )

    def _parse(self, raw: str) -> tuple[list[Diff], str]:
        diffs: List[Diff] = []
        notes = ""
        try:
            data = json.loads(raw)
            for d in data.get("diffs", []):
                diffs.append(
                    Diff(path=d["path"], new_content=d.get("new_content", ""))
                )
            notes = data.get("notes", "")
            return diffs, notes
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass

        # Lenient fallback: recover path/notes from loosely-formatted output.
        for pm in re.finditer(r'"path"\s*:\s*"([^"]+)"', raw or ""):
            diffs.append(Diff(path=pm.group(1), new_content=""))
        nm = re.search(r'"notes"\s*:\s*"([^"]*)"', raw or "")
        if nm:
            notes = nm.group(1)
        return diffs, notes

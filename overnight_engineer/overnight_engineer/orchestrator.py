"""Orchestrator for the overnight-engineer autonomous agent.

Coordinates planning, building, verification, review, and PR creation for
backlog items. NEVER merges — it only opens review-only PRs.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from overnight_engineer.base import BacklogItem, BuildResult, Diff, ReviewVerdict, VerifyResult, is_sensitive
from overnight_engineer.repo import RepoAdapter

if TYPE_CHECKING:
    from overnight_engineer.base import LLM
    from overnight_engineer.config import Config

logger = logging.getLogger(__name__)


# --- Structural Protocols (for type-checking / pluggability) ----------------


class PlannerProto(Protocol):
    """Selects the files to change for a backlog item."""

    def plan(self, item: BacklogItem, repo_files: list[str]) -> list[str]:
        ...


class BuilderProto(Protocol):
    """Builds whole-file diffs for a backlog item."""

    def build(self, item: BacklogItem, targets: list[str], read_file) -> BuildResult:
        ...


class VerifierProto(Protocol):
    """Runs verification (tests) and returns a VerifyResult."""

    def verify(self) -> VerifyResult:
        ...


class VerifierFactoryProto(Protocol):
    """Creates a Verifier bound to a repo."""

    def create(self, repo: RepoAdapter) -> VerifierProto:
        ...


class ReviewerProto(Protocol):
    """Reviews diffs and returns a ReviewVerdict."""

    def review(self, item: BacklogItem, diffs: list[Diff]) -> ReviewVerdict:
        ...


class PROpenerProto(Protocol):
    """Opens a review-only PR and returns its URL."""

    def open_pr(self, branch: str, title: str, body: str) -> str:
        ...


@dataclass
class _DefaultVerifierFactory:
    """Builds a Verifier that runs the configured test command.

    Honors ``Config.test_command`` rather than hardcoding pytest.
    """

    test_command: list[str] = field(
        default_factory=lambda: [sys.executable, "-m", "pytest", "-q"]
    )
    timeout_seconds: int = 300

    def create(self, repo: RepoAdapter) -> VerifierProto:
        from overnight_engineer.verify import Verifier
        return Verifier(repo, list(self.test_command), self.timeout_seconds)


@dataclass
class Orchestrator:
    """Orchestrates the full build-verify-review-PR loop for backlog items."""

    repo: RepoAdapter
    llm: "LLM"
    config: "Config | None" = None
    gh_token: str | None = None
    verifier_factory: "VerifierFactoryProto | None" = None
    planner: "PlannerProto | None" = None
    builder: "BuilderProto | None" = None
    reviewer: "ReviewerProto | None" = None
    pr_opener: "PROpenerProto | None" = None

    def __post_init__(self) -> None:
        from overnight_engineer.planner import Planner as _P
        from overnight_engineer.builder import Builder as _B
        from overnight_engineer.reviewer import Reviewer as _R
        from overnight_engineer.pr import PROpener as _PR

        base_branch = getattr(self.config, "base_branch", "main") if self.config else "main"
        test_command = (
            list(self.config.test_command)
            if self.config and getattr(self.config, "test_command", None)
            else [sys.executable, "-m", "pytest", "-q"]
        )

        if self.planner is None:
            self.planner = _P(self.llm)
        if self.builder is None:
            self.builder = _B(self.llm)
        if self.reviewer is None:
            self.reviewer = _R(self.llm)
        if self.pr_opener is None:
            self.pr_opener = _PR(self.repo, base=base_branch)
        if self.verifier_factory is None:
            self.verifier_factory = _DefaultVerifierFactory(test_command=test_command)

    def run(self, backlog: list[BacklogItem]) -> list[dict]:
        """Process each backlog item and return per-item results.

        Each item is processed independently — a failure on one does not abort
        the others.
        """
        results = []
        for item in backlog:
            logger.info("Processing backlog item: %s", item.id)
            results.append(self._process_item(item))
        return results

    def _process_item(self, item: BacklogItem) -> dict:
        """Plan -> build -> guardrails -> branch -> verify -> review -> PR.

        NEVER merges. Returns a result dict with the full schema.
        """
        branch_name = f"oe/{item.id}"
        r = {
            "item_id": item.id,
            "branch": branch_name,
            "pr_url": None,
            "merged": False,
            "verified": False,
            "approved": False,
            "build_notes": "",
            "review_reasons": [],
            "status": "",
            "reason": "",
        }
        try:
            plan = self.planner.plan(item, item.files_hint or [])
            build = self.builder.build(item, plan, self._read_file)
            r["build_notes"] = getattr(build, "notes", "")

            refused = [d.path for d in build.diffs if is_sensitive(d.path)]
            if refused:
                r["status"] = "refused"
                r["reason"] = (
                    f"refused: diff touches sensitive path(s): {', '.join(refused)}"
                )
                return r

            safe = [d for d in build.diffs if not is_sensitive(d.path)]
            if not safe:
                r["status"] = "no_changes"
                r["reason"] = "no safe diffs produced"
                return r

            self.repo.branch(branch_name)
            for d in safe:
                self.repo.write_file(d.path, d.new_content)
            self.repo.commit(f"oe: {item.title} ({item.id})")
            self.repo.push(branch_name)

            verifier = self.verifier_factory.create(self.repo)
            vr = verifier.verify()
            r["verified"] = bool(vr.ok)
            if not vr.ok:
                r["status"] = "verification_failed"
                r["reason"] = f"verify failed: {getattr(vr, 'output', '')}"
                return r

            verdict = self.reviewer.review(item, safe)
            r["approved"] = bool(verdict.approve)
            r["review_reasons"] = list(verdict.reasons)
            if not verdict.approve:
                r["status"] = "review_rejected"
                r["reason"] = f"review rejected: {', '.join(verdict.reasons)}"
                return r

            r["pr_url"] = self.pr_opener.open_pr(
                branch_name, item.title, f"{item.detail}\n\n{r['build_notes']}"
            )
            r["status"] = "pr_opened"
            r["reason"] = "PR opened for review (never merged)"
            return r
        except Exception as e:  # noqa: BLE001 — record per-item failure, keep going
            r["status"] = "error"
            r["reason"] = f"error: {e}"
            return r

    def _read_file(self, path: str) -> str:
        """Read existing content of a repo file, for builder context."""
        try:
            return (self.repo._repo_path / path).read_text(encoding="utf-8")
        except (FileNotFoundError, AttributeError, OSError):
            return ""

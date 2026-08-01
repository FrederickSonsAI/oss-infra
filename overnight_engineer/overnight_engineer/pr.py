"""Pull request creation via the GitHub CLI (`gh`).

Opens REVIEW-ONLY pull requests. Never merges.

Production path: the real :class:`overnight_engineer.repo.RepoAdapter` has no
``open_pr`` method, so this opener shells out to ``gh pr create`` through
``RepoAdapter.run`` (the README's documented mechanism) and parses the PR URL
from gh's stdout.

Test path: if the injected repo provides its own ``open_pr(title, body, base)``
(e.g. a fake adapter), it is used directly. This keeps the opener usable with
in-memory fakes without spawning a subprocess.
"""

from __future__ import annotations

import re

from overnight_engineer.repo import RepoAdapter


class PROpenerError(RuntimeError):
    """Raised when opening a PR fails."""
    pass


class PROpener:
    """Opens review-only pull requests."""

    def __init__(self, repo: RepoAdapter, base: str = "main") -> None:
        self._repo = repo
        self._base = base

    def open_pr(self, branch: str, title: str, body: str) -> str:
        """Open a REVIEW-ONLY pull request. Never merges. Returns the PR URL.

        Args:
            branch: The (already pushed) head branch for the PR.
            title: PR title.
            body: PR body.
        """
        # If the adapter exposes a native open_pr (e.g. a fake/in-memory repo or
        # a GitPython-backed adapter), prefer it.
        native = getattr(self._repo, "open_pr", None)
        if callable(native) and not isinstance(self._repo, RepoAdapter):
            return native(title, body, self._base)

        # Production path: gh pr create. Draft + review-only, never merges.
        rc, out = self._repo.run(
            [
                "gh", "pr", "create",
                "--base", self._base,
                "--head", branch,
                "--title", title,
                "--body", body,
                "--draft",
            ]
        )
        if rc != 0:
            raise PROpenerError(f"gh pr create failed (rc={rc}): {out}")

        # gh prints the PR URL on success.
        m = re.search(r"https?://\S+/pull/\d+", out)
        return m.group(0) if m else out.strip()

"""RepoAdapter: thin wrapper around `git` CLI for the overnight-engineer agent.

All operations delegate to the system `git` binary via subprocess. Failures raise
RepoError with context. No third-party dependencies.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple


class RepoError(RuntimeError):
    """Raised when a git operation fails unexpectedly."""
    pass


@dataclass
class RepoAdapter:
    """Adapter for git repository operations.

    Args:
        repo_dir: Absolute or relative path to the git repository root.
    """
    repo_dir: str

    def __post_init__(self) -> None:
        self._repo_path = Path(self.repo_dir).resolve()
        if not (self._repo_path / ".git").exists():
            raise RepoError(f"Not a git repository: {self._repo_path}")

    def _run_git(self, args: List[str], capture: bool = True) -> Tuple[int, str]:
        """Run a git command inside the repo directory.

        Args:
            args: Git subcommand and arguments (e.g., ["status", "--porcelain"]).
            capture: If True, capture stdout/stderr; otherwise stream to parent.

        Returns:
            Tuple of (return_code, stdout_string). stderr is merged into stdout.

        Raises:
            RepoError: If git binary not found or command fails unexpectedly.
        """
        cmd = ["git", "-C", str(self._repo_path), *args]
        try:
            result = subprocess.run(
                cmd,
                capture_output=capture,
                text=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RepoError("git executable not found in PATH") from exc
        except OSError as exc:
            raise RepoError(f"Failed to execute git: {exc}") from exc

        output = result.stdout or ""
        if result.stderr:
            output += ("\n" if output else "") + result.stderr
        return result.returncode, output.strip()

    def branch(self, name: str) -> None:
        """Create and checkout a new branch from the current HEAD.

        Args:
            name: Branch name (e.g., "feature/backlog-123").

        Raises:
            RepoError: If branch creation or checkout fails.
        """
        # Create branch if it doesn't exist, then checkout
        rc, out = self._run_git(["rev-parse", "--verify", name])
        if rc != 0:
            rc, out = self._run_git(["branch", name])
            if rc != 0:
                raise RepoError(f"Failed to create branch '{name}': {out}")

        rc, out = self._run_git(["checkout", name])
        if rc != 0:
            raise RepoError(f"Failed to checkout branch '{name}': {out}")

    def write_file(self, path: str, content: str) -> None:
        """Write a file to the working tree (relative to repo root).

        Args:
            path: Relative path within the repository.
            content: Full file content to write.

        Raises:
            RepoError: If path escapes repo root or write fails.
        """
        target = (self._repo_path / path).resolve()
        # Guard against directory traversal
        try:
            target.relative_to(self._repo_path)
        except ValueError:
            raise RepoError(f"Path escapes repository root: {path}")

        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            raise RepoError(f"Failed to write file '{path}': {exc}") from exc

    def run(self, cmd: List[str]) -> Tuple[int, str]:
        """Run an arbitrary command inside the repo directory.

        Args:
            cmd: Command and arguments as a list (e.g., ["pytest", "-q"]).

        Returns:
            Tuple of (return_code, combined_output).
        """
        try:
            result = subprocess.run(
                cmd,
                cwd=str(self._repo_path),
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RepoError(f"Command not found: {cmd[0]}") from exc
        except OSError as exc:
            raise RepoError(f"Failed to execute command: {exc}") from exc

        output = result.stdout or ""
        if result.stderr:
            output += ("\n" if output else "") + result.stderr
        return result.returncode, output.strip()

    def commit(self, msg: str) -> None:
        """Stage all changes and commit with the given message.

        Args:
            msg: Commit message.

        Raises:
            RepoError: If there are no changes to commit or commit fails.
        """
        rc, out = self._run_git(["add", "-A"])
        if rc != 0:
            raise RepoError(f"git add failed: {out}")

        rc, out = self._run_git(["commit", "-m", msg])
        if rc != 0:
            # Check if it's just "nothing to commit"
            if "nothing to commit" in out.lower():
                raise RepoError("No changes to commit")
            raise RepoError(f"git commit failed: {out}")

    def push(self, branch: str) -> None:
        """Push the given branch to the configured remote (origin).

        Args:
            branch: Local branch name to push.

        Raises:
            RepoError: If push fails (e.g., no remote, auth issues).
        """
        rc, out = self._run_git(["push", "-u", "origin", branch])
        if rc != 0:
            raise RepoError(f"git push failed for branch '{branch}': {out}")

    def current_diff(self) -> str:
        """Return the diff of uncommitted changes in the working tree.

        Returns:
            Unified diff string (may be empty if no changes).
        """
        rc, out = self._run_git(["diff", "HEAD"])
        if rc != 0:
            raise RepoError(f"git diff failed: {out}")
        return out

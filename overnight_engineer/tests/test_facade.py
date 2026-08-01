"""Behavioral facade test — drives the REAL entrypoint end-to-end.

This is the coverage the generated suite lacks: it constructs the documented
entrypoint exactly as the README/diagnosis describe ::

    Orchestrator(repo=RepoAdapter(path), llm=YourLLM()).run(backlog: list[BacklogItem])

against the *real* ``overnight_engineer.repo.RepoAdapter`` (a temp git repo on
disk), exercises the full pipeline (plan -> build -> guardrails -> branch ->
write -> commit -> push -> verify -> review -> PR), and asserts observable
behavior — files written, branches created, the review-only PR opened — not
just "it imports".

The only injected fakes are the two genuine external boundaries: the LLM (a
deterministic scripted model) and the git *remote*/gh CLI (a fake `gh` + a local
bare remote), so no network or real GitHub is touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from overnight_engineer import Orchestrator, RepoAdapter  # README facade import path
from overnight_engineer.contracts import BacklogItem       # README contracts import path
from overnight_engineer.base import is_sensitive
from overnight_engineer.config import Config


def _make_orch(repo_path: str, llm) -> Orchestrator:
    """Construct the entrypoint with a Config whose verify command uses the
    current interpreter (so `python -m pytest` resolves regardless of PATH).
    This also exercises the now-wired Config.test_command -> verifier path."""
    cfg = Config(test_command=[sys.executable, "-m", "pytest", "-q"])
    return Orchestrator(repo=RepoAdapter(repo_path), llm=llm, config=cfg)


# --- a deterministic scripted LLM (matches the LLM Protocol) ----------------

class ScriptedLLM:
    """Returns whole-file/plan/review JSON keyed by the prompt's verb prefix."""

    def __init__(self, build_payload: str, *, approve: bool = True):
        self._build = build_payload
        self._approve = approve

    def complete(self, prompt, *, system=None, max_tokens=4000):
        if prompt.startswith("plan:"):
            return '{"files": ["src/feature.py"]}'
        if prompt.startswith("build:"):
            return self._build
        if prompt.startswith("review the proposed diffs"):
            if self._approve:
                return '{"approve": true, "reasons": ["scope is contained"]}'
            return '{"approve": false, "reasons": ["touches unrelated code"]}'
        return "{}"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def real_repo(tmp_path: Path):
    """A real on-disk git repo with a local bare 'origin' remote, plus a fake
    `gh` on PATH so `gh pr create` succeeds without touching GitHub."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q")
    _git(work, "config", "user.email", "oe@test.local")
    _git(work, "config", "user.name", "oe-test")
    _git(work, "config", "commit.gpgsign", "false")
    # Seed a file + initial commit on main.
    (work / "README.txt").write_text("seed\n", encoding="utf-8")
    (work / "src").mkdir()
    (work / "src" / "feature.py").write_text("# old\n", encoding="utf-8")
    # A passing test so the default verify command (pytest) returns rc==0.
    (work / "test_smoke.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "init")
    _git(work, "branch", "-M", "main")

    # Bare remote so repo.push() works.
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True,
                   capture_output=True, text=True)
    _git(work, "remote", "add", "origin", str(bare))

    # Fake gh CLI on PATH.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'echo "https://github.com/fake/repo/pull/1"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bindir}{os.pathsep}{old_path}"
    try:
        yield work
    finally:
        os.environ["PATH"] = old_path


def test_facade_happy_path_opens_review_only_pr(real_repo: Path):
    """Full pipeline against the real RepoAdapter: writes a file, branches,
    commits, pushes, verifies, reviews, and opens a review-only PR. Never merges."""
    build_payload = (
        '{"diffs": [{"path": "src/feature.py", '
        '"new_content": "def feature():\\n    return 42\\n"}], '
        '"notes": "implemented feature()"}'
    )
    orch = _make_orch(str(real_repo), ScriptedLLM(build_payload))

    item = BacklogItem(
        id="feat-1",
        title="Add feature()",
        detail="Implement src/feature.py returning 42",
        files_hint=["src/feature.py"],
    )
    results = orch.run([item])

    assert len(results) == 1
    r = results[0]
    assert r["status"] == "pr_opened", r
    assert r["merged"] is False
    assert r["verified"] is True
    assert r["approved"] is True
    assert r["pr_url"] == "https://github.com/fake/repo/pull/1"
    assert r["branch"] == "oe/feat-1"
    assert "implemented feature()" in r["build_notes"]

    # The file was actually written to the working tree on the new branch.
    written = (real_repo / "src" / "feature.py").read_text(encoding="utf-8")
    assert "return 42" in written

    # We're on the per-item branch, and it was pushed to origin.
    cur = subprocess.run(
        ["git", "-C", str(real_repo), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert cur == "oe/feat-1"
    remote_branches = subprocess.run(
        ["git", "-C", str(real_repo), "branch", "-r"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "origin/oe/feat-1" in remote_branches


def test_facade_refuses_sensitive_path(real_repo: Path):
    """Guardrail: a diff touching a secret path is refused before any branch
    is created — and base.is_sensitive (now the single authoritative guard) agrees."""
    build_payload = (
        '{"diffs": [{"path": ".env", "new_content": "SECRET=1"}], '
        '"notes": "leak"}'
    )
    orch = _make_orch(str(real_repo), ScriptedLLM(build_payload))
    item = BacklogItem(id="bad-1", title="Leak", detail="adds .env",
                       files_hint=[".env"])
    r = orch.run([item])[0]

    assert r["status"] == "refused"
    assert r["pr_url"] is None
    assert is_sensitive(".env") is True
    # No branch was created for a refused item.
    branches = subprocess.run(
        ["git", "-C", str(real_repo), "branch"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "oe/bad-1" not in branches


def test_facade_no_false_positive_on_innocent_key_path(real_repo: Path):
    """Regression: the old base.is_sensitive flagged 'monkey'/'keyboard' as secret.
    The authoritative guard must let an innocent path through the whole pipeline."""
    assert is_sensitive("src/monkey.py") is False
    assert is_sensitive("app/keyboard.py") is False

    build_payload = (
        '{"diffs": [{"path": "src/monkey.py", '
        '"new_content": "def monkey():\\n    return 1\\n"}], '
        '"notes": "added monkey"}'
    )
    # Plan must point at this file; override the scripted plan via build only —
    # the orchestrator falls back to files_hint when plan parsing is empty, so
    # set the hint accordingly.
    orch = _make_orch(str(real_repo), ScriptedLLM(build_payload))
    item = BacklogItem(id="ok-1", title="Add monkey", detail="innocent",
                       files_hint=["src/monkey.py"])
    r = orch.run([item])[0]

    assert r["status"] == "pr_opened", r
    assert (real_repo / "src" / "monkey.py").read_text(encoding="utf-8").strip().endswith("return 1")


def test_facade_review_rejection_blocks_pr(real_repo: Path):
    """When the reviewer rejects, the branch/commit happen but NO PR opens."""
    build_payload = (
        '{"diffs": [{"path": "src/feature.py", '
        '"new_content": "def feature():\\n    return 0\\n"}], '
        '"notes": "n"}'
    )
    orch = _make_orch(str(real_repo), ScriptedLLM(build_payload, approve=False))
    item = BacklogItem(id="rej-1", title="Risky", detail="x",
                       files_hint=["src/feature.py"])
    r = orch.run([item])[0]

    assert r["status"] == "review_rejected"
    assert r["pr_url"] is None
    assert r["approved"] is False
    assert r["verified"] is True  # it passed verify, only review blocked it


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))

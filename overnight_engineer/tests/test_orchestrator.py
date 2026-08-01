"""
Tests for the Orchestrator using fake LLM and RepoAdapter implementations.

Imports go through the documented shim modules (overnight_engineer.contracts /
overnight_engineer.repo_adapter) to prove those re-export paths resolve.
"""

import pytest
from typing import Optional

from overnight_engineer.orchestrator import Orchestrator
from overnight_engineer.contracts import BacklogItem, Diff, BuildResult, VerifyResult, ReviewVerdict
from overnight_engineer.repo_adapter import RepoAdapter


class FakeLLM:
    """Fake LLM that returns predetermined responses."""

    def __init__(self, responses: dict[str, str]):
        self.responses = responses
        self.calls: list[dict] = []

    def complete(self, prompt: str, *, system: Optional[str] = None, max_tokens: int = 4000) -> str:
        self.calls.append({"prompt": prompt, "system": system, "max_tokens": max_tokens})
        # Match based on prompt content.
        for key, response in self.responses.items():
            if key in prompt:
                # A response may be a callable that derives the reply from the
                # prompt (used by the multi-item test to vary per item).
                return response(prompt) if callable(response) else response
        return "{}"


class FakeRepoAdapter:
    """Fake RepoAdapter that tracks operations without touching real git."""

    def __init__(self):
        self.branches: dict[str, dict[str, str]] = {"main": {}}
        self.current_branch = "main"
        self.commits: list[dict] = []
        self.pushed_branches: list[str] = []
        self.prs_opened: list[dict] = []
        self.run_results: dict[tuple[str, ...], tuple[int, str]] = {}
        self.default_run_result = (0, "tests passed")

    def branch(self, name: str) -> None:
        self.branches[name] = self.branches[self.current_branch].copy()
        self.current_branch = name

    def write_file(self, path: str, content: str) -> None:
        self.branches[self.current_branch][path] = content

    def run(self, cmd: list[str]) -> tuple[int, str]:
        key = tuple(cmd)
        return self.run_results.get(key, self.default_run_result)

    def commit(self, msg: str) -> None:
        self.commits.append({
            "branch": self.current_branch,
            "message": msg,
            "files": dict(self.branches[self.current_branch]),
        })

    def push(self, branch: str) -> None:
        self.pushed_branches.append(branch)

    def current_diff(self) -> str:
        main_files = self.branches.get("main", {})
        current_files = self.branches.get(self.current_branch, {})
        diffs = []
        for path, content in current_files.items():
            if path not in main_files or main_files[path] != content:
                diffs.append(f"--- a/{path}\n+++ b/{path}\n@@ -1,0 +1,1 @@\n+{content[:50]}")
        return "\n".join(diffs) if diffs else ""

    def open_pr(self, title: str, body: str, base: str = "main") -> str:
        pr = {"title": title, "body": body, "base": base, "head": self.current_branch}
        self.prs_opened.append(pr)
        return f"https://github.com/fake/repo/pull/{len(self.prs_opened)}"


@pytest.fixture
def fake_llm():
    return FakeLLM({
        "plan": '{"steps": ["write file"], "files": ["src/hello.py"]}',
        "build": '{"diffs": [{"path": "src/hello.py", "new_content": "print(\\"hello\\")"}], "notes": "added hello"}',
        "review": '{"approve": true, "reasons": ["looks good"]}',
    })


@pytest.fixture
def fake_repo():
    return FakeRepoAdapter()


@pytest.fixture
def orchestrator(fake_llm, fake_repo):
    return Orchestrator(llm=fake_llm, repo=fake_repo)


def test_orchestrator_never_merges(orchestrator, fake_repo, fake_llm):
    """Orchestrator must never merge - only opens PRs."""
    item = BacklogItem(id="1", title="Add hello", detail="Print hello world", files_hint=["src/hello.py"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is not None
    assert results[0]["merged"] is False
    assert "merge" not in str(fake_repo.__dict__).lower()


def test_orchestrator_skips_pr_when_verify_fails(orchestrator, fake_repo, fake_llm):
    """If tests fail, no PR should be opened."""
    fake_repo.default_run_result = (1, "tests failed")
    item = BacklogItem(id="2", title="Add broken code", detail="This will fail tests", files_hint=["src/broken.py"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is None
    assert results[0]["verified"] is False
    assert "verify failed" in results[0]["reason"].lower()
    assert len(fake_repo.prs_opened) == 0


def test_orchestrator_skips_pr_when_reviewer_rejects(orchestrator, fake_repo, fake_llm):
    """If reviewer rejects, no PR should be opened."""
    fake_llm.responses["review"] = '{"approve": false, "reasons": ["security issue"]}'
    item = BacklogItem(id="3", title="Add risky code", detail="Reviewer should reject", files_hint=["src/risky.py"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is None
    assert results[0]["approved"] is False
    assert "review rejected" in results[0]["reason"].lower()
    assert len(fake_repo.prs_opened) == 0


def test_orchestrator_refuses_diff_touching_env_file(orchestrator, fake_repo, fake_llm):
    """Diffs touching .env or secrets must be refused."""
    fake_llm.responses["build"] = '{"diffs": [{"path": ".env", "new_content": "SECRET=123"}], "notes": "added secret"}'
    item = BacklogItem(id="4", title="Add secret", detail="Should be blocked", files_hint=[".env"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is None
    assert "refused" in results[0]["reason"].lower()
    assert "secret" in results[0]["reason"].lower() or ".env" in results[0]["reason"].lower()
    assert len(fake_repo.prs_opened) == 0


def test_orchestrator_refuses_diff_touching_secrets_dir(orchestrator, fake_repo, fake_llm):
    """Diffs touching secrets/ directory must be refused."""
    fake_llm.responses["build"] = '{"diffs": [{"path": "secrets/api_key.txt", "new_content": "key123"}], "notes": "added key"}'
    item = BacklogItem(id="5", title="Add API key", detail="Should be blocked", files_hint=["secrets/api_key.txt"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is None
    assert "refused" in results[0]["reason"].lower()


def test_orchestrator_opens_pr_when_all_passes(orchestrator, fake_repo, fake_llm):
    """Happy path: verify passes, review approves, PR opened."""
    item = BacklogItem(id="6", title="Add feature", detail="Normal feature", files_hint=["src/feature.py"])
    results = orchestrator.run([item])
    assert len(results) == 1
    assert results[0]["pr_url"] is not None
    assert results[0]["verified"] is True
    assert results[0]["approved"] is True
    assert results[0]["merged"] is False
    assert len(fake_repo.prs_opened) == 1
    assert fake_repo.prs_opened[0]["title"] == "Add feature"


def test_orchestrator_creates_branch_per_item(orchestrator, fake_repo, fake_llm):
    """Each item gets its own branch."""
    items = [
        BacklogItem(id="7a", title="Item A", detail="A", files_hint=["a.py"]),
        BacklogItem(id="7b", title="Item B", detail="B", files_hint=["b.py"]),
    ]
    orchestrator.run(items)
    branch_names = [b for b in fake_repo.branches.keys() if b != "main"]
    assert len(branch_names) == 2
    assert all("7a" in b or "7b" in b for b in branch_names)


def test_orchestrator_records_notes_in_result(orchestrator, fake_repo, fake_llm):
    """Build notes and review reasons should appear in result."""
    item = BacklogItem(id="8", title="Noted item", detail="Has notes", files_hint=["notes.py"])
    results = orchestrator.run([item])
    assert "added hello" in results[0]["build_notes"]
    assert "looks good" in results[0]["review_reasons"]


def test_orchestrator_handles_multiple_items_independently(orchestrator, fake_repo, fake_llm):
    """Failure of one item shouldn't affect others."""
    fake_repo.run_results = {
        ("python", "-m", "pytest", "-q"): (0, "passed"),
    }

    items = [
        BacklogItem(id="9a", title="Fails", detail="Will fail", files_hint=["fail.py"]),
        BacklogItem(id="9b", title="Passes", detail="Will pass", files_hint=["pass.py"]),
    ]

    def build_response(prompt: str) -> str:
        if "fail.py" in prompt:
            return '{"diffs": [{"path": "fail.py", "new_content": "bad"}], "notes": "fail"}'
        return '{"diffs": [{"path": "pass.py", "new_content": "good"}], "notes": "pass"}'

    fake_llm.responses["build"] = build_response

    # First item's verify fails, second passes. The default verify command is the
    # same for both, so distinguish via review verdict instead.
    def review_response(prompt: str) -> str:
        if "fail.py" in prompt:
            return '{"approve": false, "reasons": ["bad code"]}'
        return '{"approve": true, "reasons": ["looks good"]}'

    fake_llm.responses["review"] = review_response

    results = orchestrator.run(items)

    assert len(results) == 2
    # First rejected at review -> no PR.
    assert results[0]["approved"] is False
    assert results[0]["pr_url"] is None
    # Second passes all.
    assert results[1]["verified"] is True
    assert results[1]["approved"] is True
    assert results[1]["pr_url"] is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

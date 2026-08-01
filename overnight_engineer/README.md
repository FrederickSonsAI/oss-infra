# overnight-engineer

Point it at a git repo and a backlog. It plans which files to touch, builds
whole-file diffs with an LLM you inject, runs your tests, adversarially
self-reviews the diff, and opens a **review-only, draft pull request**.
It never merges — a human always approves.

Published on PyPI as `fs-overnight-engineer`; the import name is
`overnight_engineer`.

## Install

```bash
pip install fs-overnight-engineer
```

Requires the `git` CLI on `PATH` (all repo operations shell out to it), and
the `gh` CLI (authenticated) if you want PRs to actually open — see
[Pull requests](#pull-requests) below.

## Pipeline

```
backlog item -> Planner (LLM) -> Builder (LLM) -> secrets guardrail
                                                          |
                        branch, write, commit, push       |
                                                          v
                        Verifier (runs your tests) -> Reviewer (LLM)
                                                          |
                                                          v
                                    PROpener: gh pr create --draft
```

Each backlog item gets its own branch (`oe/<item_id>`) and is processed
independently — one item failing does not stop the others. If any gate
fails, the reason is recorded in that item's result and the run continues.

## What it does

- `Orchestrator(repo, llm, config=None, gh_token=None, ...).run(backlog)`
  processes a `list[BacklogItem]` and returns a `list[dict]`, one result per
  item (schema below). `repo` is a `RepoAdapter` pointed at an existing git
  working tree; `llm` is any object implementing the `LLM` Protocol
  (`complete(prompt, *, system=None, max_tokens=4000) -> str`).
- **Planner** asks the LLM which files to change, parsing a JSON array, a
  `{"files": [...]}` object, or a newline/comma-separated list from the
  response. If the LLM's answer yields nothing usable, it falls back to the
  item's `files_hint`.
- **Builder** asks the LLM for whole-file replacements — `{"diffs":
  [{"path", "new_content"}], "notes": "..."}` — giving it the current
  content of each target file (or empty string for a new file) as context.
  A lenient regex fallback recovers `path`/`notes` if the model's JSON isn't
  strictly valid.
- **Secrets guardrail**: if *any* proposed diff touches a path that looks
  like a secret or credential (see [Guardrail patterns](#guardrail-patterns)
  below), the **entire item** is refused before any branch is created — no
  partial write.
- On a clean plan, the adapter creates branch `oe/<item_id>`, writes every
  diff, commits (`oe: <title> (<item_id>)`), and pushes to `origin`.
- **Verifier** runs the configured test command (default: `sys.executable -m
  pytest -q`, i.e. whatever Python interpreter is running the agent) inside
  the repo and records pass/fail plus the captured output.
- **Reviewer** sends the diffs back to the LLM with an adversarial system
  prompt ("find reasons to REJECT") and parses `{"approve": bool, "reasons":
  [...]}`. Any JSON-parse failure defaults to **reject**, never approve.
- **PROpener** opens the PR: `gh pr create --base <base_branch> --head
  <branch> --title <title> --body <body> --draft`, run through the repo
  adapter, and the PR URL is scraped from `gh`'s stdout. It only ever
  creates a draft PR — there is no merge call anywhere in this package.

### Result dict (one per backlog item)

```python
{
    "item_id": "feat-123",
    "branch": "oe/feat-123",
    "pr_url": "https://github.com/owner/repo/pull/42" | None,
    "merged": False,               # always False — this package never merges
    "verified": True | False,
    "approved": True | False,
    "build_notes": "...",
    "review_reasons": ["...", ...],
    "status": "pr_opened" | "verification_failed" | "review_rejected"
             | "refused" | "no_changes" | "error",
    "reason": "...",
}
```

Zero dependencies. Everything is Python standard library (`subprocess`,
`pathlib`, `dataclasses`, `json`, `re`, `logging`, `typing`) — the LLM is
injected by the caller, never imported directly, and the only external
processes invoked are the `git` and `gh` binaries.

## Usage

```python
from overnight_engineer import Orchestrator, RepoAdapter
from overnight_engineer.contracts import BacklogItem

class MyLLM:
    """Implements the LLM Protocol: complete(prompt, *, system=None, max_tokens=4000) -> str."""
    def complete(self, prompt, *, system=None, max_tokens=4000):
        ...  # call whatever model you like and return its text response

backlog = [
    BacklogItem(
        id="feat-123",
        title="Add /healthz endpoint",
        detail="Return 200 + JSON {status: ok}. No auth.",
        files_hint=["app/routes/health.py"],
    ),
]

orch = Orchestrator(repo=RepoAdapter("/path/to/your/repo"), llm=MyLLM())
for result in orch.run(backlog):
    print(result["item_id"], result["status"], result["pr_url"])
```

### Guardrail patterns

`overnight_engineer.base.is_sensitive(path)` lowercases the path and checks
it for any of these substrings: `.env`, `.secret`, `secrets`, `.key`,
`.pem`, `.p12`, `.pfx`, `.cer`, `.crt`, `id_rsa`, `id_ed25519`,
`credential`, `password`, `passwd`, `private_key`, `api_key`, `apikey`,
`access_key`, `secret_key`, `token`. This is a substring match, not a
path-segment match — see [Known limitations](#known-limitations).

### Configuration

`overnight_engineer.config.load()` builds a `Config` from an optional
`oe.yaml` (stdlib-only YAML-subset parser: `key: value`, block lists,
one level of nested mappings) merged with `OE_*` environment variables
(env wins). Pass a `Config` explicitly to `Orchestrator(..., config=...)`
instead if you'd rather not use files/env at all.

| `Config` field | Env var | Default | Actually used by the pipeline? |
|---|---|---|---|
| `base_branch` | `OE_BASE_BRANCH` | `"main"` | Yes — PR base and diff target |
| `test_command` | `OE_TEST_CMD` / `OE_TEST_COMMAND` | `[sys.executable, "-m", "pytest", "-q"]` | Yes — the verify step |
| `repo_dir` | `OE_REPO_DIR` | cwd | No — `Orchestrator` takes an already-constructed `RepoAdapter` instead |
| `gh_enabled` | `OE_GH_ENABLED` | `True` | No |
| `max_tokens` | `OE_MAX_TOKENS` | `4000` | No — the LLM Protocol's own default applies |
| `llm_timeout_seconds` | `OE_LLM_TIMEOUT` | `120` | No |
| `verify_timeout_seconds` | `OE_VERIFY_TIMEOUT` | `300` | No — the verifier's own 300s default applies regardless |
| `branch_prefix` | `OE_BRANCH_PREFIX` | `"oe/"` | No — the orchestrator always branches as `oe/<item_id>` |
| `pr_labels` | `OE_PR_LABELS` | `["overnight-engineer", "review-only"]` | No — no labels are passed to `gh pr create` |
| `pr_title_template` / `pr_body_template` | `OE_PR_TITLE_TEMPLATE` / `OE_PR_BODY_TEMPLATE` | see source | No — the PR title/body are built directly from the backlog item |

See [Known limitations](#known-limitations) — the "No" rows are read from
config but not yet wired into the orchestrator's behavior.

## Known limitations

- **Several `Config` fields are parsed but not wired up** (table above).
  Setting `OE_MAX_TOKENS`, `OE_PR_LABELS`, `OE_BRANCH_PREFIX`,
  `OE_VERIFY_TIMEOUT`, `OE_GH_ENABLED`, or the PR title/body templates
  currently has no effect on what the orchestrator does — only
  `OE_BASE_BRANCH` and `OE_TEST_CMD`/`OE_TEST_COMMAND` are load-bearing.
- **`Orchestrator(gh_token=...)` is accepted but not currently used.**
  The `gh pr create` subprocess relies on the `gh` CLI's own ambient
  authentication (e.g. `gh auth login`, or `GH_TOKEN` in the environment)
  — passing `gh_token` to the constructor does not configure `gh` for you.
- **`is_sensitive()` does substring matching, not path-segment matching.**
  Most patterns are narrow enough to be safe (`.env`, `.pem`, `secrets`,
  `credential`), but the bare `"token"` pattern will also flag an innocent
  path like `src/tokenizer.py` or `app/token_bucket.py` as sensitive and
  refuse the whole item.
- **Branch names are always `oe/<item_id>`** regardless of
  `Config.branch_prefix`, and the git identity/committer is whatever your
  local `git` is configured with — this package does not set `user.name`/
  `user.email` itself.
- **No merge, ever, by design** — but also no auto-close/cleanup of
  branches; a `verification_failed` or `review_rejected` item's branch
  **is already pushed to `origin`** by the time that status is recorded
  (branch → write → commit → push happens before verify/review run). Only
  a `refused` item (secrets guardrail) or a `no_changes` item (the LLM
  proposed no diffs) creates no branch at all.
- Whole-file diffs only — no line-level patching, so large files are
  fully rewritten by the LLM on every change.
- The YAML config parser is a minimal stdlib-only subset (`key: value`,
  block lists, one level of nested mappings) — not a general YAML parser.

## Pull requests

Opening a real PR requires the `gh` CLI installed and authenticated in the
environment the orchestrator runs in; `overnight_engineer` shells out to
`gh pr create --draft` and does nothing else on the GitHub API surface. For
tests, or if you don't want a real `gh` process, pass a `repo` object that
is **not** an instance of `RepoAdapter` and that implements its own
`open_pr(title, body, base) -> str` method — `PROpener` detects and uses it
directly (see `tests/test_orchestrator.py`'s `FakeRepoAdapter` for a
worked example).

## Tests

`tests/test_orchestrator.py` (9 tests) exercises the `Orchestrator` against
fake in-memory `LLM`/`RepoAdapter` implementations — never-merges, verify
failure blocks the PR, review rejection blocks the PR, secrets refusal
(`.env` and a `secrets/` path), the happy path, one branch per item, notes
propagate into the result, and independent per-item failure handling.
`tests/test_facade.py` (4 tests) drives the real, documented entrypoint
end-to-end against an actual on-disk git repository (with a local bare
`origin` remote and a fake `gh` script on `PATH`, so nothing touches a real
network or GitHub): the full happy path through a real pushed branch and PR
URL, the secrets guardrail blocking before any branch exists, a regression
check that innocent `monkey`/`keyboard`-style paths are *not* false-positive
refused, and a reviewer rejection blocking the PR while still leaving
`verified: True`. A prior internal verification run against this same
source is documented as 13 passed / 0 failed. While preparing this release
the shipped test suite was also run locally (Python 3.12 + pytest, `git`
CLI available) against the exact files in this package, independently
confirming 13 passed / 0 failed.

```bash
pip install -e .
pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

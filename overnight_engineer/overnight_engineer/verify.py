"""Verification module for running tests in the repository."""

from __future__ import annotations

import subprocess
import time

from overnight_engineer.base import VerifyResult
from overnight_engineer.repo import RepoAdapter


class Verifier:
    """Runs the configured test command in the repository and returns the result."""

    def __init__(
        self,
        repo: RepoAdapter,
        test_cmd: list[str],
        timeout_seconds: int = 300,
    ) -> None:
        """Initialize the verifier.

        Args:
            repo: Repository adapter for running commands.
            test_cmd: Command to run tests (e.g., ["pytest", "-x"]).
            timeout_seconds: Maximum time to allow for test execution.
        """
        self._repo = repo
        self._test_cmd = test_cmd
        self._timeout_seconds = timeout_seconds

    def verify(self) -> VerifyResult:
        """Run the test command and return the verification result.

        Returns:
            VerifyResult with ok=True if tests pass (rc==0), False otherwise.
        """
        start_time = time.time()
        try:
            rc, output = self._repo.run(self._test_cmd)
            elapsed = time.time() - start_time
            return VerifyResult(
                ok=(rc == 0),
                output=f"[exit code: {rc}, duration: {elapsed:.1f}s]\n{output}",
            )
        except subprocess.TimeoutExpired:
            elapsed = time.time() - start_time
            return VerifyResult(
                ok=False,
                output=(
                    f"[TIMEOUT after {elapsed:.1f}s] Test command exceeded "
                    f"{self._timeout_seconds}s limit"
                ),
            )
        except Exception as e:
            elapsed = time.time() - start_time
            return VerifyResult(
                ok=False,
                output=f"[ERROR after {elapsed:.1f}s] {type(e).__name__}: {e}",
            )

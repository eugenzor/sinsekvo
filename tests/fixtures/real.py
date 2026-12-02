"""The real OpenSpec executable for contract tests.

Contract tests are skipped when ``openspec`` is not on the search path, unless
``SINSEKVO_REQUIRE_OPENSPEC=1`` is set, in which case its absence is a failure.
CI sets that variable so the contract can never be skipped there.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REQUIRE_VARIABLE = "SINSEKVO_REQUIRE_OPENSPEC"


def run_real(executable: Path, repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the real executable in ``repo`` and fail the test if it fails."""
    completed = subprocess.run(
        [str(executable), *args],
        cwd=repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, (
        f"openspec {' '.join(args)} failed:\n{completed.stdout}\n{completed.stderr}"
    )
    return completed


@pytest.fixture(scope="session")
def real_openspec() -> Path:
    """The path of the real ``openspec`` executable."""
    found = shutil.which("openspec")
    if found is None:
        message = "the real `openspec` executable is not on the search path"
        if os.environ.get(REQUIRE_VARIABLE) == "1":
            pytest.fail(f"{message}, and {REQUIRE_VARIABLE}=1 requires it")
        pytest.skip(message)
    return Path(found)


@pytest.fixture
def real_repo(tmp_path: Path, real_openspec: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Git repository initialized by the real ``openspec init``."""
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    repo = tmp_path / "real-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    run_real(real_openspec, repo, "init", "--tools", "none", "--no-animation", ".")
    return repo

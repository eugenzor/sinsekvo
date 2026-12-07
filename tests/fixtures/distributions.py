"""The built distributions and the wheel installed into a clean environment.

Both fixtures need ``uv``. Without it they skip, unless
``SINSEKVO_REQUIRE_UV=1`` is set, in which case its absence is a failure;
CI sets that variable so the packaging tests can never be skipped there.
"""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

REPOSITORY: Final = Path(__file__).parents[2]
REQUIRE_VARIABLE: Final = "SINSEKVO_REQUIRE_UV"
# Variables that would let the installed program see the source tree, an
# enclosing environment or an enclosing agent session.
_REMOVED_VARIABLES: Final = ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "CLAUDECODE")
_REMOVED_PREFIXES: Final = ("CLAUDE_CODE_", "UV_PROJECT", "CODEX_")


def find_uv() -> Path:
    """The ``uv`` executable, or a skip (a failure when it is required)."""
    found = shutil.which("uv")
    if found is None:
        message = "uv is not on the search path"
        if os.environ.get(REQUIRE_VARIABLE) == "1":
            pytest.fail(f"{message}, and {REQUIRE_VARIABLE}=1 requires it")
        pytest.skip(message)
    return Path(found)


def _run(command: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=600,
        check=False,
    )
    assert completed.returncode == 0, (
        f"{' '.join(command)} failed:\n{completed.stdout}\n{completed.stderr}"
    )
    return completed


@pytest.fixture(scope="session")
def distributions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The sdist and, built from it, the wheel, in a temporary directory."""
    uv = find_uv()
    output = tmp_path_factory.mktemp("dist")
    _run([str(uv), "build", "--out-dir", str(output), str(REPOSITORY)])
    return output


def wheel_path(distributions: Path) -> Path:
    (wheel,) = distributions.glob("sinsekvo-*.whl")
    return wheel


def sdist_path(distributions: Path) -> Path:
    (sdist,) = distributions.glob("sinsekvo-*.tar.gz")
    return sdist


@dataclass(frozen=True)
class CleanInstall:
    """An isolated environment with only the built wheel and its locked dependencies."""

    environment: Path
    home: Path

    @property
    def bin(self) -> Path:
        return self.environment / "bin"

    @property
    def python(self) -> Path:
        return self.bin / "python"

    def env(self) -> dict[str, str]:
        """The process environment of a user who installed the wheel and nothing else."""
        inherited = {
            name: value
            for name, value in os.environ.items()
            if name not in _REMOVED_VARIABLES and not name.startswith(_REMOVED_PREFIXES)
        }
        path = os.pathsep.join([str(self.bin), inherited.get("PATH", "")])
        return {**inherited, "PATH": path, "HOME": str(self.home), "DO_NOT_TRACK": "1"}

    def run(self, program: str, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        """Start ``program`` from the search path the environment leads, in ``cwd``."""
        executable = shutil.which(program, path=self.env()["PATH"])
        assert executable is not None, f"{program} is not on the search path"
        return subprocess.run(
            [executable, *args],
            cwd=cwd,
            env=self.env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=300,
            check=False,
        )


@pytest.fixture(scope="session")
def clean_install(distributions: Path, tmp_path_factory: pytest.TempPathFactory) -> CleanInstall:
    """The wheel installed with uv into a new environment outside the source tree.

    The dependencies are constrained to the locked versions, so the test does
    not depend on what was published that day.
    """
    uv = find_uv()
    root = tmp_path_factory.mktemp("clean-install")
    assert not root.is_relative_to(REPOSITORY)
    environment = root / "env"
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    _run([str(uv), "venv", "--quiet", "--python", version, str(environment)], cwd=root)
    exported = _run(
        [
            str(uv),
            "export",
            "--frozen",
            "--no-dev",
            "--no-emit-project",
            "--no-hashes",
            "--project",
            str(REPOSITORY),
        ],
        cwd=root,
    )
    constraints = root / "constraints.txt"
    constraints.write_text(exported.stdout, encoding="utf-8")
    _run(
        [
            str(uv),
            "pip",
            "install",
            "--quiet",
            "--python",
            str(environment / "bin" / "python"),
            "--constraint",
            str(constraints),
            str(wheel_path(distributions)),
        ],
        cwd=root,
    )
    home = root / "home"
    home.mkdir()
    return CleanInstall(environment, home)

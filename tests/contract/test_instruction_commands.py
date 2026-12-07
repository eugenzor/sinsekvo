"""The OpenSpec commands the bundled instructions name exist in the real OpenSpec."""

import subprocess
from pathlib import Path

import pytest

from tests.fixtures.bundle_rules import OPENSPEC_FLAGS
from tests.fixtures.instructions import bundled_instructions, check_file

pytestmark = pytest.mark.contract


def _named_paths() -> list[tuple[str, ...]]:
    paths: set[tuple[str, ...]] = set()
    for file in bundled_instructions():
        paths |= check_file(file, foreign_options=OPENSPEC_FLAGS).openspec_paths
    return sorted(paths)


def test_instructions_name_openspec_commands() -> None:
    assert _named_paths() == [("instructions", "apply"), ("list",), ("status",), ("validate",)]


@pytest.mark.parametrize("path", _named_paths(), ids=" ".join)
def test_named_openspec_command_answers_help(
    path: tuple[str, ...], real_repo: Path, real_openspec: Path
) -> None:
    completed = subprocess.run(
        [str(real_openspec), *path, "--help"],
        cwd=real_repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert f"openspec {path[0]}" in completed.stdout


@pytest.mark.parametrize("flag", sorted(OPENSPEC_FLAGS))
def test_forbidden_flags_are_real_options_of_openspec_archive(
    flag: str, real_repo: Path, real_openspec: Path
) -> None:
    completed = subprocess.run(
        [str(real_openspec), "archive", "--help"],
        cwd=real_repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert flag in completed.stdout

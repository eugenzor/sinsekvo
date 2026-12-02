"""The command-line entry points."""

from pathlib import Path

import sinsekvo
from tests.fixtures.cli import run_cli


def test_console_script_reports_version(tmp_path: Path) -> None:
    result = run_cli("--version", cwd=tmp_path, use_console_script=True)

    assert result.returncode == 0
    assert result.stdout.strip() == sinsekvo.__version__ == "0.1.0"


def test_module_invocation_reports_version(tmp_path: Path) -> None:
    result = run_cli("--version", cwd=tmp_path)

    assert result.returncode == 0
    assert result.stdout.strip() == "0.1.0"


def test_help_exits_successfully(tmp_path: Path) -> None:
    result = run_cli("--help", cwd=tmp_path)

    assert result.returncode == 0
    assert "Usage" in result.stdout

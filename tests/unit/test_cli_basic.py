"""The command-line entry points."""

from pathlib import Path

import typer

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


def test_only_implemented_commands_are_registered() -> None:
    from sinsekvo.cli import app, plan_app

    def names(application: typer.Typer) -> list[str]:
        return [
            str(command.name or getattr(command.callback, "__name__", ""))
            for command in application.registered_commands
        ]

    assert names(app) == ["init", "doctor"]
    assert [group.typer_instance is plan_app for group in app.registered_groups] == [True]
    assert plan_app.info.name == "plan"
    assert names(plan_app) == ["validate", "record"]
    assert plan_app.registered_groups == []


def test_help_lists_the_plan_commands(tmp_path: Path) -> None:
    root = run_cli("--help", cwd=tmp_path)
    plan = run_cli("plan", "--help", cwd=tmp_path)

    assert root.returncode == plan.returncode == 0
    for command in ("init", "doctor", "plan"):
        assert command in root.stdout
    for command in ("validate", "record"):
        assert command in plan.stdout

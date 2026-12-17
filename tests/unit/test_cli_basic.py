"""The command-line entry points."""

from pathlib import Path

import typer

import sinsekvo
from tests.fixtures.cli import run_cli


def test_console_script_reports_version(tmp_path: Path) -> None:
    result = run_cli("--version", cwd=tmp_path, use_console_script=True)

    assert result.returncode == 0
    assert result.stdout.strip() == sinsekvo.__version__ == "0.2.0"


def test_module_invocation_reports_version(tmp_path: Path) -> None:
    result = run_cli("--version", cwd=tmp_path)

    assert result.returncode == 0
    assert result.stdout.strip() == "0.2.0"


def test_help_exits_successfully(tmp_path: Path) -> None:
    result = run_cli("--help", cwd=tmp_path)

    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_only_implemented_commands_are_registered() -> None:
    from sinsekvo.cli import app, plan_app, run_app

    def names(application: typer.Typer) -> list[str]:
        return [
            str(command.name or getattr(command.callback, "__name__", ""))
            for command in application.registered_commands
        ]

    assert names(app) == ["init", "update", "doctor", "archive", "status", "list"]
    assert [group.typer_instance for group in app.registered_groups] == [plan_app, run_app]
    assert (plan_app.info.name, run_app.info.name) == ("plan", "run")
    assert names(plan_app) == ["validate", "approve", "record"]
    assert names(run_app) == [
        "start",
        "heartbeat",
        "pause",
        "release",
        "next",
        "context",
        "transition",
        "reconcile",
        "recover",
    ]
    assert plan_app.registered_groups == run_app.registered_groups == []


def test_help_lists_the_plan_and_run_commands(tmp_path: Path) -> None:
    root = run_cli("--help", cwd=tmp_path)
    plan = run_cli("plan", "--help", cwd=tmp_path)
    run = run_cli("run", "--help", cwd=tmp_path)
    start = run_cli("run", "start", "--help", cwd=tmp_path)

    assert root.returncode == plan.returncode == run.returncode == start.returncode == 0
    for command in ("init", "update", "doctor", "plan", "run", "status", "list", "archive"):
        assert command in root.stdout
    for command in ("validate", "approve", "record"):
        assert command in plan.stdout
    for command in (
        "start",
        "next",
        "context",
        "transition",
        "heartbeat",
        "pause",
        "release",
        "reconcile",
        "recover",
    ):
        assert command in run.stdout
    for option in (
        "--approve-baseline",
        "--owner-pid",
        "--take-over-lock",
        "--acknowledge-provenance",
    ):
        assert option in start.stdout

"""Exit codes, the JSON envelope and command error handling."""

import json
from collections.abc import Callable
from typing import Annotated

import pytest
import typer
from typer.testing import CliRunner

from sinsekvo.errors import (
    ApprovalMismatchError,
    BlockedError,
    ExitCode,
    IncompatibleEnvironmentError,
    InvalidInputError,
    LockConflictError,
    SinsekvoError,
)
from sinsekvo.output import command_errors, diagnostic, emit_json


def _app(action: Callable[[], None]) -> typer.Typer:
    app = typer.Typer()

    @app.callback()
    def root() -> None:
        """Test application."""

    @app.command()
    @command_errors
    def run(json_output: Annotated[bool, typer.Option("--json")] = False) -> None:
        action()

    return app


def _raiser(error: Exception) -> Callable[[], None]:
    def action() -> None:
        raise error

    return action


@pytest.mark.parametrize(
    ("error_type", "exit_code"),
    [
        (InvalidInputError, 2),
        (BlockedError, 3),
        (IncompatibleEnvironmentError, 4),
        (LockConflictError, 5),
        (ApprovalMismatchError, 6),
    ],
)
def test_error_classes_map_to_exit_codes(error_type: type[SinsekvoError], exit_code: int) -> None:
    result = CliRunner().invoke(_app(_raiser(error_type("it failed"))), ["run"])

    assert result.exit_code == exit_code
    assert error_type.exit_code == exit_code
    assert result.stdout == ""
    assert "error: it failed" in result.stderr


def test_exit_code_table_is_complete() -> None:
    assert [code.value for code in ExitCode] == [0, 1, 2, 3, 4, 5, 6]


def test_successful_command_exits_with_zero() -> None:
    result = CliRunner().invoke(_app(lambda: None), ["run"])

    assert result.exit_code == 0


def test_json_failure_prints_exactly_one_error_object() -> None:
    error = IncompatibleEnvironmentError(
        "openspec is missing", code="openspec.executable_missing", remediation="install it"
    )

    result = CliRunner().invoke(_app(_raiser(error)), ["run", "--json"])

    assert result.exit_code == 4
    document = json.loads(result.stdout)
    assert document == {
        "schemaVersion": 1,
        "error": {
            "code": "openspec.executable_missing",
            "message": "openspec is missing",
            "remediation": "install it",
        },
    }
    assert "error: openspec is missing" in result.stderr
    assert "fix: install it" in result.stderr


def test_failure_without_json_keeps_stdout_empty() -> None:
    result = CliRunner().invoke(_app(_raiser(InvalidInputError("bad value"))), ["run"])

    assert result.stdout == ""
    assert "error: bad value" in result.stderr


def test_unclassified_error_exits_with_one_without_stack_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SINSEKVO_DEBUG", raising=False)

    result = CliRunner().invoke(_app(_raiser(RuntimeError("boom"))), ["run", "--json"])

    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]["code"] == "unexpected_error"
    assert result.stderr.strip() == "error: unexpected RuntimeError: boom"
    assert "Traceback" not in result.stderr


def test_debug_variable_adds_stack_trace_on_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SINSEKVO_DEBUG", "1")

    result = CliRunner().invoke(_app(_raiser(RuntimeError("boom"))), ["run"])

    assert result.exit_code == 1
    assert "Traceback" in result.stderr
    assert result.stdout == ""


def test_typer_exit_passes_through() -> None:
    result = CliRunner().invoke(_app(_raiser(typer.Exit(4))), ["run"])

    assert result.exit_code == 4
    assert result.stderr == ""


def test_unknown_option_is_invalid_input() -> None:
    result = CliRunner().invoke(_app(lambda: None), ["run", "--nope"])

    assert result.exit_code == 2


def test_structured_output_is_one_versioned_object_and_diagnostics_use_stderr() -> None:
    def action() -> None:
        diagnostic("warning: something to know")
        emit_json({"value": 3, "name": "x"})

    result = CliRunner().invoke(_app(action), ["run", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"schemaVersion": 1, "name": "x", "value": 3}
    assert "warning" not in result.stdout
    assert result.stderr == "warning: something to know\n"

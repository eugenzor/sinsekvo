"""Structured output and the error handling shared by every command."""

import functools
import json
import os
import sys
import traceback
from collections.abc import Callable, Mapping
from typing import Any

import typer

from sinsekvo.errors import ExitCode, SinsekvoError

SCHEMA_VERSION = 1
DEBUG_VARIABLE = "SINSEKVO_DEBUG"
JSON_FLAG_PARAMETER = "json_output"


def emit_json(payload: Mapping[str, Any]) -> None:
    """Print exactly one versioned JSON object on stdout."""
    document = {"schemaVersion": SCHEMA_VERSION, **payload}
    sys.stdout.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
    sys.stdout.flush()


def emit_text(line: str = "") -> None:
    """Print one line of human-readable output on stdout."""
    sys.stdout.write(line + "\n")


def diagnostic(message: str) -> None:
    """Print a diagnostic on stderr, never on stdout."""
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def error_payload(code: str, message: str, remediation: str | None) -> dict[str, Any]:
    """Build the error object reported under ``--json``."""
    error: dict[str, Any] = {"code": code, "message": message}
    if remediation is not None:
        error["remediation"] = remediation
    return {"error": error}


def command_errors[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Turn failures of a command into stderr text, JSON and an exit code.

    The command line's entry point is the Typer object itself, so there is no
    outer function in which to catch errors; every command is decorated
    instead. A command that supports ``--json`` names that parameter
    ``json_output``.
    """

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        as_json = bool(kwargs.get(JSON_FLAG_PARAMETER, False))
        try:
            return func(*args, **kwargs)
        except (typer.Exit, typer.Abort, typer.exceptions.TyperException):
            raise
        except SinsekvoError as error:
            diagnostic(f"error: {error.message}")
            if error.detail is not None:
                diagnostic(f"output: {error.detail}")
            if error.remediation is not None:
                diagnostic(f"fix: {error.remediation}")
            if as_json:
                emit_json(error_payload(error.code, error.message, error.remediation))
            raise typer.Exit(int(error.exit_code)) from error
        except Exception as error:
            if os.environ.get(DEBUG_VARIABLE) == "1":
                traceback.print_exc(file=sys.stderr)
            message = f"unexpected {type(error).__name__}: {error}"
            diagnostic(f"error: {message}")
            if as_json:
                emit_json(error_payload("unexpected_error", message, None))
            raise typer.Exit(int(ExitCode.UNEXPECTED)) from error

    return wrapper

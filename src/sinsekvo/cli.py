"""The ``sinsekvo`` command line."""

from pathlib import Path
from typing import Annotated

import typer

from sinsekvo import __version__
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.errors import ExitCode
from sinsekvo.installer.initialize import initialize
from sinsekvo.output import command_errors, diagnostic, emit_json, emit_text

app = typer.Typer(
    name="sinsekvo",
    help="Orchestrate sequences of OpenSpec changes.",
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

JsonOption = Annotated[
    bool,
    typer.Option("--json", help="Print one versioned JSON object on stdout."),
]


def _print_version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_print_version,
            is_eager=True,
            help="Print the installed Sinsekvo version and exit.",
        ),
    ] = False,
) -> None:
    """Orchestrate sequences of OpenSpec changes."""


@app.command()
@command_errors
def init(json_output: JsonOption = False) -> None:
    """Prepare this OpenSpec repository for Sinsekvo."""
    result = initialize(Path.cwd(), Path.home())
    for warning in result.warnings:
        diagnostic(f"warning: {warning}")
    if json_output:
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)


@app.command()
@command_errors
def doctor(json_output: JsonOption = False) -> None:
    """Check that this repository and its tools can run Sinsekvo."""
    report = run_doctor(Path.cwd(), Path.home())
    if json_output:
        for finding in (*report.blocking, *report.warnings):
            diagnostic(f"{finding.severity}: [{finding.check}] {finding.message}")
        emit_json(report.to_json())
    else:
        emit_text(f"Sinsekvo doctor: {report.facts['root'] or Path.cwd()}")
        for line in report.to_text():
            emit_text(line)
    if report.blocking:
        raise typer.Exit(int(ExitCode.INCOMPATIBLE_ENVIRONMENT))

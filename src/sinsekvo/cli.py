"""The ``sinsekvo`` command line."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from sinsekvo import __version__
from sinsekvo.config import default_config, load_config
from sinsekvo.core.paths import ProjectLayout, find_repository_root, resolve_within
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.errors import ExitCode
from sinsekvo.installer.initialize import initialize
from sinsekvo.output import command_errors, diagnostic, emit_json, emit_text
from sinsekvo.plans.service import PlanInvalidError, record_activity, validate_plan

app = typer.Typer(
    name="sinsekvo",
    help="Orchestrate sequences of OpenSpec changes.",
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

plan_app = typer.Typer(
    name="plan",
    help="Validate plan documents and record plan activity.",
    add_completion=False,
    no_args_is_help=True,
)
app.add_typer(plan_app)

JsonOption = Annotated[
    bool,
    typer.Option("--json", help="Print one versioned JSON object on stdout."),
]
PlanIdArgument = Annotated[
    str,
    typer.Argument(help="Name of the plan's directory in sinsekvo/plans/."),
]


class PlanActivity(StrEnum):
    """The plan activities that ``plan record`` can record."""

    EXPLORATION = "exploration"
    PROPOSAL = "proposal"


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


def _plan_context() -> tuple[ProjectLayout, Path]:
    """The layout of the current repository and its OpenSpec directory."""
    layout = ProjectLayout(find_repository_root(Path.cwd()))
    if layout.config_path.is_file():
        config = load_config(layout.config_path, root=layout.root).config
    else:
        config = default_config().config
    return layout, resolve_within(layout.root, config.openspec.root)


@plan_app.command("validate")
@command_errors
def plan_validate(plan_id: PlanIdArgument, json_output: JsonOption = False) -> None:
    """Validate a plan and report its items and approval digest. Changes nothing."""
    layout, openspec_dir = _plan_context()
    result = validate_plan(layout, plan_id, openspec_dir=openspec_dir)
    if json_output:
        for finding in result.diagnostics:
            diagnostic(finding.to_stderr())
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)
    if not result.valid:
        raise typer.Exit(int(ExitCode.INVALID_INPUT))


@plan_app.command("record")
@command_errors
def plan_record(
    plan_id: PlanIdArgument,
    activity: Annotated[
        PlanActivity,
        typer.Option("--activity", help="The persisted activity to record in metadata.json."),
    ],
    json_output: JsonOption = False,
) -> None:
    """Record exploration or proposal activity of a plan in its metadata.json."""
    layout, openspec_dir = _plan_context()
    try:
        result = record_activity(layout, plan_id, activity.value, openspec_dir=openspec_dir)
    except PlanInvalidError as error:
        for finding in error.result.diagnostics:
            diagnostic(finding.to_stderr())
        raise
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(result.to_text())

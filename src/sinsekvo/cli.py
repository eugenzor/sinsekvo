"""The ``sinsekvo`` command line."""

import contextlib
import sys
from collections.abc import Iterator
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

import typer

from sinsekvo import __version__
from sinsekvo.core.clock import utc_now
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.errors import ExitCode
from sinsekvo.execution.approval import approve_plan
from sinsekvo.execution.dispatch import next_disposition, stage_context
from sinsekvo.execution.plan_access import Workspace, recorded_state, version_1_approval
from sinsekvo.execution.plan_archive import archive_command
from sinsekvo.execution.session import (
    PreflightFailedError,
    RepairBlockedError,
    end_run,
    run_heartbeat,
    start_run,
)
from sinsekvo.execution.transitions import TransitionRequest, run_transition
from sinsekvo.installer.initialize import initialize
from sinsekvo.installer.legacy import MIGRATE_OPTION
from sinsekvo.installer.sync import AssetConflictError
from sinsekvo.installer.update import update as update_installation
from sinsekvo.output import command_errors, diagnostic, emit_json, emit_text
from sinsekvo.persistence.lock import command_lock
from sinsekvo.plans.service import PlanInvalidError, record_activity, validate_plan
from sinsekvo.reconcile.commands import reconcile_plan, recover_plan, report_lines
from sinsekvo.reporting.listing import list_plans, text_lines
from sinsekvo.reporting.status import plan_status
from sinsekvo.reporting.terminal import printable

app = typer.Typer(
    name="sinsekvo",
    help="Orchestrate sequences of OpenSpec changes.",
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

plan_app = typer.Typer(
    name="plan",
    help="Validate, approve and record activity of plan documents.",
    add_completion=False,
    no_args_is_help=True,
)
app.add_typer(plan_app)

run_app = typer.Typer(
    name="run",
    help="Start, drive and end an execution run of an approved plan.",
    add_completion=False,
    no_args_is_help=True,
)
app.add_typer(run_app)

JsonOption = Annotated[
    bool,
    typer.Option("--json", help="Print one versioned JSON object on stdout."),
]
PlanIdArgument = Annotated[
    str,
    typer.Argument(help="Name of the plan's directory in sinsekvo/plans/."),
]
RunIdOption = Annotated[
    str,
    typer.Option("--run-id", help="The run ID that `sinsekvo run start` printed."),
]
RunTokenOption = Annotated[
    str,
    typer.Option(
        "--run-token",
        envvar="SINSEKVO_RUN_TOKEN",
        show_envvar=True,
        help="The run token that `sinsekvo run start` printed.",
    ),
]

OwnerPidOption = Annotated[
    int | None,
    typer.Option(
        "--owner-pid",
        envvar="SINSEKVO_OWNER_PID",
        show_envvar=True,
        min=1,
        help=(
            "The long-lived process that drives the run, such as the agent session; the run's "
            "lock is abandoned once it is gone. Without it, liveness is never guessed."
        ),
    ),
]

TakeOverLockOption = Annotated[
    str | None,
    typer.Option(
        "--take-over-lock",
        help=(
            "Confirm that the holder of the repository lock with this ID is gone and take the "
            "lock over; needed only when its ownership cannot be established."
        ),
    ),
]

ItemIdArgument = Annotated[
    str | None,
    typer.Argument(help="The item ID; omit it and pass --final for the final stage."),
]
FinalOption = Annotated[
    bool,
    typer.Option("--final", help="Address the final verification stage instead of an item."),
]


class StageChoice(StrEnum):
    """The stages ``run transition`` accepts."""

    EXPLORE = "explore"
    PROPOSE = "propose"
    APPLY = "apply"
    VERIFY = "verify"
    ARCHIVE = "archive"


class OutcomeChoice(StrEnum):
    """The outcomes ``run transition`` accepts."""

    STARTED = "started"
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"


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


@contextlib.contextmanager
def _asset_diagnostics() -> Iterator[None]:
    """Print each conflicting managed file and its resolution, then re-raise."""
    try:
        yield
    except AssetConflictError as error:
        for item in error.conflicts:
            diagnostic(f"conflict: {item.path}: {item.message}")
            if item.remediation is not None:
                diagnostic(f"fix: {item.remediation}")
        raise


@app.command()
@command_errors
def init(
    tools: Annotated[
        str | None,
        typer.Option(
            "--tools",
            help=(
                "Comma-separated agent tools to install assets for: claude, codex. Without it "
                "the installed selection is kept, and Claude Code is used on a first run."
            ),
        ),
    ] = None,
    json_output: JsonOption = False,
) -> None:
    """Prepare this OpenSpec repository for Sinsekvo and install its agent assets."""
    with _asset_diagnostics():
        result = initialize(Path.cwd(), Path.home(), tools, at=utc_now())
    for warning in result.warnings:
        diagnostic(f"warning: {warning}")
    if json_output:
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)


@app.command()
@command_errors
def update(
    check: Annotated[
        bool,
        typer.Option(
            "--check",
            help="Report what update would change and exit with 3 if anything; change nothing.",
        ),
    ] = False,
    migrate_legacy_verify: Annotated[
        bool,
        typer.Option(
            MIGRATE_OPTION,
            help=(
                "Move a legacy `openspec.models.verify` entry to `verification` and rewrite "
                "sinsekvo/config.yaml; values and key order are kept, YAML comments are not."
            ),
        ),
    ] = False,
    take_over_lock: TakeOverLockOption = None,
    json_output: JsonOption = False,
) -> None:
    """Synchronize the managed skills and agent definitions with the installed package."""
    result = update_installation(
        Path.cwd(),
        check=check,
        migrate_legacy_verify=migrate_legacy_verify,
        take_over_lock=take_over_lock,
        at=utc_now(),
    )
    for plan in result.legacy:
        diagnostic(f"warning: {plan.message()}")
    for item in result.plan.conflicts:
        diagnostic(f"conflict: {item.path}: {item.message}")
        if item.remediation is not None:
            diagnostic(f"fix: {item.remediation}")
    if json_output:
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)
    failure = result.failure
    if failure is not None:
        diagnostic(f"error: [{failure[0]}] {failure[1]}")
        raise typer.Exit(int(result.exit_code))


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


@contextlib.contextmanager
def _plan_diagnostics() -> Iterator[None]:
    """Print the findings behind an invalid plan or a failed preflight, then re-raise."""
    try:
        yield
    except PlanInvalidError as error:
        for finding in error.result.diagnostics:
            diagnostic(finding.to_stderr())
        raise
    except RepairBlockedError as error:
        for blocker in error.findings:
            diagnostic(f"blocked: {blocker.to_text()}")
            if blocker.remediation is not None:
                diagnostic(f"fix: {blocker.remediation}")
        raise
    except PreflightFailedError as error:
        for check in error.findings:
            diagnostic(f"{check.severity}: [{check.check}] {check.message}")
            if check.remediation is not None:
                diagnostic(f"fix: {check.remediation}")
        raise


@plan_app.command("validate")
@command_errors
def plan_validate(plan_id: PlanIdArgument, json_output: JsonOption = False) -> None:
    """Validate a plan and report its items and approval digest. Changes nothing."""
    workspace = Workspace.discover(Path.cwd())
    state = recorded_state(workspace, plan_id)
    result = validate_plan(
        workspace.layout,
        plan_id,
        openspec_dir=workspace.openspec_dir,
        owned_change_ids=frozenset() if state is None else state.owned_change_ids(),
        version_1_approval=version_1_approval(state),
    )
    if json_output:
        for finding in result.diagnostics:
            diagnostic(finding.to_stderr())
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)
    if not result.valid:
        raise typer.Exit(int(ExitCode.INVALID_INPUT))


@plan_app.command("approve")
@command_errors
def plan_approve(
    plan_id: PlanIdArgument,
    digest: Annotated[
        str,
        typer.Option(
            "--digest",
            help="The approval digest `plan validate` reported: sha256:<hex> or the hex digits.",
        ),
    ],
    note: Annotated[
        str | None,
        typer.Option(
            "--note",
            help="One line, at most 500 characters, recorded with the approval: why it was given.",
        ),
    ] = None,
    json_output: JsonOption = False,
) -> None:
    """Approve the reviewed content of a plan by its digest."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = approve_plan(workspace, plan_id, digest, utc_now(), note)
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(result.to_text())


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
    workspace = Workspace.discover(Path.cwd())
    with (
        _plan_diagnostics(),
        command_lock(workspace.layout, plan_id=plan_id, command="plan record", at=utc_now()),
    ):
        state = recorded_state(workspace, plan_id)
        result = record_activity(
            workspace.layout,
            plan_id,
            activity.value,
            openspec_dir=workspace.openspec_dir,
            owned_change_ids=frozenset() if state is None else state.owned_change_ids(),
            version_1_approval=version_1_approval(state),
        )
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(result.to_text())


@run_app.command("start")
@command_errors
def run_start(
    plan_id: PlanIdArgument,
    approve_baseline: Annotated[
        bool,
        typer.Option(
            "--approve-baseline",
            help=(
                "On the first start, record the uncommitted changes of the worktree as the "
                "approved baseline instead of refusing to start."
            ),
        ),
    ] = False,
    owner_pid: OwnerPidOption = None,
    take_over_lock: TakeOverLockOption = None,
    acknowledge_provenance: Annotated[
        str | None,
        typer.Option(
            "--acknowledge-provenance",
            help=(
                "Acknowledge a changed routing, configuration or managed asset set since the "
                "previous run by the provenance digest the refusal named."
            ),
        ),
    ] = None,
    json_output: JsonOption = False,
) -> None:
    """Start a run of an approved plan, or continue it; never resets progress."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = start_run(
            workspace,
            plan_id,
            approve_baseline=approve_baseline,
            start=Path.cwd(),
            home=Path.home(),
            at=utc_now(),
            owner_pid=owner_pid,
            take_over_lock=take_over_lock,
            acknowledge_provenance=acknowledge_provenance,
        )
    if json_output:
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)


@run_app.command("heartbeat")
@command_errors
def run_heartbeat_command(
    plan_id: PlanIdArgument,
    run_id: RunIdOption,
    run_token: RunTokenOption,
    json_output: JsonOption = False,
) -> None:
    """Refresh the heartbeat of the active run's lock."""
    workspace = Workspace.discover(Path.cwd())
    result = run_heartbeat(workspace, plan_id, run_id, run_token, utc_now())
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(f"Heartbeat of run {run_id} recorded at {result.heartbeat_at}")


def _end_run(
    plan_id: str,
    run_id: str,
    run_token: str,
    json_output: bool,
    reason: Literal["paused", "released"],
) -> None:
    workspace = Workspace.discover(Path.cwd())
    result = end_run(workspace, plan_id, run_id, run_token, utc_now(), reason)
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(f"Run {run_id} of plan {plan_id} {reason}; status {result.status}")


@run_app.command("pause")
@command_errors
def run_pause(
    plan_id: PlanIdArgument,
    run_id: RunIdOption,
    run_token: RunTokenOption,
    json_output: JsonOption = False,
) -> None:
    """End the active run cooperatively; a later `run start` continues it."""
    _end_run(plan_id, run_id, run_token, json_output, "paused")


@run_app.command("release")
@command_errors
def run_release(
    plan_id: PlanIdArgument,
    run_id: RunIdOption,
    run_token: RunTokenOption,
    json_output: JsonOption = False,
) -> None:
    """End the active run and release the repository lock; progress is kept."""
    _end_run(plan_id, run_id, run_token, json_output, "released")


@run_app.command("next")
@command_errors
def run_next(
    plan_id: PlanIdArgument,
    run_id: RunIdOption,
    json_output: JsonOption = False,
) -> None:
    """Report the next item and stage, or a blocked or completed disposition. Changes nothing."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = next_disposition(workspace, plan_id, run_id)
    if json_output:
        emit_json(result)
        return
    if result["disposition"] == "stage":
        target = "final stage" if result["itemId"] is None else f"item {result['itemId']}"
        emit_text(
            f"Next: {target}, stage {result['stage']}, attempt {result['attempt']}"
            f"{' (open)' if result['attemptOpen'] else ''}: {result['worker']} "
            f"({result['model']}, {result['effort']}); state revision {result['stateRevision']}"
        )
    elif result["disposition"] == "blocked":
        emit_text(f"Blocked at {result['stage']}: [{result['code']}] {result['message']}")
    else:
        emit_text(f"Completed at {result['completedAt']}")


@run_app.command("context")
@command_errors
def run_context(
    plan_id: PlanIdArgument,
    item_id: ItemIdArgument = None,
    final: FinalOption = False,
    json_output: JsonOption = False,
) -> None:
    """Report the exact context of a target's current stage. Changes nothing."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = stage_context(workspace, plan_id, item_id, final=final)
    if json_output:
        emit_json(result)
        return
    target = "final stage" if result["itemId"] is None else f"item {result['itemId']}"
    emit_text(f"{target} of plan {plan_id}: stage {result['stage']}, attempt {result['attempt']}")
    emit_text(f"Plan: {result['planPath']}")
    emit_text(f"Evidence: {result['evidencePath']}")
    if result["prompt"] is not None:
        emit_text("Prompt:")
        sys.stdout.write(result["prompt"])


@run_app.command("transition")
@command_errors
def run_transition_command(
    plan_id: PlanIdArgument,
    run_id: RunIdOption,
    run_token: RunTokenOption,
    expected_revision: Annotated[
        int,
        typer.Option("--expected-revision", help="The state revision the request is based on."),
    ],
    stage: Annotated[StageChoice, typer.Option("--stage", help="The target's current stage.")],
    outcome: Annotated[OutcomeChoice, typer.Option("--outcome", help="What happened.")],
    item_id: ItemIdArgument = None,
    final: FinalOption = False,
    evidence: Annotated[
        str | None,
        typer.Option("--evidence", help="Evidence file inside the plan's evidence directory."),
    ] = None,
    observed_model: Annotated[
        str | None,
        typer.Option("--observed-model", help="The model the worker actually ran with, if known."),
    ] = None,
    observed_effort: Annotated[
        str | None,
        typer.Option(
            "--observed-effort", help="The effort the worker actually ran with, if known."
        ),
    ] = None,
    worker_id: Annotated[
        list[str] | None,
        typer.Option(
            "--worker-id",
            help=(
                "The identifier the host returned for a delegation of the closing attempt; "
                "repeat it for each delegation. Its token use is recorded with the attempt."
            ),
        ),
    ] = None,
    json_output: JsonOption = False,
) -> None:
    """Record a stage transition of an item or of the final stage."""
    workspace = Workspace.discover(Path.cwd())
    request = TransitionRequest(
        plan_id=plan_id,
        item_id=item_id,
        final=final,
        run_id=run_id,
        run_token=run_token,
        expected_revision=expected_revision,
        stage=stage.value,
        outcome=outcome.value,
        evidence=evidence,
        observed_model=observed_model,
        observed_effort=observed_effort,
        worker_ids=tuple(worker_id or ()),
    )
    with _plan_diagnostics():
        result = run_transition(workspace, request, utc_now(), home=Path.home(), notify=diagnostic)
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(result.to_text())


@run_app.command("reconcile")
@command_errors
def run_reconcile(plan_id: PlanIdArgument, json_output: JsonOption = False) -> None:
    """Report drift between the plan's records and the repository. Changes nothing."""
    workspace = Workspace.discover(Path.cwd())
    report = reconcile_plan(workspace, plan_id)
    if json_output:
        emit_json(report.to_json())
    else:
        for line in report_lines(report):
            emit_text(line)


@run_app.command("recover")
@command_errors
def run_recover(
    plan_id: PlanIdArgument,
    run_id: Annotated[
        str | None,
        typer.Option("--run-id", help="Recover on behalf of the active run with this ID."),
    ] = None,
    run_token: Annotated[
        str | None,
        typer.Option(
            "--run-token",
            envvar="SINSEKVO_RUN_TOKEN",
            show_envvar=True,
            help="The token of the active run, with --run-id.",
        ),
    ] = None,
    take_over_lock: TakeOverLockOption = None,
    json_output: JsonOption = False,
) -> None:
    """Apply the safe repairs of an interrupted plan under the lock; report what remains."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = recover_plan(
            workspace,
            plan_id,
            utc_now(),
            run_id=run_id,
            token=run_token if run_id is not None else None,
            take_over_lock=take_over_lock,
        )
    if json_output:
        emit_json(result.to_json())
    else:
        for line in result.to_text():
            emit_text(line)
    if result.blocked:
        for finding in result.report.blocking:
            diagnostic(f"blocked: {finding.to_text()}")
        raise typer.Exit(int(ExitCode.BLOCKED))


@app.command("archive")
@command_errors
def archive(plan_id: PlanIdArgument, json_output: JsonOption = False) -> None:
    """Move a plan with confirmed final acceptance to sinsekvo/archive/."""
    workspace = Workspace.discover(Path.cwd())
    with _plan_diagnostics():
        result = archive_command(workspace, plan_id, utc_now())
    if json_output:
        emit_json(result.to_json())
    else:
        emit_text(result.to_text())


@app.command("status")
@command_errors
def status(plan_id: PlanIdArgument, json_output: JsonOption = False) -> None:
    """Show where a plan stands: items, stages, blockers, drift and the next action."""
    workspace = Workspace.discover(Path.cwd())
    view = plan_status(workspace, plan_id)
    if json_output:
        emit_json(view.to_json())
    else:
        for line in view.to_text():
            emit_text(line)


@app.command("list")
@command_errors
def list_command(json_output: JsonOption = False) -> None:
    """List every plan that is not archived, with its verified progress. Changes nothing."""
    workspace = Workspace.discover(Path.cwd())
    rows = list_plans(workspace)
    if json_output:
        emit_json({"plans": [row.to_json() for row in rows]})
    else:
        for line in text_lines(rows, utc_now()):
            emit_text(printable(line))

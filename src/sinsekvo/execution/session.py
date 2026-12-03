"""Runs: start or continue, heartbeat, pause and release.

``run start`` never resets progress. It runs the doctor checks for
execution before it locks anything, then takes the run lock, checks the
approval, applies the dirty-worktree rule on the first start, resumes
blocked targets whose budget allows, and records the run with a snapshot of
the routing and configuration it starts under.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sinsekvo.agents.router import resolve_routes
from sinsekvo.core.clock import format_timestamp
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.diagnostics.registry import Finding
from sinsekvo.errors import (
    BlockedError,
    IncompatibleEnvironmentError,
    LockConflictError,
)
from sinsekvo.execution.approval import (
    RUN_INTERRUPTED,
    approval_mismatch,
    invalidate,
    never_approved,
)
from sinsekvo.execution.plan_access import Workspace, check_approval, validate_with_state
from sinsekvo.execution.policy import is_resumable
from sinsekvo.execution.worktree import uncommitted_changes
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.lock import (
    LOCK_NOT_OWNER,
    LockRecord,
    acquire,
    heartbeat,
    new_run_credentials,
    release,
    state_mutex,
    verify_run_owner,
)
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Baseline,
    BaselineEntry,
    BaselineSource,
    PlanState,
    Route,
    RunRecord,
    StageName,
    end_active_run,
    load_state,
    next_state,
    persist,
)

PREFLIGHT_FAILED = "preflight.failed"
WORKTREE_DIRTY = "worktree.dirty"
RUN_BLOCKED = "run.blocked"
FINAL_TARGET = "final"


class PreflightFailedError(IncompatibleEnvironmentError):
    """The doctor checks found blocking problems; each finding is reported."""

    default_code = PREFLIGHT_FAILED

    def __init__(self, findings: tuple[Finding, ...]) -> None:
        super().__init__(
            f"preflight found {len(findings)} blocking problem(s): "
            + "; ".join(f"[{finding.check}] {finding.message}" for finding in findings),
            remediation="resolve the findings (see `sinsekvo doctor`), then start again",
        )
        self.findings = findings


@dataclass(frozen=True)
class StartResult:
    """What ``run start`` reports. A completed plan has no run."""

    plan_id: str
    status: str
    state_revision: int
    resumed: bool
    run_id: str | None = None
    run_token: str | None = None
    config_digest: str | None = None
    routing: dict[str, Any] | None = None
    baseline: dict[str, Any] | None = None
    completed_at: str | None = None
    resumed_targets: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "runId": self.run_id,
            "runToken": self.run_token,
            "stateRevision": self.state_revision,
            "status": self.status,
            "configDigest": self.config_digest,
            "routing": self.routing,
            "baseline": self.baseline,
            "resumed": self.resumed,
            "resumedTargets": self.resumed_targets,
            "completedAt": self.completed_at,
        }

    def to_text(self) -> list[str]:
        if self.run_id is None:
            return [f"Plan {self.plan_id} was completed at {self.completed_at}"]
        verb = "Continued" if self.resumed else "Started"
        return [
            f"{verb} run {self.run_id} of plan {self.plan_id} at state revision "
            f"{self.state_revision}",
            f"Run token: {self.run_token}",
        ]


def _completed(state: PlanState) -> StartResult:
    return StartResult(
        plan_id=state.plan_id,
        status=state.status,
        state_revision=state.state_revision,
        resumed=False,
        completed_at=state.completed_at,
    )


def _has_progress(state: PlanState) -> bool:
    return bool(state.runs) or any(
        item.attempts or item.status == "completed" for item in state.items.values()
    )


def _baseline(workspace: Workspace, plan_id: str, approve_baseline: bool, stamp: str) -> Baseline:
    entries = uncommitted_changes(workspace.layout.root, plan_id)
    if not entries:
        return Baseline(recorded_at=stamp, clean=True, approved_by=None, entries=[])
    source: BaselineSource | None = (
        "flag"
        if approve_baseline
        else "config"
        if workspace.loaded.config.execution.allow_dirty_worktree
        else None
    )
    if source is None:
        listing = ", ".join(f"{entry.status.strip()} {entry.path}" for entry in entries)
        raise BlockedError(
            f"the worktree has uncommitted changes outside the plan directory: {listing}",
            code=WORKTREE_DIRTY,
            remediation=(
                "commit or stash them yourself, or record them as the baseline with "
                "`sinsekvo run start <plan-id> --approve-baseline`"
            ),
        )
    return Baseline(
        recorded_at=stamp,
        clean=False,
        approved_by=source,
        entries=[BaselineEntry(status=entry.status, path=entry.path) for entry in entries],
    )


def _resume_blocked(state: PlanState, max_attempts: int) -> list[str]:
    """Unblock every blocked target whose budget allows; refuse if one cannot continue."""
    approval = state.approval
    if approval is None:
        raise RuntimeError("blocked targets are resumed only under a current approval")
    targets: list[tuple[str, Any]] = [
        (item_id, item) for item_id, item in state.items.items() if item.status == "blocked"
    ]
    if state.final.status == "blocked":
        targets.append((FINAL_TARGET, state.final))
    stuck = [
        (name, target)
        for name, target in targets
        if not is_resumable(target, approval.digest, max_attempts)
    ]
    if stuck:
        details = "; ".join(
            f"{name} at {target.blocker.stage}: [{target.blocker.code}] {target.blocker.message}"
            for name, target in stuck
        )
        raise BlockedError(
            f"the plan is blocked and its attempt budget is exhausted: {details}",
            code=RUN_BLOCKED,
            remediation="resolve the blocker, revise the plan and approve it again",
        )
    for _, target in targets:
        target.status = "running"
        target.blocker = None
    return [name for name, _ in targets]


def _routing(workspace: Workspace) -> dict[StageName, Route]:
    return {
        stage.value: Route(worker=route.worker, model=route.model, effort=route.effort)
        for stage, route in resolve_routes(workspace.loaded).items()
    }


def start_run(
    workspace: Workspace,
    plan_id: str,
    *,
    approve_baseline: bool,
    start: Path,
    home: Path,
    at: datetime,
) -> StartResult:
    """Start a run of an approved plan, or continue it; never reset anything."""
    paths = workspace.runtime(plan_id)
    report = run_doctor(start, home, purpose="execution")
    if report.blocking:
        raise PreflightFailedError(report.blocking)
    existing = load_state(paths)
    if existing is None:
        raise never_approved(plan_id)
    if existing.status == "completed":
        return _completed(existing)
    credentials = new_run_credentials()
    lock = acquire(
        workspace.layout,
        kind="run",
        plan_id=plan_id,
        command="run start",
        at=at,
        run_id=credentials.run_id,
        token=credentials.token,
    )
    try:
        result = _start_locked(workspace, paths, lock, approve_baseline, at)
    except BaseException:
        # Releasing checks the lock ID, so a lock invalidation already removed stays removed.
        release(workspace.layout, lock)
        raise
    if result.run_id is None:
        release(workspace.layout, lock)
        return result
    return replace(result, run_token=credentials.token)


def _start_locked(
    workspace: Workspace,
    paths: RuntimePaths,
    lock: LockRecord,
    approve_baseline: bool,
    at: datetime,
) -> StartResult:
    state = load_state(paths)
    if state is None:
        raise never_approved(paths.plan_id)
    if state.status == "completed":
        return _completed(state)
    if state.run is not None:
        raise BlockedError(
            f"run {state.run.run_id} is recorded as active but holds no lock; ownership is "
            "ambiguous",
            code=RUN_INTERRUPTED,
            remediation="the interrupted run must be reconciled before execution continues",
        )
    valid = validate_with_state(workspace, paths.plan_id, state)
    approval = check_approval(state, valid.digest)
    if approval == "missing":
        raise approval_mismatch(None, valid.digest.value)
    if approval == "differs":
        invalidate(paths, state, valid.digest, at, lock)
    stamp = format_timestamp(at)
    baseline = (
        _baseline(workspace, paths.plan_id, approve_baseline, stamp)
        if state.baseline is None
        else None
    )
    resumed = _has_progress(state)
    resumed_targets = _resume_blocked(
        state, workspace.loaded.config.execution.max_attempts_per_stage
    )
    routing = _routing(workspace)
    record = RunRecord(
        run_id=lock.run_id or "",
        started_at=stamp,
        ended_at=None,
        end_reason=None,
        config_digest=workspace.loaded.digest,
        routing=routing,
    )
    routing_json: dict[str, Any] = {
        stage: route.model_dump(mode="json") for stage, route in routing.items()
    }
    baseline_json = None if baseline is None else baseline.model_dump(mode="json", by_alias=True)
    updated = next_state(
        state,
        new_transition(
            "run.started",
            at,
            run_id=record.run_id,
            item_id=None,
            data={
                "routing": routing_json,
                "configDigest": record.config_digest,
                "baseline": baseline_json,
                "resumedTargets": resumed_targets,
            },
        ),
    )
    if baseline is not None:
        updated.baseline = baseline
    updated.run = record
    updated.runs.append(record.model_copy(deep=True))
    updated.status = "running"
    persist(paths, updated)
    current = updated.baseline
    return StartResult(
        plan_id=paths.plan_id,
        status=updated.status,
        state_revision=updated.state_revision,
        resumed=resumed,
        run_id=record.run_id,
        config_digest=record.config_digest,
        routing=routing_json,
        baseline=None if current is None else current.model_dump(mode="json", by_alias=True),
        resumed_targets=resumed_targets,
    )


@dataclass(frozen=True)
class RunCommandResult:
    plan_id: str
    run_id: str
    status: str | None
    state_revision: int | None
    heartbeat_at: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "runId": self.run_id,
            "status": self.status,
            "stateRevision": self.state_revision,
            "heartbeatAt": self.heartbeat_at,
        }


def run_heartbeat(
    workspace: Workspace, plan_id: str, run_id: str, token: str, at: datetime
) -> RunCommandResult:
    """Refresh ``heartbeatAt`` of the presented run's lock; nothing else changes."""
    paths = workspace.runtime(plan_id)
    verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
    with state_mutex(paths.mutex):
        record = verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
        updated = heartbeat(workspace.layout, record, at)
    return RunCommandResult(plan_id, run_id, None, None, heartbeat_at=updated.heartbeat_at)


def end_run(
    workspace: Workspace,
    plan_id: str,
    run_id: str,
    token: str,
    at: datetime,
    reason: Literal["paused", "released"],
) -> RunCommandResult:
    """End the presented run, keep its progress, and remove the lock."""
    paths = workspace.runtime(plan_id)
    verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
    with state_mutex(paths.mutex):
        lock = verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
        state = load_state(paths)
        if state is None or state.run is None or state.run.run_id != run_id:
            raise LockConflictError(
                f"the state of plan `{plan_id}` does not record run {run_id} as active",
                code=LOCK_NOT_OWNER,
            )
        updated = next_state(
            state,
            new_transition(
                "run.paused" if reason == "paused" else "run.released",
                at,
                run_id=run_id,
                item_id=None,
            ),
        )
        end_active_run(updated, updated.last_transition.at, reason)
        if updated.status == "running":
            updated.status = "paused"
        persist(paths, updated)
        release(workspace.layout, lock)
    return RunCommandResult(plan_id, run_id, updated.status, updated.state_revision)

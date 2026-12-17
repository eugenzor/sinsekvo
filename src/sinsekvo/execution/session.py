"""Runs: start or continue, heartbeat, pause and release.

``run start`` never resets progress. A completed or archived plan answers
from its records. Otherwise it runs the doctor checks for execution before it
locks anything, then takes the run lock (taking over an abandoned one),
reconciles and repairs the plan, checks the approval and the provenance,
applies the dirty-worktree rule on the first start, resumes blocked targets
whose budget allows, and records the run with a snapshot of the routing,
configuration and managed assets it starts under.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.hashing import DIGEST_PREFIX
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.diagnostics.registry import Finding
from sinsekvo.errors import (
    BlockedError,
    IncompatibleEnvironmentError,
    InvalidInputError,
    LockConflictError,
    SinsekvoError,
)
from sinsekvo.execution.approval import approval_mismatch, never_approved
from sinsekvo.execution.commits import announcement, own_files_message, plan_is_committed
from sinsekvo.execution.plan_access import Workspace, check_approval, validate_with_state
from sinsekvo.execution.plan_archive import archive_repair
from sinsekvo.execution.policy import (
    STAGE_FAILED,
    Target,
    enter_apply,
    is_resumable,
    open_attempt,
    remedies,
)
from sinsekvo.execution.provenance import (
    ProvenanceSnapshot,
    current_routing,
    current_snapshot,
    snapshot_differences,
    snapshot_of,
)
from sinsekvo.execution.repair_policy import REPAIR_CODES, admit
from sinsekvo.execution.worktree import all_uncommitted_changes, uncommitted_changes
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.liveness import process_exists
from sinsekvo.persistence.lock import (
    LOCK_NOT_OWNER,
    LockRecord,
    acquire_or_take_over,
    heartbeat,
    new_run_credentials,
    plan_mutex,
    release,
    state_mutex,
    verify_run_owner,
)
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Baseline,
    BaselineEntry,
    BaselineSource,
    FinalState,
    ItemState,
    PlanState,
    RunRecord,
    end_active_run,
    load_for_update,
    next_state,
    persist,
)
from sinsekvo.reconcile import findings as codes
from sinsekvo.reconcile.engine import Report, reconcile
from sinsekvo.reconcile.findings import Finding as ReconcileFinding
from sinsekvo.reconcile.observe import Observation, observe
from sinsekvo.reconcile.repairs import apply_repairs
from sinsekvo.verification.evidence import (
    ImplementationEvidence,
    VerificationEvidence,
    load_evidence,
)

PREFLIGHT_FAILED = "preflight.failed"
WORKTREE_DIRTY = "worktree.dirty"
RUN_BLOCKED = "run.blocked"
OWNER_PID_NOT_FOUND = "owner.pid_not_found"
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
    """What ``run start`` reports. A completed or archived plan has no run.

    ``auto_commit`` says whether the agent commits the progress of this run; it
    is ``None`` without a run.
    """

    plan_id: str
    status: str
    state_revision: int | None
    resumed: bool
    run_id: str | None = None
    run_token: str | None = None
    config_digest: str | None = None
    provenance_digest: str | None = None
    acknowledged_provenance: str | None = None
    routing: dict[str, Any] | None = None
    skill_versions: dict[str, str] | None = None
    baseline: dict[str, Any] | None = None
    auto_commit: bool | None = None
    # The message of a commit of Sinsekvo's own files the agent makes before the first stage.
    commit_message: str | None = None
    completed_at: str | None = None
    archive_path: str | None = None
    resumed_targets: list[str] = field(default_factory=list)
    returned_to_apply: list[str] = field(default_factory=list)
    repairs: list[dict[str, Any]] = field(default_factory=list)
    interrupted_run: str | None = None
    lock_taken_over: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "runId": self.run_id,
            "runToken": self.run_token,
            "stateRevision": self.state_revision,
            "status": self.status,
            "configDigest": self.config_digest,
            "provenanceDigest": self.provenance_digest,
            "acknowledgedProvenance": self.acknowledged_provenance,
            "routing": self.routing,
            "skillVersions": self.skill_versions,
            "baseline": self.baseline,
            "autoCommit": self.auto_commit,
            "commit": announcement(self.commit_message),
            "resumed": self.resumed,
            "resumedTargets": self.resumed_targets,
            "returnedToApply": self.returned_to_apply,
            "repairs": self.repairs,
            "interruptedRun": self.interrupted_run,
            "lockTakenOver": self.lock_taken_over,
            "completedAt": self.completed_at,
            "archivePath": self.archive_path,
        }

    def to_text(self) -> list[str]:
        if self.run_id is None:
            if self.status == "archived":
                return [f"Plan {self.plan_id} is archived at {self.archive_path}"]
            return [f"Plan {self.plan_id} was completed at {self.completed_at}"]
        verb = "Continued" if self.resumed else "Started"
        lines = [
            f"{verb} run {self.run_id} of plan {self.plan_id} at state revision "
            f"{self.state_revision}",
            f"Run token: {self.run_token}",
        ]
        if self.lock_taken_over is not None:
            lines.append(f"Took over the abandoned lock {self.lock_taken_over['lockId']}")
        if self.interrupted_run is not None:
            lines.append(f"Ended interrupted run {self.interrupted_run}")
        lines += [f"Repaired [{repair['code']}]: {repair['message']}" for repair in self.repairs]
        lines += [
            f"Item {item_id} returned to apply to repair its failed verification"
            for item_id in self.returned_to_apply
        ]
        lines.append(f"Automatic commits: {'on' if self.auto_commit else 'off'}")
        if self.commit_message is not None:
            lines.append(f"Commit Sinsekvo's own files first: {self.commit_message}")
        return lines


class RepairBlockedError(BlockedError):
    """Reconciliation found differences that need a human; each finding is reported."""

    def __init__(self, findings: list[ReconcileFinding]) -> None:
        first = findings[0]
        super().__init__(
            f"reconciliation found {len(findings)} problem(s) that need a human: "
            + "; ".join(finding.to_text() for finding in findings),
            code=first.code,
            remediation=first.remediation,
        )
        self.findings = findings


def require_owner_process(owner_pid: int | None) -> None:
    """The named owner process of a run must exist when the run starts."""
    if owner_pid is not None and not process_exists(owner_pid):
        raise InvalidInputError(
            f"--owner-pid {owner_pid} names no running process",
            code=OWNER_PID_NOT_FOUND,
            remediation="name the long-lived process that drives the run, such as the agent "
            "session, or omit the option",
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


RepairCheck = Callable[[Target], bool]


def _remediation(stuck: list[tuple[str, Target]]) -> str:
    return remedies({target.blocker.code for _, target in stuck if target.blocker is not None})


def _failed_by_verdict(target: Target) -> bool:
    """Whether the item's last Verify attempt was closed as failed by the verifier's verdict."""
    if not isinstance(target, ItemState) or target.stage != "verify":
        return False
    verifications = [attempt for attempt in target.attempts if attempt.stage == "verify"]
    return bool(verifications) and (verifications[-1].result, verifications[-1].reason) == (
        "failed",
        STAGE_FAILED,
    )


def _resume_blocked(
    state: PlanState, max_attempts: int, repair_admitted: RepairCheck
) -> tuple[list[str], list[str]]:
    """Unblock every blocked target that may continue; refuse if one cannot.

    An item whose last Verify attempt failed by verdict resumes at Apply in a
    new round, so that the findings are repaired before Verify runs again.
    Returns the resumed targets and the items returned to Apply.
    """
    approval = state.approval
    if approval is None:
        raise RuntimeError("blocked targets are resumed only under a current approval")
    targets: list[tuple[str, Target]] = [
        (item_id, item) for item_id, item in state.items.items() if item.status == "blocked"
    ]
    if state.final.status == "blocked":
        targets.append((FINAL_TARGET, state.final))
    stuck = [
        (name, target)
        for name, target in targets
        if not is_resumable(target, approval.digest, max_attempts) and not repair_admitted(target)
    ]
    if stuck:
        details = "; ".join(
            f"{name} at {target.blocker.stage}: [{target.blocker.code}] {target.blocker.message}"
            for name, target in stuck
            if target.blocker is not None
        )
        raise BlockedError(
            f"the plan is blocked and cannot continue under the current approval: {details}",
            code=RUN_BLOCKED,
            remediation=_remediation(stuck),
        )
    returned = []
    for name, target in targets:
        target.status = "running"
        target.blocker = None
        if isinstance(target, ItemState) and _failed_by_verdict(target):
            enter_apply(target)
            returned.append(name)
    return [name for name, _ in targets], returned


def _repair_check(workspace: Workspace, paths: RuntimePaths, state: PlanState) -> RepairCheck:
    """Whether the current configuration admits the repair a repair blocker refused.

    The files are those of the blocked attempt's evidence: the ``outside``
    findings of a failed verification, or the repairs an Apply attempt listed.
    """
    config = workspace.loaded.config

    def admitted(target: Target) -> bool:
        blocker = target.blocker
        if not isinstance(target, ItemState) or blocker is None:
            return False
        if blocker.code not in REPAIR_CODES:
            return False
        attempts = [attempt for attempt in target.attempts if attempt.stage == blocker.stage]
        evidence = attempts[-1].evidence if attempts else None
        if evidence is None:
            return False
        try:
            document = load_evidence(paths, evidence.path).document
        except SinsekvoError:
            return False
        if isinstance(document, VerificationEvidence):
            files = document.outside_files()
        elif isinstance(document, ImplementationEvidence):
            files = document.repaired_files()
        else:
            return False
        refusal = admit(state, files, config.execution.adaptive_repair, config.openspec.root)
        return bool(files) and refusal is None

    return admitted


# Repairs that may finish the bookkeeping of a completed or archived plan, or restore what
# Sinsekvo wrote into it.
_TERMINAL_REPAIRS = frozenset(
    {
        codes.EVENTS_MISSING,
        codes.CHECKBOX_MISSING,
        codes.STAGES_MISMATCH,
        codes.COMPLETION_RECORD_MISSING,
        codes.ARCHIVE_PENDING,
        codes.ARCHIVE_POLICY_PENDING,
    }
)


def _terminal_result(report: Report) -> StartResult:
    state = report.state
    archived = report.status == "archived" or (state is not None and state.status == "archived")
    return StartResult(
        plan_id=report.plan_id,
        status="archived" if archived else "completed",
        state_revision=None if state is None else state.state_revision,
        resumed=False,
        completed_at=state.completed_at if state is not None else report.completed_at,
        archive_path=report.archive_path if archived else None,
    )


def _is_terminal(observation: Observation) -> bool:
    state = observation.state
    return observation.plan_dir is None or (
        state is not None and state.status in ("completed", "archived")
    )


def _terminal(workspace: Workspace, observation: Observation, at: datetime) -> StartResult | None:
    """The existing result of a completed or archived plan, from its records alone.

    A lock is taken only when a crash left bookkeeping pending or a ``Stages``
    section differs from the records; nothing else is written, so no timestamp
    moves.
    """
    if not _is_terminal(observation):
        return None
    report = reconcile(observation, "light")
    if any(f.code in _TERMINAL_REPAIRS and f.action == "repair" for f in report.findings):
        plan_id = observation.plan_id
        acquired = acquire_or_take_over(
            workspace.layout, kind="command", plan_id=plan_id, command="run start", at=at
        )
        try:
            with plan_mutex(workspace.runtime(plan_id)):
                apply_repairs(
                    workspace, plan_id, acquired.record, at, archive_repair=archive_repair
                )
        finally:
            release(workspace.layout, acquired.record)
        report = reconcile(observe(workspace, plan_id), "light")
    return _terminal_result(report)


def start_run(
    workspace: Workspace,
    plan_id: str,
    *,
    approve_baseline: bool,
    start: Path,
    home: Path,
    at: datetime,
    owner_pid: int | None = None,
    take_over_lock: str | None = None,
    acknowledge_provenance: str | None = None,
) -> StartResult:
    """Start a run of an approved plan, or continue it; never reset anything.

    A completed or archived plan answers from its records before preflight.
    Otherwise the run lock is acquired (an abandoned one taken over), the plan
    reconciled and repaired, and only then the run recorded.
    """
    paths = workspace.runtime(plan_id)
    require_owner_process(owner_pid)
    observation = observe(workspace, plan_id)
    if observation.state_error is not None:
        raise observation.state_error
    terminal = _terminal(workspace, observation, at)
    if terminal is not None:
        return terminal
    report = run_doctor(start, home, purpose="execution")
    if report.blocking:
        raise PreflightFailedError(report.blocking)
    if observation.state is None and not observation.runtime_traces:
        raise never_approved(plan_id)
    credentials = new_run_credentials()
    acquired = acquire_or_take_over(
        workspace.layout,
        kind="run",
        plan_id=plan_id,
        command="run start",
        at=at,
        run_id=credentials.run_id,
        token=credentials.token,
        owner_pid=owner_pid,
        take_over_lock=take_over_lock,
    )
    lock = acquired.record
    try:
        with plan_mutex(paths):
            result = _start_locked(
                workspace, paths, lock, approve_baseline, acknowledge_provenance, at
            )
    except BaseException:
        # Releasing checks the lock ID, so a lock invalidation already removed stays removed.
        release(workspace.layout, lock)
        raise
    if result.run_id is None:
        release(workspace.layout, lock)
        return result
    replaced = acquired.replaced
    taken_over = (
        None
        if replaced is None
        else {
            "lockId": replaced.lock_id,
            "kind": replaced.kind,
            "planId": replaced.plan_id,
            "runId": replaced.run_id,
        }
    )
    return replace(result, run_token=credentials.token, lock_taken_over=taken_over)


def _acknowledged(
    state: PlanState, current: ProvenanceSnapshot, acknowledgement: str | None
) -> str | None:
    """The previous provenance digest when its change was acknowledged; refuse it otherwise."""
    if not state.runs:
        return None
    previous = snapshot_of(state.runs[-1])
    differences = snapshot_differences(previous, current)
    if not differences:
        return None
    digest = current.digest()
    given = (
        None
        if acknowledgement is None
        else DIGEST_PREFIX + acknowledgement.removeprefix(DIGEST_PREFIX)
    )
    if given != digest:
        raise BlockedError(
            "the routing, configuration or managed assets changed since run "
            f"{state.runs[-1].run_id}: "
            + "; ".join(differences)
            + f"; current provenance digest {digest}",
            code=codes.PROVENANCE_CHANGED,
            remediation=(
                f"review the change, then start again with `--acknowledge-provenance {digest}`; "
                "earlier provenance is never rewritten"
            ),
        )
    return previous.digest()


def _own_files_commit(workspace: Workspace, state: PlanState) -> str | None:
    """The message of a commit of Sinsekvo's own files, when the plan is committed."""
    approval = state.approval
    if approval is None or not plan_is_committed(workspace.loaded.config, state):
        return None
    try:
        stored = load_manifest(workspace.layout)
    except SinsekvoError:
        stored = None
    managed = [] if stored is None else [entry.path for entry in stored.manifest.assets]
    entries = all_uncommitted_changes(workspace.layout.root)
    return own_files_message(entries, state.plan_id, approval.plan_revision, managed)


def _interrupt_open_attempts(state: PlanState, stamp: str) -> list[str]:
    """Close every open attempt as ``interrupted``: it was requested under the old routing."""
    closed = []
    targets: list[tuple[str, ItemState | FinalState]] = list(state.items.items())
    targets.append((FINAL_TARGET, state.final))
    for name, target in targets:
        attempt = open_attempt(target.attempts)
        if attempt is not None:
            attempt.result = "interrupted"
            attempt.reason = codes.PROVENANCE_CHANGED
            attempt.finished_at = stamp
            closed.append(f"{name} {attempt.stage} {attempt.number}")
    return closed


def _start_locked(
    workspace: Workspace,
    paths: RuntimePaths,
    lock: LockRecord,
    approve_baseline: bool,
    acknowledgement: str | None,
    at: datetime,
) -> StartResult:
    outcome = apply_repairs(workspace, paths.plan_id, lock, at, archive_repair=archive_repair)
    state = load_for_update(paths)
    if state is None:
        if outcome.report.blocking:
            raise RepairBlockedError(outcome.report.blocking)
        raise never_approved(paths.plan_id)
    if state.status in ("completed", "archived"):
        return _terminal_result(reconcile(observe(workspace, paths.plan_id), "light"))
    valid = validate_with_state(workspace, paths.plan_id, state)
    if outcome.report.blocking:
        raise RepairBlockedError(outcome.report.blocking)
    if check_approval(state, valid.digest) != "matches":
        raise approval_mismatch(None, valid.digest.value)
    snapshot = current_snapshot(workspace.layout, workspace.loaded)
    acknowledged = _acknowledged(state, snapshot, acknowledgement)
    stamp = format_timestamp(at)
    baseline = (
        _baseline(workspace, paths.plan_id, approve_baseline, stamp)
        if state.baseline is None
        else None
    )
    resumed = _has_progress(state)
    resumed_targets, returned_to_apply = _resume_blocked(
        state,
        workspace.loaded.config.execution.max_attempts_per_stage,
        _repair_check(workspace, paths, state),
    )
    routing = current_routing(workspace.loaded)
    record = RunRecord(
        run_id=lock.run_id or "",
        started_at=stamp,
        ended_at=None,
        end_reason=None,
        config_digest=workspace.loaded.digest,
        routing=routing,
        assets_digest=snapshot.assets_digest,
        skill_versions=dict(snapshot.skill_versions),
        acknowledged_provenance=acknowledged,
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
                "assetsDigest": record.assets_digest,
                "skillVersions": dict(record.skill_versions),
                "provenanceDigest": snapshot.digest(),
                "acknowledgedProvenance": acknowledged,
                "baseline": baseline_json,
                "resumedTargets": resumed_targets,
                "returnedToApply": returned_to_apply,
            },
        ),
    )
    if acknowledged is not None:
        updated.last_transition.data["interruptedAttempts"] = _interrupt_open_attempts(
            updated, stamp
        )
    if baseline is not None:
        updated.baseline = baseline
    updated.run = record
    updated.runs.append(record.model_copy(deep=True))
    updated.status = "running"
    commit_message = _own_files_commit(workspace, updated)
    persist(paths, updated)
    current = updated.baseline
    interrupted = any(repair.code == codes.RUN_INTERRUPTED for repair in outcome.repairs)
    ended = state.runs[-1].run_id if interrupted and state.runs else None
    return StartResult(
        plan_id=paths.plan_id,
        status=updated.status,
        state_revision=updated.state_revision,
        resumed=resumed,
        run_id=record.run_id,
        config_digest=record.config_digest,
        provenance_digest=snapshot.digest(),
        acknowledged_provenance=acknowledged,
        routing=routing_json,
        skill_versions=dict(record.skill_versions),
        baseline=None if current is None else current.model_dump(mode="json", by_alias=True),
        auto_commit=plan_is_committed(workspace.loaded.config, updated),
        commit_message=commit_message,
        resumed_targets=resumed_targets,
        returned_to_apply=returned_to_apply,
        repairs=[repair.to_json() for repair in outcome.repairs],
        interrupted_run=ended,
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
        state = load_for_update(paths)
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

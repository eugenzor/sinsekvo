"""What comes next, and the exact context a stage worker receives for it.

Selection is deterministic and reads only the state and the validated plan:
completed items must be checked, then the first item in document order that
is not completed is the only candidate, and the final stage follows the last
item. Nothing here writes a file or calls a model.
"""

from dataclasses import dataclass, field, replace
from typing import Any, Literal

from sinsekvo.core.identifiers import validate_item_id
from sinsekvo.errors import InvalidInputError, LockConflictError
from sinsekvo.execution.approval import approval_mismatch, never_approved
from sinsekvo.execution.plan_access import (
    ValidPlan,
    Workspace,
    check_approval,
    validate_with_state,
)
from sinsekvo.execution.policy import next_attempt_number, open_attempt
from sinsekvo.execution.repair_policy import recorded_repairs, repairs_left
from sinsekvo.persistence.lock import LOCK_NOT_OWNER, require_run_lock
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    FinalState,
    ItemState,
    PlanState,
    Route,
    RunRecord,
    load_state,
)
from sinsekvo.plans.completion import ITEM_NOT_FOUND
from sinsekvo.plans.directory import PROPOSAL_FILE, REPORT_FILE, companion_problem, is_present
from sinsekvo.plans.models import PlanDocument
from sinsekvo.verification.fingerprint import compute_fingerprint

CHECKBOX_MISSING = "plan.checkbox_missing"
DEPENDENCY_INCOMPLETE = "dependency.incomplete"
TARGET_INVALID = "target.invalid"

Kind = Literal["stage", "blocked", "completed"]
TargetKind = Literal["item", "final"]


@dataclass(frozen=True)
class Disposition:
    """The one thing that comes next."""

    kind: Kind
    target: TargetKind | None = None
    item_id: str | None = None
    change_id: str | None = None
    stage: str | None = None
    attempt: int | None = None
    attempt_open: bool = False
    code: str | None = None
    message: str | None = None
    completed_at: str | None = None
    drift: list[dict[str, Any]] = field(default_factory=list)

    def addresses(self, item_id: str | None) -> bool:
        """Whether this is a stage disposition for the target ``item_id`` (``None``: final)."""
        target: TargetKind = "final" if item_id is None else "item"
        return self.kind == "stage" and self.target == target and self.item_id == item_id


def _attempt_of(record: ItemState | FinalState, stage: str) -> tuple[int, bool]:
    current = open_attempt(record.attempts, stage)
    if current is not None:
        return current.number, True
    return next_attempt_number(record.attempts, stage), False


def _blocked(
    target: TargetKind, item_id: str | None, stage: str, code: str, message: str
) -> Disposition:
    return Disposition("blocked", target, item_id, stage=stage, code=code, message=message)


def checkbox_drift(state: PlanState, document: PlanDocument) -> list[dict[str, Any]]:
    """Items whose box is checked although the state does not record them as completed."""
    return [
        {"itemId": item.id, "code": "plan.checkbox_without_completion"}
        for item in document.plan.items
        if item.checked and state.items[item.id].status != "completed"
    ]


def _select(state: PlanState, document: PlanDocument) -> Disposition:
    plan = document.plan
    if state.status == "completed":
        return Disposition("completed", completed_at=state.completed_at)
    for item in plan.items:
        record = state.items[item.id]
        if record.status == "completed" and not item.checked:
            return _blocked(
                "item",
                item.id,
                record.stage,
                CHECKBOX_MISSING,
                f"item `{item.id}` is completed but its box in plan.md is unchecked",
            )
    for item in plan.items:
        record = state.items[item.id]
        if record.status == "completed":
            continue
        if record.status == "blocked" and record.blocker is not None:
            return _blocked(
                "item", item.id, record.stage, record.blocker.code, record.blocker.message
            )
        missing = [
            dependency
            for dependency in item.depends_on
            if state.items[dependency].status != "completed"
        ]
        if missing:
            return _blocked(
                "item",
                item.id,
                record.stage,
                DEPENDENCY_INCOMPLETE,
                f"item `{item.id}` depends on items that are not completed: {', '.join(missing)}",
            )
        number, is_open = _attempt_of(record, record.stage)
        return Disposition(
            "stage", "item", item.id, record.change_id, record.stage, number, is_open
        )
    final = state.final
    if final.status == "blocked" and final.blocker is not None:
        return _blocked("final", None, final.stage, final.blocker.code, final.blocker.message)
    number, is_open = _attempt_of(final, final.stage)
    return Disposition("stage", "final", None, None, final.stage, number, is_open)


def select_next(state: PlanState, document: PlanDocument) -> Disposition:
    """The next disposition, with checkbox drift attached."""
    disposition = _select(state, document)
    return replace(disposition, drift=checkbox_drift(state, document))


def route_of(run: RunRecord, stage: str | None) -> Route | None:
    """The route the run's snapshot holds for ``stage``."""
    return next((route for name, route in run.routing.items() if name == stage), None)


def load_approved(workspace: Workspace, paths: RuntimePaths) -> tuple[PlanState, ValidPlan]:
    """The state and the valid plan, refusing with exit code 6 unless the approval matches."""
    state = load_state(paths)
    if state is None:
        raise never_approved(paths.plan_id)
    valid = validate_with_state(workspace, paths.plan_id, state)
    if check_approval(state, valid.digest) != "matches":
        approved = state.approval.digest if state.approval is not None else None
        raise approval_mismatch(approved, valid.digest.value)
    return state, valid


def next_disposition(workspace: Workspace, plan_id: str, run_id: str) -> dict[str, Any]:
    """``run next``: read-only; the run must hold the lock and the approval must match."""
    paths = workspace.runtime(plan_id)
    require_run_lock(workspace.layout, plan_id=plan_id, run_id=run_id)
    recorded = load_state(paths)
    if recorded is not None and recorded.status == "archived":
        return _archived_disposition(recorded, run_id)
    state, valid = load_approved(workspace, paths)
    if state.run is None or state.run.run_id != run_id:
        raise LockConflictError(
            f"the state of plan `{plan_id}` does not record run {run_id} as active",
            code=LOCK_NOT_OWNER,
        )
    disposition = select_next(state, valid.document)
    route = route_of(state.run, disposition.stage) if disposition.kind == "stage" else None
    return {
        "planId": plan_id,
        "disposition": disposition.kind,
        "target": disposition.target,
        "itemId": disposition.item_id,
        "changeId": disposition.change_id,
        "stage": disposition.stage,
        "attempt": disposition.attempt,
        "attemptOpen": disposition.attempt_open,
        "worker": None if route is None else route.worker,
        "model": None if route is None else route.model,
        "effort": None if route is None else route.effort,
        "code": disposition.code,
        "message": disposition.message,
        "completedAt": disposition.completed_at,
        "archivePath": None,
        "drift": disposition.drift,
        "stateRevision": state.state_revision,
    }


def _archived_disposition(state: PlanState, run_id: str) -> dict[str, Any]:
    """An archived plan is completed; its directory has moved, so the plan is not read."""
    if state.run is None or state.run.run_id != run_id:
        raise LockConflictError(
            f"the state of plan `{state.plan_id}` does not record run {run_id} as active",
            code=LOCK_NOT_OWNER,
        )
    return {
        "planId": state.plan_id,
        "disposition": "completed",
        "target": None,
        "itemId": None,
        "changeId": None,
        "stage": None,
        "attempt": None,
        "attemptOpen": False,
        "worker": None,
        "model": None,
        "effort": None,
        "code": None,
        "message": None,
        "completedAt": state.completed_at,
        "archivePath": None if state.archive is None else state.archive.path,
        "drift": [],
        "stateRevision": state.state_revision,
    }


def require_one_target(item_id: str | None, final: bool) -> None:
    """Exactly one of a safe item ID and ``--final`` addresses a target."""
    if (item_id is None) == (not final):
        raise InvalidInputError(
            "name exactly one target: an item ID or --final", code=TARGET_INVALID
        )
    if item_id is not None:
        validate_item_id(item_id)


def require_item(valid: ValidPlan, item_id: str | None) -> None:
    if item_id is not None and valid.document.plan.item(item_id) is None:
        raise InvalidInputError(
            f"plan `{valid.document.plan.plan_id}` has no item `{item_id}`", code=ITEM_NOT_FOUND
        )


def _proposal_path(workspace: Workspace, plan_id: str) -> str | None:
    directory = workspace.layout.plans_dir / plan_id
    if not is_present(directory / PROPOSAL_FILE) or companion_problem(directory, PROPOSAL_FILE):
        return None
    return workspace.layout.relative(directory / PROPOSAL_FILE)


def _verification_path(record: ItemState) -> str | None:
    return None if record.verification is None else record.verification.evidence.path


def _failed_verification(record: ItemState) -> str | None:
    if record.stage != "apply":
        return None
    verifications = [attempt for attempt in record.attempts if attempt.stage == "verify"]
    last = verifications[-1] if verifications else None
    if last is None or last.result != "failed" or last.evidence is None:
        return None
    return last.evidence.path


def _adaptive_repair(workspace: Workspace, state: PlanState, item_id: str) -> dict[str, Any]:
    """The repair policy the workers of an item follow, and the item's recorded repairs."""
    settings = workspace.loaded.config.execution.adaptive_repair
    return {
        "paths": list(settings.paths),
        "remaining": repairs_left(state, settings),
        "recorded": [
            {"attempt": repair.attempt, "files": list(repair.files)}
            for repair in recorded_repairs(state, item_id)
        ],
    }


def is_amended(state: PlanState, item_id: str) -> bool:
    """Named as amended by an approval recorded after the item's last passed Propose.

    The anchor is the last recorded approval whose digest is the one the last
    passed Propose attempt ran under; every approval behind it counts, so a
    later approval that changes other items does not end the amendment. Without
    such an approval every recorded approval counts. An item amended before its
    first Propose passed has no change to bring in line and is never amended.
    """
    proposed = [
        attempt.approval_digest
        for attempt in state.items[item_id].attempts
        if attempt.stage == "propose" and attempt.result == "passed"
    ]
    if not proposed:
        return False
    anchor = proposed[-1]
    later = state.approvals
    for index in range(len(state.approvals) - 1, -1, -1):
        if state.approvals[index].digest == anchor:
            later = state.approvals[index + 1 :]
            break
    return any(item_id in approval.amended_items for approval in later)


def stage_context(
    workspace: Workspace, plan_id: str, item_id: str | None, *, final: bool
) -> dict[str, Any]:
    """``run context``: read-only, without lock; the approval must match."""
    require_one_target(item_id, final)
    paths = workspace.runtime(plan_id)
    state, valid = load_approved(workspace, paths)
    require_item(valid, item_id)
    target_id = item_id
    plan = valid.document.plan
    record: ItemState | FinalState = state.final if target_id is None else state.items[target_id]
    stage = record.stage
    attempt: int | None = None
    if stage != "done":
        attempt, _ = _attempt_of(record, stage)
    item = None if target_id is None else plan.item(target_id)
    change_id = None if item is None else item.change_id
    checks = workspace.loaded.config.verification
    fingerprint = None
    if stage == "verify":
        change_dir = None
        if change_id is not None:
            candidate = workspace.openspec_dir / "changes" / change_id
            change_dir = candidate if candidate.is_dir() else None
        fingerprint = compute_fingerprint(
            workspace.layout.root, workspace.openspec_dir, change_dir
        ).model_dump(mode="json", by_alias=True)
    approval = state.approval
    plan_directory = workspace.layout.plans_dir / plan_id
    return {
        "planId": plan_id,
        "target": "final" if target_id is None else "item",
        "itemId": target_id,
        "title": None if item is None else item.title,
        "changeId": change_id,
        "dependsOn": [] if item is None else list(item.depends_on),
        "stage": stage,
        "attempt": attempt,
        "planPath": workspace.layout.relative(plan_directory / "plan.md"),
        "prompt": None if item is None else item.prompt,
        "criteria": list(plan.criteria if item is None else item.criteria),
        "initiative": {
            "title": plan.title,
            "goal": plan.goal,
            "criteria": list(plan.criteria),
            "revision": plan.revision,
            "approvedDigest": None if approval is None else approval.digest,
            "proposalPath": _proposal_path(workspace, plan_id),
        },
        "priorOutcomes": [
            {
                "itemId": prior.id,
                "title": prior.title,
                "changeId": prior.change_id,
                "archivePath": state.items[prior.id].archive_path,
                "verificationEvidence": _verification_path(state.items[prior.id]),
            }
            for prior in plan.items
            if state.items[prior.id].status == "completed"
        ],
        "checks": [
            list(check) for check in (checks.final_checks if item is None else checks.item_checks)
        ],
        "evidencePath": (
            None
            if attempt is None
            else paths.relative(paths.evidence_path(target_id, stage, attempt))
        ),
        "fingerprint": fingerprint,
        "failedVerification": (
            None if isinstance(record, FinalState) else _failed_verification(record)
        ),
        "reportPath": (
            workspace.layout.relative(plan_directory / REPORT_FILE) if item is None else None
        ),
        "adaptiveRepair": (
            None if target_id is None else _adaptive_repair(workspace, state, target_id)
        ),
        "amended": target_id is not None and is_amended(state, target_id),
    }

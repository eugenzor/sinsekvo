"""Plan approval: recording it, keeping its history, and invalidating it.

An approval binds to the digest of the plan, not to its revision number.
Completed items are immutable, started items keep their change ID, and the
declared revision never decreases. Invalidation is one function, used by
every command that finds the approved content changed.

A started, unfinished item whose definition differs from the one recorded at
its first attempt is amended: the approval names it, and an amended item at
Apply, Verify or Archive returns to Propose, so that its OpenSpec change is
brought in line with the new definition before implementation continues.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NoReturn

from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.fields import is_sha256_hex
from sinsekvo.core.hashing import DIGEST_PREFIX, sha256_digest
from sinsekvo.errors import ApprovalMismatchError, BlockedError, InvalidInputError
from sinsekvo.execution.plan_access import Workspace, validate_with_state
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.lock import LockRecord, command_lock, release
from sinsekvo.persistence.runtime import RuntimePaths, require_runtime_directory
from sinsekvo.persistence.state import (
    STATE_SCHEMA_VERSION,
    Approval,
    FinalState,
    ItemState,
    PlanState,
    PlanStatus,
    end_active_run,
    load_for_update,
    next_state,
    persist,
)
from sinsekvo.plans.digest import ApprovalDigest
from sinsekvo.plans.models import Plan, PlanItem
from sinsekvo.reconcile.findings import STATE_MISSING

APPROVAL_DIGEST_INVALID = "approval.digest_invalid"
APPROVAL_DIGEST_MISMATCH = "approval.digest_mismatch"
APPROVAL_MISSING = "approval.missing"
COMPLETED_ITEM_CHANGED = "approval.completed_item_changed"
STARTED_ITEM_CHANGED = "approval.started_item_changed"
REVISION_REGRESSED = "approval.revision_regressed"
APPROVAL_NOTE_INVALID = "approval.note_invalid"
PLAN_AMENDED = "plan.amended"
NOTE_LIMIT = 500
ITEM_BEFORE_STARTED = "approval.item_before_started"
PLAN_COMPLETED = "plan.completed"
PLAN_ARCHIVED = "plan.archived"
RUN_INTERRUPTED = "run.interrupted"

_DEFINITION_HEADER = b"sinsekvo item definition v1\n"


def normalize_digest_argument(value: str) -> str:
    """``sha256:<hex>`` or the 64 hexadecimal digits alone, in lowercase, as ``sha256:<hex>``."""
    digits = value.removeprefix(DIGEST_PREFIX)
    if not is_sha256_hex(digits):
        raise InvalidInputError(
            f"--digest {value!r} is not a SHA-256 digest",
            code=APPROVAL_DIGEST_INVALID,
            remediation="pass the digest that `sinsekvo plan validate` reports",
        )
    return DIGEST_PREFIX + digits


def validate_note(note: str | None) -> str | None:
    """One line of at most 500 characters that is not blank."""
    if note is None:
        return None
    if not note.strip() or len(note) > NOTE_LIMIT or any(c in note for c in "\r\n\0"):
        raise InvalidInputError(
            f"--note must be one non-blank line of at most {NOTE_LIMIT} characters",
            code=APPROVAL_NOTE_INVALID,
            remediation="state the reason for the approval in one line",
        )
    return note


def item_definition_digest(item: PlanItem) -> str:
    """The digest of what makes up an item's identity and definition, version 1."""
    definition = {
        "id": item.id,
        "title": item.title,
        "changeId": item.change_id,
        "dependsOn": list(item.depends_on),
        "criteria": list(item.criteria),
        "prompt": item.prompt,
    }
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256_digest(_DEFINITION_HEADER + canonical.encode("utf-8"))


def pending_item(change_id: str) -> ItemState:
    return ItemState(
        status="pending",
        stage="explore",
        change_id=change_id,
        change_owned=False,
        attempts=[],
        checkpoints={},
        verification=None,
        blocker=None,
        archive_path=None,
        completed_at=None,
        definition_digest=None,
    )


def approval_mismatch(approved: str | None, current: str) -> ApprovalMismatchError:
    if approved is None:
        return ApprovalMismatchError(
            f"the plan has no current approval; its digest is {current}",
            code=APPROVAL_MISSING,
            remediation=f"review the plan, then approve it with `--digest {current}`",
        )
    return ApprovalMismatchError(
        f"the plan no longer matches its approval: approved {approved}, current {current}",
        code=APPROVAL_DIGEST_MISMATCH,
        remediation=f"review the edit, then approve it with `--digest {current}`",
    )


def never_approved(plan_id: str) -> ApprovalMismatchError:
    return ApprovalMismatchError(
        f"plan `{plan_id}` has never been approved",
        code=APPROVAL_MISSING,
        remediation=f"review the plan, then approve it with `sinsekvo plan approve {plan_id}`",
    )


@dataclass(frozen=True)
class ApproveResult:
    plan_id: str
    changed: bool
    approval: Approval
    status: PlanStatus
    state_revision: int

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "changed": self.changed,
            "approval": self.approval.model_dump(mode="json", by_alias=True),
            "status": self.status,
            "stateRevision": self.state_revision,
        }

    def to_text(self) -> str:
        if not self.changed:
            return (
                f"Plan {self.plan_id} revision {self.approval.plan_revision} is already approved "
                f"({self.approval.digest})"
            )
        text = (
            f"Approved plan {self.plan_id} revision {self.approval.plan_revision} "
            f"({self.approval.digest}); status {self.status}"
        )
        if self.approval.amended_items:
            text += "; amended items: " + ", ".join(self.approval.amended_items)
        return text


def _check_immutable(state: PlanState, plan: Plan) -> None:
    for item_id, record in state.items.items():
        item = plan.item(item_id)
        if record.status == "completed" and (
            item is None or item_definition_digest(item) != record.definition_digest
        ):
            raise InvalidInputError(
                f"completed item `{item_id}` was removed or changed; completed items are immutable",
                code=COMPLETED_ITEM_CHANGED,
                remediation="restore the completed item and add corrective work as new items",
            )
        if record.attempts and (item is None or item.change_id != record.change_id):
            raise InvalidInputError(
                f"item `{item_id}` has started with change `{record.change_id}`; it cannot be "
                "removed or given another change ID",
                code=STARTED_ITEM_CHANGED,
                remediation="restore the item's change ID and add other work as new items",
            )


def _check_order(state: PlanState, plan: Plan) -> None:
    """New items come after every started item, so started work stays the first open item."""
    started = [
        index
        for index, item in enumerate(plan.items)
        if item.id in state.items
        and (state.items[item.id].attempts or state.items[item.id].status == "completed")
    ]
    if not started:
        return
    last_started = max(started)
    early = [item.id for item in plan.items[:last_started] if item.id not in state.items]
    if early:
        raise InvalidInputError(
            f"new items {', '.join(early)} come before item `{plan.items[last_started].id}`, "
            "which has already started; only one item runs at a time",
            code=ITEM_BEFORE_STARTED,
            remediation="place new items after every started or completed item",
        )


def _check_revision(state: PlanState, plan: Plan) -> None:
    if state.approvals and plan.revision < state.approvals[-1].plan_revision:
        raise InvalidInputError(
            f"the plan declares revision {plan.revision}, lower than the approved revision "
            f"{state.approvals[-1].plan_revision}",
            code=REVISION_REGRESSED,
            remediation="a plan revision only increases; restore or raise the revision",
        )


def _synchronized_items(state: PlanState, plan: Plan) -> tuple[dict[str, ItemState], list[str]]:
    """Item records in plan order: new items pending, unstarted removed items dropped."""
    items: dict[str, ItemState] = {}
    for item in plan.items:
        record = state.items.get(item.id)
        if record is None:
            items[item.id] = pending_item(item.change_id)
            continue
        if not record.attempts and record.status != "completed":
            record.change_id = item.change_id
        items[item.id] = record
    removed = [item_id for item_id in state.items if item_id not in items]
    return items, removed


def _amend(record: ItemState, digest: str, stamp: str) -> bool:
    """Record a changed definition of a started item; ``True`` when it was amended.

    An item started before definitions were recorded gets the current one and
    is not treated as amended. An amended item at Apply, Verify or Archive
    returns to Propose, running, without a blocker or a verification; its open
    attempt is closed as ``interrupted``. Attempts and checkpoints are kept.
    """
    recorded = record.definition_digest
    record.definition_digest = digest
    if recorded is None or recorded == digest:
        return False
    if record.stage in ("apply", "verify", "archive"):
        for attempt in record.attempts:
            if attempt.result == "open":
                attempt.result = "interrupted"
                attempt.reason = PLAN_AMENDED
                attempt.finished_at = stamp
        record.stage = "propose"
        record.status = "running"
        record.blocker = None
        record.verification = None
    return True


def _new_state(paths: RuntimePaths, plan: Plan, approval: Approval, at: datetime) -> PlanState:
    stamp = format_timestamp(at)
    transition = new_transition(
        "plan.approved",
        at,
        run_id=None,
        item_id=None,
        data={
            "previousDigest": None,
            "digest": approval.digest,
            "planRevision": approval.plan_revision,
            "itemsAdded": [item.id for item in plan.items],
            "itemsRemoved": [],
            "note": approval.note,
            "amendedItems": [],
        },
    )
    return PlanState(
        schema_version=STATE_SCHEMA_VERSION,
        plan_id=paths.plan_id,
        state_revision=1,
        last_transition=transition,
        status="approved",
        created_at=stamp,
        updated_at=stamp,
        completed_at=None,
        approval=approval,
        approvals=[approval],
        baseline=None,
        run=None,
        runs=[],
        items={item.id: pending_item(item.change_id) for item in plan.items},
        final=FinalState(
            status="pending", stage="verify", attempts=[], checkpoints={}, blocker=None
        ),
        archive=None,
    )


def approve_plan(
    workspace: Workspace,
    plan_id: str,
    digest_argument: str,
    at: datetime,
    note: str | None = None,
) -> ApproveResult:
    """Record the approval of the plan's current content under a command lock."""
    expected = normalize_digest_argument(digest_argument)
    note = validate_note(note)
    paths = workspace.runtime(plan_id)
    require_runtime_directory(workspace.layout)
    with command_lock(workspace.layout, plan_id=plan_id, command="plan approve", at=at):
        state = load_for_update(paths)
        if state is None and paths.has_records():
            raise BlockedError(
                f"{paths.relative(paths.state)} is missing while "
                f"{paths.relative(paths.directory)}/ holds events, evidence or intents; "
                "a new approval would start over that record",
                code=STATE_MISSING,
                remediation=f"run `sinsekvo run recover {plan_id}`",
            )
        if state is not None and state.status == "archived":
            raise BlockedError(
                f"plan `{plan_id}` was archived"
                + ("" if state.archive is None else f" to {state.archive.path}")
                + "; an archived plan is final",
                code=PLAN_ARCHIVED,
                remediation="start a new initiative under another plan ID",
            )
        if state is not None and state.status == "completed":
            raise BlockedError(
                f"plan `{plan_id}` was completed at {state.completed_at}; it is final",
                code=PLAN_COMPLETED,
            )
        if state is not None and state.run is not None:
            raise BlockedError(
                f"run {state.run.run_id} of plan `{plan_id}` is recorded as active, but no lock "
                "holds it; the interrupted run must be resolved first",
                code=RUN_INTERRUPTED,
                remediation=f"run `sinsekvo run recover {plan_id}` or invoke Apply again",
            )
        valid = validate_with_state(workspace, plan_id, state)
        if valid.digest.value != expected:
            raise ApprovalMismatchError(
                f"--digest {expected} differs from the plan's current digest {valid.digest.value}",
                code=APPROVAL_DIGEST_MISMATCH,
                remediation="review the plan and approve the digest `plan validate` reports",
            )
        plan = valid.document.plan
        if state is not None:
            _check_immutable(state, plan)
            _check_order(state, plan)
            _check_revision(state, plan)
            if state.approval is not None and state.approval.digest == expected:
                return ApproveResult(
                    plan_id, False, state.approval, state.status, state.state_revision
                )
        approval = Approval(
            plan_revision=plan.revision,
            digest=valid.digest.value,
            algorithm="sha256",
            digest_version=valid.digest.version,
            approved_at=format_timestamp(at),
            note=note,
        )
        if state is None:
            paths.directory.mkdir(exist_ok=True)
            paths.evidence_dir.mkdir(exist_ok=True)
            paths.intents_dir.mkdir(exist_ok=True)
            # The mutex file exists from the start, so taking it never writes anything.
            paths.mutex.touch()
            updated = _new_state(paths, plan, approval, at)
        else:
            updated = _approved_again(state, plan, approval, at)
        persist(paths, updated)
        recorded = updated.approval if updated.approval is not None else approval
        return ApproveResult(plan_id, True, recorded, updated.status, updated.state_revision)


def _approved_again(state: PlanState, plan: Plan, approval: Approval, at: datetime) -> PlanState:
    previous = state.approval.digest if state.approval is not None else state.approvals[-1].digest
    known = set(state.items)
    updated = next_state(state, new_transition("plan.approved", at, run_id=None, item_id=None))
    items, removed = _synchronized_items(updated, plan)
    stamp = updated.last_transition.at
    amended = [
        item.id
        for item in plan.items
        if items[item.id].attempts
        and items[item.id].status != "completed"
        and _amend(items[item.id], item_definition_digest(item), stamp)
    ]
    approval = approval.model_copy(update={"amended_items": amended})
    updated.items = items
    updated.approval = approval
    updated.approvals.append(approval)
    updated.status = "approved"
    updated.last_transition.data = {
        "previousDigest": previous,
        "digest": approval.digest,
        "planRevision": approval.plan_revision,
        "itemsAdded": [item_id for item_id in items if item_id not in known],
        "itemsRemoved": removed,
        "note": approval.note,
        "amendedItems": amended,
    }
    return updated


def invalidate(
    paths: RuntimePaths,
    state: PlanState,
    current: ApprovalDigest,
    at: datetime,
    lock: LockRecord | None,
) -> NoReturn:
    """Return the plan to ``proposed``, end its run, remove the run lock and fail with exit 6.

    Item progress and attempts are kept; only the approval is cleared, and
    the approval history keeps every earlier entry.
    """
    approved = state.approval.digest if state.approval is not None else None
    run_id = state.run.run_id if state.run is not None else lock.run_id if lock else None
    updated = next_state(
        state,
        new_transition(
            "approval.invalidated",
            at,
            run_id=run_id,
            item_id=None,
            data={"approvedDigest": approved, "currentDigest": current.value},
        ),
    )
    updated.approval = None
    updated.status = "proposed"
    end_active_run(updated, updated.last_transition.at, "approval-invalidated")
    persist(paths, updated)
    if lock is not None:
        release(paths.layout, lock)
    raise approval_mismatch(approved, current.value)

"""``run transition``: the only way an item's or the final stage's progress changes.

Order of checks: ownership, the expected revision, the plan and its approval,
the target and the edge, the evidence; only then the stage logic. A gate
failure is persisted first and then reported with exit code 3, so the error
names the gate while the state already records the failed attempt.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, NoReturn

from sinsekvo.core.clock import format_timestamp
from sinsekvo.errors import BlockedError, InvalidInputError, LockConflictError
from sinsekvo.execution import gates
from sinsekvo.execution.approval import approval_mismatch, invalidate, item_definition_digest
from sinsekvo.execution.bookkeeping import (
    accept_plan,
    close_attempt,
    complete_item,
    return_to_apply,
    return_to_verify,
)
from sinsekvo.execution.commits import (
    announcement,
    final_message,
    item_message,
    plan_is_committed,
)
from sinsekvo.execution.completion import (
    ArchiveOutcome,
    archive_exit,
    archive_preconditions,
    report_problem,
)
from sinsekvo.execution.dispatch import require_item, require_one_target, route_of, select_next
from sinsekvo.execution.gates import GateFailure
from sinsekvo.execution.plan_access import ValidPlan, Workspace, check_approval, validate_with_state
from sinsekvo.execution.plan_archive import archive_plan
from sinsekvo.execution.policy import (
    ATTEMPTS_EXHAUSTED,
    STAGE_BLOCKED,
    STAGE_FAILED,
    Target,
    block,
    enter_apply,
    exhausted_message,
    has_budget,
    next_attempt_number,
    open_attempt,
)
from sinsekvo.execution.provenance import PROVENANCE_MISMATCH, mismatches, observed
from sinsekvo.execution.repair_policy import Refusal, admit
from sinsekvo.execution.usage import collect_usage
from sinsekvo.openspec.inspect import find_archives
from sinsekvo.persistence.events import TransitionType, new_transition
from sinsekvo.persistence.intents import read_intent, stage_intent_name, write_intent
from sinsekvo.persistence.lock import LOCK_NOT_OWNER, LockRecord, state_mutex, verify_run_owner
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Attempt,
    AttemptResult,
    Blocker,
    Checkpoint,
    ItemState,
    PlanState,
    Provenance,
    StageName,
    Usage,
    Verification,
    load_for_update,
    load_state,
    next_state,
    persist,
)
from sinsekvo.plans.models import PlanItem
from sinsekvo.verification.evidence import (
    AcceptedEvidence,
    ImplementationEvidence,
    VerificationEvidence,
    current_digest,
    load_evidence,
    require_match,
)
from sinsekvo.verification.fingerprint import compute_fingerprint, differing_parts

TRANSITION_INVALID = "transition.invalid"
STALE_REVISION = "state.stale_revision"
CONFIG_CHANGED = "config.changed_during_run"
VERIFICATION_STALE = "verification.stale"
EVIDENCE_INVALID = "evidence.invalid"
VERIFY_TASKS_OPEN = "verify.tasks_open"

Outcome = Literal["started", "passed", "failed", "blocked"]

_NEXT_STAGE: dict[str, Literal["propose", "apply", "verify", "archive", "done"]] = {
    "explore": "propose",
    "propose": "apply",
    "apply": "verify",
    "verify": "archive",
    "archive": "done",
}
_INTENT_STAGES: dict[str, Literal["create-change", "implement-change", "archive-change"]] = {
    "propose": "create-change",
    "apply": "implement-change",
    "archive": "archive-change",
}


@dataclass(frozen=True)
class TransitionRequest:
    plan_id: str
    item_id: str | None
    final: bool
    run_id: str
    run_token: str
    expected_revision: int
    stage: StageName
    outcome: Outcome
    evidence: str | None = None
    observed_model: str | None = None
    observed_effort: str | None = None
    # The workers whose usage is recorded with the attempt the transition closes.
    worker_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransitionResult:
    plan_id: str
    item_id: str | None
    stage: str
    outcome: str
    attempt: int | None
    status: str
    current_stage: str
    plan_status: str
    state_revision: int
    # The message of the commit the agent now makes: the transition completed an
    # item or the plan, and the plan is committed.
    commit_message: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "target": "final" if self.item_id is None else "item",
            "itemId": self.item_id,
            "stage": self.stage,
            "outcome": self.outcome,
            "attempt": self.attempt,
            "status": self.status,
            "currentStage": self.current_stage,
            "planStatus": self.plan_status,
            "stateRevision": self.state_revision,
            "commit": announcement(self.commit_message),
        }

    def to_text(self) -> str:
        target = "final stage" if self.item_id is None else f"item {self.item_id}"
        commit = "" if self.commit_message is None else f"; commit: {self.commit_message}"
        return (
            f"{target}: {self.stage} {self.outcome}; now {self.status} at {self.current_stage} "
            f"(state revision {self.state_revision}){commit}"
        )


def _invalid(message: str) -> InvalidInputError:
    return InvalidInputError(message, code=TRANSITION_INVALID)


@dataclass
class _Step:
    """Everything one transition works with."""

    workspace: Workspace
    paths: RuntimePaths
    lock: LockRecord
    request: TransitionRequest
    state: PlanState
    valid: ValidPlan
    item: PlanItem | None
    at: datetime
    # The files outside the item that the closing Apply attempt repaired, once admitted.
    repaired: list[str] = field(default_factory=list)
    # The usage of the closing attempt's workers, once collected; ``None`` when unknown.
    usage: Usage | None = None

    @property
    def stamp(self) -> str:
        return format_timestamp(self.at)

    @property
    def approval_digest(self) -> str:
        approval = self.state.approval
        if approval is None:
            raise RuntimeError("transitions run only under a current approval")
        return approval.digest

    @property
    def max_attempts(self) -> int:
        return self.workspace.loaded.config.execution.max_attempts_per_stage

    def admit_repair(self, files: list[str]) -> Refusal | None:
        """Ask the repair policy of the current configuration about ``files``."""
        config = self.workspace.loaded.config
        return admit(self.state, files, config.execution.adaptive_repair, config.openspec.root)

    def target_of(self, state: PlanState) -> Target:
        return state.final if self.item is None else state.items[self.item.id]

    @property
    def target(self) -> Target:
        return self.target_of(self.state)

    @property
    def change_id(self) -> str | None:
        return None if self.item is None else self.item.change_id

    def transitioned(self, kind: TransitionType, data: dict[str, Any]) -> PlanState:
        return next_state(
            self.state,
            new_transition(
                kind,
                self.at,
                run_id=self.request.run_id,
                item_id=None if self.item is None else self.item.id,
                data={
                    "target": "final" if self.item is None else "item",
                    "stage": self.request.stage,
                    **data,
                },
            ),
        )

    def blocker(self, code: str, message: str) -> Blocker:
        return Blocker(
            stage=self.request.stage,
            code=code,
            message=message,
            at=self.stamp,
            approval_digest=self.approval_digest,
        )

    def commit_message(self, message: str) -> str | None:
        """``message`` when the progress of this plan is committed."""
        committed = plan_is_committed(self.workspace.loaded.config, self.state)
        return message if committed else None

    def result(
        self, updated: PlanState, attempt: int | None, commit_message: str | None = None
    ) -> TransitionResult:
        target = self.target_of(updated)
        return TransitionResult(
            plan_id=self.request.plan_id,
            item_id=None if self.item is None else self.item.id,
            stage=self.request.stage,
            outcome=self.request.outcome,
            attempt=attempt,
            status=target.status,
            current_stage=target.stage,
            plan_status=updated.status,
            state_revision=updated.state_revision,
            commit_message=commit_message,
        )


def run_transition(
    workspace: Workspace,
    request: TransitionRequest,
    at: datetime,
    *,
    home: Path | None = None,
    notify: Callable[[str], None] | None = None,
) -> TransitionResult:
    """Apply one requested transition under the state mutex.

    ``home`` is where the usage of the named workers is looked for, and
    ``notify`` receives the one diagnostic of a usage that is unknown.
    """
    require_one_target(request.item_id, request.final)
    paths = workspace.runtime(request.plan_id)
    verify_run_owner(
        workspace.layout, plan_id=request.plan_id, run_id=request.run_id, token=request.run_token
    )
    with state_mutex(paths.mutex):
        lock = verify_run_owner(
            workspace.layout,
            plan_id=request.plan_id,
            run_id=request.run_id,
            token=request.run_token,
        )
        step = _prepare(workspace, paths, lock, request, at)
        if request.outcome == "started":
            return _start(step)
        return _close(step, home, notify or _ignore)


def _ignore(_: str) -> None:
    return None


def _prepare(
    workspace: Workspace,
    paths: RuntimePaths,
    lock: LockRecord,
    request: TransitionRequest,
    at: datetime,
) -> _Step:
    state = load_for_update(paths)
    if state is None or state.run is None or state.run.run_id != request.run_id:
        raise LockConflictError(
            f"the state of plan `{request.plan_id}` does not record run {request.run_id} as active",
            code=LOCK_NOT_OWNER,
        )
    if request.expected_revision != state.state_revision:
        raise LockConflictError(
            f"expected state revision {request.expected_revision}, but the state is at "
            f"revision {state.state_revision}",
            code=STALE_REVISION,
            remediation="read the current revision with `sinsekvo run next` and retry",
        )
    if state.status in ("completed", "archived"):
        raise _invalid(
            f"plan `{request.plan_id}` is {state.status}; no further transition is possible"
        )
    valid = validate_with_state(workspace, request.plan_id, state)
    approval = check_approval(state, valid.digest)
    if approval == "missing":
        raise approval_mismatch(None, valid.digest.value)
    if approval == "differs":
        invalidate(paths, state, valid.digest, at, lock)
    require_item(valid, request.item_id)
    item = None if request.item_id is None else valid.document.plan.item(request.item_id)
    if item is None and request.stage != "verify":
        raise _invalid("the final stage has only the stage `verify`")
    return _Step(workspace, paths, lock, request, state, valid, item, at)


def _requested_provenance(step: _Step) -> Provenance:
    run = step.state.run
    if run is None:
        raise RuntimeError("transitions run only within an active run")
    route = route_of(run, step.request.stage)
    if route is None:
        raise RuntimeError(f"the routing snapshot has no stage {step.request.stage!r}")
    return Provenance(
        worker=route.worker,
        requested_model=route.model,
        requested_effort=route.effort,
        observed_model=None,
        observed_effort=None,
        config_digest=run.config_digest,
    )


def _fail_and_persist(step: _Step, updated: PlanState, failure: GateFailure) -> NoReturn:
    persist(step.paths, updated)
    raise BlockedError(failure.message, code=failure.code)


def _block_on_entry(step: _Step, failure: GateFailure) -> NoReturn:
    """An entry gate failed: block the target at its stage without opening an attempt."""
    updated = step.transitioned(
        "stage.blocked", {"outcome": "started", "reason": failure.code, "status": "blocked"}
    )
    block(step.target_of(updated), step.blocker(failure.code, failure.message))
    updated.status = "blocked"
    _fail_and_persist(step, updated, failure)


def _require_fresh_verification(step: _Step, record: ItemState) -> None:
    """Archive starts only from the current passed verification with unchanged inputs."""
    verification = record.verification
    reasons: list[str] = []
    if verification is None:
        reasons.append("no passed verification is recorded")
    else:
        verified_under = next(
            (
                attempt.approval_digest
                for attempt in record.attempts
                if attempt.stage == "verify" and attempt.number == verification.attempt
            ),
            None,
        )
        if verified_under != step.approval_digest:
            reasons.append("it was made under an earlier approval of the plan")
        if current_digest(step.paths, verification.evidence) != verification.evidence.digest:
            reasons.append(f"evidence {verification.evidence.path} changed or disappeared")
        change_dir = step.workspace.openspec_dir / "changes" / record.change_id
        current = compute_fingerprint(
            step.workspace.layout.root, step.workspace.openspec_dir, change_dir
        )
        reasons += [
            f"{part} changed" for part in differing_parts(verification.fingerprint, current)
        ]
    if not reasons:
        return
    message = "the verification is stale: " + "; ".join(reasons)
    return_to_verify(
        step.paths,
        step.state,
        _item_id(step),
        step.at,
        {"outcome": "started", "reason": VERIFICATION_STALE},
    )
    raise BlockedError(
        message,
        code=VERIFICATION_STALE,
        remediation="run Verify again; Archive needs a fresh passed verification",
    )


def _item_id(step: _Step) -> str:
    if step.item is None:
        raise RuntimeError("the final stage has no item record")
    return step.item.id


def _check_start_edge(step: _Step) -> None:
    target = step.target
    stage = step.request.stage
    if target.status == "completed":
        raise _invalid("the target is already completed")
    if target.status == "blocked":
        raise _invalid("the target is blocked; `sinsekvo run start` resumes it when allowed")
    if stage != target.stage:
        raise _invalid(f"the target is at stage `{target.stage}`, not `{stage}`")
    if open_attempt(target.attempts) is not None:
        raise _invalid(f"an attempt of `{target.stage}` is already open")
    offered = select_next(step.state, step.valid.document)
    if not offered.addresses(None if step.item is None else step.item.id):
        raise _invalid("this target is not the one `sinsekvo run next` offers")
    run = step.state.run
    if run is not None and run.config_digest != step.workspace.loaded.digest:
        raise BlockedError(
            "sinsekvo/config.yaml changed since the run started; the routing snapshot no "
            "longer describes the configuration",
            code=CONFIG_CHANGED,
            remediation="pause or release the run and start a new one",
        )
    if not has_budget(target, stage, step.approval_digest, step.max_attempts):
        raise BlockedError(
            exhausted_message(target, stage, step.approval_digest, step.max_attempts),
            code=ATTEMPTS_EXHAUSTED,
        )


def _entry_gate(step: _Step) -> dict[str, Any] | None:
    """Run the entry gate; returns the pre-operation evidence of a mutating stage."""
    stage = step.request.stage
    change_id = step.change_id
    if change_id is None:
        return None
    adapter = step.workspace.adapter()
    if stage == "propose":
        archives = find_archives(step.workspace.openspec_dir, change_id)
        return {
            "changeActive": gates.change_active(adapter, change_id),
            "archives": [directory.name for directory in archives],
        }
    if stage in ("apply", "verify", "archive"):
        missing = gates.require_active(adapter, change_id)
        if missing is not None:
            _block_on_entry(step, missing)
    if stage == "verify":
        remaining = adapter.apply_progress(change_id).progress.remaining
        if remaining > 0:
            _return_for_open_tasks(step, remaining)
    if stage == "apply":
        progress = adapter.apply_progress(change_id).progress
        return {"tasks": progress.model_dump(mode="json")}
    if stage == "archive":
        record = step.state.items[_item_id(step)]
        _require_fresh_verification(step, record)
        verification = record.verification
        if verification is None:
            raise RuntimeError("a fresh verification was just confirmed")
        return {
            **archive_preconditions(step.workspace, change_id),
            "verifiedFingerprint": verification.fingerprint.model_dump(mode="json", by_alias=True),
            "verificationEvidence": verification.evidence.model_dump(mode="json"),
        }
    return None


def _return_for_open_tasks(step: _Step, remaining: int) -> NoReturn:
    """Verify does not start on a change with open tasks: back to Apply, no attempt opened."""
    return_to_apply(
        step.paths,
        step.state,
        _item_id(step),
        step.at,
        {"outcome": "started", "reason": VERIFY_TASKS_OPEN, "remainingTasks": remaining},
    )
    raise BlockedError(
        f"change `{step.change_id}` has {remaining} open task(s); Verify starts only on a "
        "change without open tasks, so the item returned to `apply`",
        code=VERIFY_TASKS_OPEN,
        remediation="run Apply to finish the tasks; `sinsekvo run next` offers it",
    )


def _start(step: _Step) -> TransitionResult:
    if step.request.evidence is not None:
        raise _invalid("a `started` outcome takes no --evidence")
    _check_start_edge(step)
    stage = step.request.stage
    pre_operation = _entry_gate(step)
    number = next_attempt_number(step.target.attempts, stage)
    intent = None
    if stage in _INTENT_STAGES and step.item is not None and pre_operation is not None:
        intent = write_intent(
            step.paths,
            stage_intent_name(step.item.id, stage, number),
            operation=_INTENT_STAGES[stage],
            plan_digest=step.approval_digest,
            item_id=step.item.id,
            change_id=step.item.change_id,
            stage=stage,
            attempt=number,
            run_id=step.request.run_id,
            at=step.at,
            pre_operation=pre_operation,
        )
    updated = step.transitioned(
        "stage.started", {"outcome": "started", "attempt": number, "intent": intent}
    )
    target = step.target_of(updated)
    target.attempts.append(
        Attempt(
            stage=stage,
            number=number,
            run_id=step.request.run_id,
            approval_digest=step.approval_digest,
            started_at=step.stamp,
            finished_at=None,
            result="open",
            reason=None,
            evidence=None,
            intent=intent,
            provenance=_requested_provenance(step),
            usage=None,
        )
    )
    target.status = "running"
    if isinstance(target, ItemState) and step.item is not None:
        if target.definition_digest is None:
            target.definition_digest = item_definition_digest(step.item)
        if stage == "propose":
            target.change_owned = True
    updated.status = "running"
    persist(step.paths, updated)
    return step.result(updated, number)


def _load_closing_evidence(step: _Step, attempt: Attempt) -> AcceptedEvidence | None:
    request = step.request
    if request.evidence is None:
        if request.outcome == "passed":
            raise InvalidInputError("a `passed` outcome needs --evidence", code=EVIDENCE_INVALID)
        if request.outcome == "failed" and request.stage == "verify" and step.item is not None:
            raise InvalidInputError(
                "a failed Verify needs --evidence with the findings for the repair",
                code=EVIDENCE_INVALID,
            )
        return None
    if request.outcome == "started":
        raise RuntimeError("an opening transition carries no evidence")
    accepted = load_evidence(step.paths, request.evidence)
    require_match(
        accepted.document,
        plan_id=request.plan_id,
        item_id=request.item_id,
        stage=request.stage,
        attempt=attempt.number,
        outcome=request.outcome,
    )
    return accepted


def _close_attempt(
    target: Target, number: int, step: _Step, result: AttemptResult, reason: str | None
) -> Attempt:
    closed = close_attempt(
        target,
        step.request.stage,
        number,
        step.at,
        result,
        reason,
        observed_model=step.request.observed_model,
        observed_effort=step.request.observed_effort,
        usage=step.usage,
    )
    closed.adaptive_repair = list(step.repaired)
    return closed


def _apply_failure_rule(
    step: _Step,
    updated: PlanState,
    *,
    code: str,
    message: str,
    gate_failed: bool,
    outside: list[str] | None = None,
) -> None:
    """After a failed attempt: retry within budget, repair Verify in Apply, or block.

    A failed verification that names failures outside the item returns to
    Apply only when the repair policy admits their files; that is asked
    before the budget.
    """
    target = step.target_of(updated)
    stage = step.request.stage
    digest = step.approval_digest
    limit = step.max_attempts
    exhausted = step.blocker(
        ATTEMPTS_EXHAUSTED,
        exhausted_message(target, stage, digest, limit, f"[{code}] {message}"),
    )
    refusal = step.admit_repair(outside) if outside else None
    if step.item is None or (stage == "archive" and gate_failed):
        block(target, step.blocker(code, message))
    elif refusal is not None:
        block(target, step.blocker(refusal.code, refusal.message))
    elif stage == "verify" and not gate_failed and isinstance(target, ItemState):
        if has_budget(target, "verify", digest, limit):
            enter_apply(target)
            target.status = "running"
        else:
            block(target, exhausted)
    elif has_budget(target, stage, digest, limit):
        target.status = "running"
    else:
        block(target, exhausted)
    if target.status == "blocked":
        updated.status = "blocked"


def _admit_reported_repairs(
    step: _Step, attempt: Attempt, accepted: AcceptedEvidence | None, data: dict[str, Any]
) -> None:
    """Admit the adaptive repairs an Apply attempt reports, or block the item at Apply."""
    document = None if accepted is None else accepted.document
    if step.item is None or not isinstance(document, ImplementationEvidence):
        return
    files = document.repaired_files()
    if not files:
        return
    refusal = step.admit_repair(files)
    if refusal is None:
        step.repaired = files
        data["adaptiveRepair"] = list(files)
        return
    updated = step.transitioned(
        "stage.blocked", {**data, "reason": refusal.code, "refusedRepair": list(refusal.files)}
    )
    target = step.target_of(updated)
    _close_attempt(target, attempt.number, step, "blocked", refusal.code).evidence = (
        None if accepted is None else accepted.ref
    )
    block(target, step.blocker(refusal.code, refusal.message))
    updated.status = "blocked"
    _fail_and_persist(step, updated, GateFailure(refusal.code, refusal.message))


def _close(step: _Step, home: Path | None, notify: Callable[[str], None]) -> TransitionResult:
    request = step.request
    target = step.target
    if request.stage != target.stage:
        raise _invalid(f"the target is at stage `{target.stage}`, not `{request.stage}`")
    attempt = open_attempt(target.attempts, request.stage)
    if attempt is None:
        raise _invalid(f"no attempt of `{request.stage}` is open")
    accepted = _load_closing_evidence(step, attempt)
    # Every path from here closes the attempt; ownership, revision and approval are checked.
    step.usage = collect_usage(step.workspace.loaded.config, home, request.worker_ids, notify)
    reported = mismatches(
        attempt.provenance, observed(request.observed_model), observed(request.observed_effort)
    )
    evidence_ref = None if accepted is None else accepted.ref
    data: dict[str, Any] = {
        "outcome": request.outcome,
        "attempt": attempt.number,
        "evidence": None if evidence_ref is None else evidence_ref.path,
    }
    if reported:
        message = "reported execution settings differ from the request: " + "; ".join(reported)
        updated = step.transitioned("stage.blocked", {**data, "reason": PROVENANCE_MISMATCH})
        closed = _close_attempt(
            step.target_of(updated), attempt.number, step, "blocked", PROVENANCE_MISMATCH
        )
        closed.evidence = evidence_ref
        block(step.target_of(updated), step.blocker(PROVENANCE_MISMATCH, message))
        updated.status = "blocked"
        _fail_and_persist(step, updated, GateFailure(PROVENANCE_MISMATCH, message))
    _admit_reported_repairs(step, attempt, accepted, data)
    if request.outcome == "blocked":
        message = (
            accepted.document.summary if accepted else "the worker reported the stage as blocked"
        )
        updated = step.transitioned("stage.blocked", {**data, "reason": STAGE_BLOCKED})
        _close_attempt(
            step.target_of(updated), attempt.number, step, "blocked", STAGE_BLOCKED
        ).evidence = evidence_ref
        block(step.target_of(updated), step.blocker(STAGE_BLOCKED, message))
        updated.status = "blocked"
        persist(step.paths, updated)
        return step.result(updated, attempt.number)
    if request.outcome == "failed":
        message = (
            accepted.document.summary if accepted else "the worker reported the stage as failed"
        )
        outside = (
            accepted.document.outside_files()
            if accepted is not None and request.stage == "verify" and step.item is not None
            else []
        )
        updated = step.transitioned("stage.failed", {**data, "reason": STAGE_FAILED})
        _close_attempt(
            step.target_of(updated), attempt.number, step, "failed", STAGE_FAILED
        ).evidence = evidence_ref
        _apply_failure_rule(
            step,
            updated,
            code=STAGE_FAILED,
            message=message,
            gate_failed=False,
            outside=outside,
        )
        persist(step.paths, updated)
        return step.result(updated, attempt.number)
    if accepted is None:
        raise RuntimeError("a passed outcome always carries evidence")
    return _pass(step, attempt, accepted, data)


def _exit_gate(step: _Step, accepted: AcceptedEvidence) -> GateFailure | None:
    stage = step.request.stage
    evidence = accepted.document
    workspace = step.workspace
    if step.item is None:
        failure = report_problem(workspace, step.request.plan_id)
        if failure is not None:
            return failure
        current = compute_fingerprint(workspace.layout.root, workspace.openspec_dir, None)
        return gates.verification_exit(
            evidence,
            checks=workspace.loaded.config.verification.final_checks,
            criteria=step.valid.document.plan.criteria,
            current=current,
        )
    change_id = step.item.change_id
    if stage == "explore":
        return gates.explore_exit(evidence)
    if stage == "propose":
        return gates.propose_exit(workspace.adapter(), change_id, evidence)
    if stage == "apply":
        return gates.apply_exit(workspace.adapter(), change_id, evidence)
    return _verify_item(step, accepted)


def _verify_item(step: _Step, accepted: AcceptedEvidence) -> GateFailure | None:
    workspace = step.workspace
    item = step.item
    if item is None:
        raise RuntimeError("item verification needs an item")
    change_dir = workspace.openspec_dir / "changes" / item.change_id
    current = compute_fingerprint(workspace.layout.root, workspace.openspec_dir, change_dir)
    return gates.verification_exit(
        accepted.document,
        checks=workspace.loaded.config.verification.item_checks,
        criteria=item.criteria,
        current=current,
    ) or gates.verify_item_exit(workspace.adapter(), item.change_id)


def _pass(
    step: _Step, attempt: Attempt, accepted: AcceptedEvidence, data: dict[str, Any]
) -> TransitionResult:
    stage = step.request.stage
    if stage == "archive":
        return _pass_archive(step, attempt, accepted, data)
    failure = _exit_gate(step, accepted)
    if failure is not None:
        updated = step.transitioned("stage.failed", {**data, "reason": failure.code})
        _close_attempt(
            step.target_of(updated), attempt.number, step, "failed", failure.code
        ).evidence = accepted.ref
        _apply_failure_rule(
            step, updated, code=failure.code, message=failure.message, gate_failed=True
        )
        _fail_and_persist(step, updated, failure)
    if step.item is None:
        return _accept_plan(step, attempt, accepted, data)
    updated = step.transitioned("stage.passed", {**data, "nextStage": _NEXT_STAGE[stage]})
    target = step.target_of(updated)
    _close_attempt(target, attempt.number, step, "passed", None).evidence = accepted.ref
    target.checkpoints[stage] = Checkpoint(
        attempt=attempt.number, at=step.stamp, evidence=accepted.ref
    )
    if _NEXT_STAGE[stage] == "apply" and isinstance(target, ItemState):
        enter_apply(target)
    else:
        target.stage = _NEXT_STAGE[stage]
    target.status = "running"
    if stage == "verify" and isinstance(target, ItemState):
        document = accepted.document
        if not isinstance(document, VerificationEvidence):
            raise RuntimeError("a passed Verify carries verification evidence")
        target.verification = Verification(
            attempt=attempt.number, evidence=accepted.ref, fingerprint=document.fingerprint
        )
    persist(step.paths, updated)
    return step.result(updated, attempt.number)


def _pass_archive(
    step: _Step, attempt: Attempt, accepted: AcceptedEvidence, data: dict[str, Any]
) -> TransitionResult:
    item = step.item
    record = step.state.items[_item_id(step)]
    verification = record.verification
    if item is None or verification is None or attempt.intent is None:
        raise RuntimeError("an open Archive attempt has a verification and an intent")
    outcome = archive_exit(
        step.workspace,
        read_intent(step.paths, attempt.intent),
        item.change_id,
        verification.fingerprint,
    )
    if isinstance(outcome, GateFailure):
        updated = step.transitioned("stage.failed", {**data, "reason": outcome.code})
        _close_attempt(
            step.target_of(updated), attempt.number, step, "failed", outcome.code
        ).evidence = accepted.ref
        _apply_failure_rule(
            step, updated, code=outcome.code, message=outcome.message, gate_failed=True
        )
        _fail_and_persist(step, updated, outcome)
    return _complete_item(step, attempt, accepted, data, outcome)


def _complete_item(
    step: _Step,
    attempt: Attempt,
    accepted: AcceptedEvidence,
    data: dict[str, Any],
    outcome: ArchiveOutcome,
) -> TransitionResult:
    item = step.item
    if item is None:
        raise RuntimeError("only items complete through Archive")
    updated = complete_item(
        step.workspace,
        step.paths,
        step.state,
        item,
        attempt.number,
        accepted.ref,
        outcome.path,
        step.at,
        step.lock,
        data=data,
        observed_model=step.request.observed_model,
        observed_effort=step.request.observed_effort,
        usage=step.usage,
    )
    message = step.commit_message(item_message(item.title, item.change_id))
    return step.result(updated, attempt.number, message)


def _accept_plan(
    step: _Step, attempt: Attempt, accepted: AcceptedEvidence, data: dict[str, Any]
) -> TransitionResult:
    updated = accept_plan(
        step.workspace,
        step.paths,
        step.state,
        attempt.number,
        accepted.ref,
        step.valid.digest,
        step.at,
        data=data,
        observed_model=step.request.observed_model,
        observed_effort=step.request.observed_effort,
        usage=step.usage,
    )
    if step.workspace.loaded.config.execution.archive_plan_automatically:
        archive_plan(
            step.workspace, step.request.plan_id, step.at, step.lock, active_run=step.request.run_id
        )
        archived = load_state(step.paths)
        if archived is not None:
            updated = archived
    message = step.commit_message(final_message(step.request.plan_id))
    return step.result(updated, attempt.number, message)

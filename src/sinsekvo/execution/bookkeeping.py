"""The bookkeeping steps that a transition and a recovery repair share.

Completing an item, returning a stale verification to Verify, returning an
item with open tasks to Apply and recording final acceptance each have
exactly one implementation. ``run transition``
calls them when the worker reports, and recovery calls them again from the
records after a crash, so both follow the same gate results and write order:
intent, state, event, then ``plan.md`` or ``metadata.json``.
"""

from datetime import datetime
from typing import Any

from sinsekvo.core.clock import format_timestamp
from sinsekvo.execution.approval import item_definition_digest
from sinsekvo.execution.completion import (
    record_plan_completion,
    tick_checkbox,
    write_completion_intent,
    write_final_intent,
)
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.execution.policy import enter_apply
from sinsekvo.execution.provenance import observed
from sinsekvo.persistence.events import TransitionType, new_transition
from sinsekvo.persistence.lock import LockRecord
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Attempt,
    AttemptResult,
    Checkpoint,
    EvidenceRef,
    FinalState,
    ItemState,
    PlanState,
    StageName,
    Usage,
    end_active_run,
    next_state,
    persist,
)
from sinsekvo.plans.digest import ApprovalDigest
from sinsekvo.plans.models import PlanItem


def transition_of(
    state: PlanState,
    kind: TransitionType,
    at: datetime,
    *,
    run_id: str | None,
    item_id: str | None,
    stage: StageName,
    data: dict[str, Any],
) -> PlanState:
    """The next state recording a transition of an item (or of the final stage)."""
    return next_state(
        state,
        new_transition(
            kind,
            at,
            run_id=run_id,
            item_id=item_id,
            data={"target": "final" if item_id is None else "item", "stage": stage, **data},
        ),
    )


def close_attempt(
    target: ItemState | FinalState,
    stage: str,
    number: int,
    at: datetime,
    result: AttemptResult,
    reason: str | None,
    *,
    observed_model: str | None = None,
    observed_effort: str | None = None,
    usage: Usage | None = None,
) -> Attempt:
    """Close the attempt ``number`` of ``stage`` with ``result``; unreported values are unknown.

    ``usage`` is the collected usage of the attempt's workers; a recovery
    closes an attempt without one.
    """
    attempt = next(a for a in target.attempts if a.stage == stage and a.number == number)
    attempt.finished_at = format_timestamp(at)
    attempt.result = result
    attempt.reason = reason
    attempt.provenance.observed_model = observed(observed_model)
    attempt.provenance.observed_effort = observed(observed_effort)
    attempt.usage = usage
    return attempt


def active_run_id(state: PlanState) -> str | None:
    return None if state.run is None else state.run.run_id


def complete_item(
    workspace: Workspace,
    paths: RuntimePaths,
    state: PlanState,
    item: PlanItem,
    attempt: int,
    evidence: EvidenceRef | None,
    archive_path: str,
    at: datetime,
    lock: LockRecord,
    *,
    data: dict[str, Any],
    observed_model: str | None = None,
    observed_effort: str | None = None,
    usage: Usage | None = None,
) -> PlanState:
    """Record an archived item as completed: intent, state, event, then its checkbox."""
    write_completion_intent(
        paths, state, item.id, archive_path, at, item.marker_offset, item.checked
    )
    updated = transition_of(
        state,
        "item.completed",
        at,
        run_id=active_run_id(state),
        item_id=item.id,
        stage="archive",
        data={**data, "archivePath": archive_path},
    )
    stamp = format_timestamp(at)
    target = updated.items[item.id]
    close_attempt(
        target,
        "archive",
        attempt,
        at,
        "passed",
        None,
        observed_model=observed_model,
        observed_effort=observed_effort,
        usage=usage,
    ).evidence = evidence
    target.checkpoints["archive"] = Checkpoint(attempt=attempt, at=stamp, evidence=evidence)
    target.status = "completed"
    target.stage = "done"
    target.archive_path = archive_path
    target.completed_at = stamp
    target.definition_digest = item_definition_digest(item)
    persist(paths, updated)
    tick_checkbox(workspace, paths, updated, item.id, at, lock)
    return updated


def return_to_verify(
    paths: RuntimePaths, state: PlanState, item_id: str, at: datetime, data: dict[str, Any]
) -> PlanState:
    """Clear a stale verification and return the item to Verify."""
    updated = transition_of(
        state,
        "verification.stale",
        at,
        run_id=active_run_id(state),
        item_id=item_id,
        stage="archive",
        data=data,
    )
    target = updated.items[item_id]
    target.verification = None
    target.stage = "verify"
    target.status = "running"
    if updated.run is not None:
        updated.status = "running"
    persist(paths, updated)
    return updated


def return_to_apply(
    paths: RuntimePaths, state: PlanState, item_id: str, at: datetime, data: dict[str, Any]
) -> PlanState:
    """Return an item at Verify to Apply in a new round, recording ``stage.returned``."""
    updated = transition_of(
        state,
        "stage.returned",
        at,
        run_id=active_run_id(state),
        item_id=item_id,
        stage="verify",
        data={"from": "verify", "to": "apply", **data},
    )
    target = updated.items[item_id]
    enter_apply(target)
    target.status = "running"
    if updated.run is not None:
        updated.status = "running"
    persist(paths, updated)
    return updated


def accept_plan(
    workspace: Workspace,
    paths: RuntimePaths,
    state: PlanState,
    attempt: int,
    evidence: EvidenceRef,
    digest: ApprovalDigest,
    at: datetime,
    *,
    data: dict[str, Any],
    observed_model: str | None = None,
    observed_effort: str | None = None,
    usage: Usage | None = None,
) -> PlanState:
    """Record final acceptance: intent, state, ``plan.completed``, then the completion record."""
    write_final_intent(workspace, paths, state, evidence.model_dump(mode="json"), at)
    updated = transition_of(
        state,
        "plan.completed",
        at,
        run_id=active_run_id(state),
        item_id=None,
        stage="verify",
        data={**data, "report": "report.md"},
    )
    stamp = format_timestamp(at)
    final = updated.final
    close_attempt(
        final,
        "verify",
        attempt,
        at,
        "passed",
        None,
        observed_model=observed_model,
        observed_effort=observed_effort,
        usage=usage,
    ).evidence = evidence
    final.checkpoints["verify"] = Checkpoint(attempt=attempt, at=stamp, evidence=evidence)
    final.status = "completed"
    final.stage = "done"
    updated.status = "completed"
    updated.completed_at = stamp
    persist(paths, updated)
    record_plan_completion(workspace, paths.plan_id, digest, at)
    return updated


def end_interrupted_run(paths: RuntimePaths, state: PlanState, at: datetime) -> PlanState:
    """End the recorded active run that no live lock holds; items and attempts stay."""
    run = state.run
    if run is None:
        raise RuntimeError("only an active run can be interrupted")
    updated = next_state(
        state, new_transition("run.interrupted", at, run_id=run.run_id, item_id=None)
    )
    end_active_run(updated, updated.last_transition.at, "interrupted")
    if updated.status == "running":
        updated.status = "paused"
    persist(paths, updated)
    return updated

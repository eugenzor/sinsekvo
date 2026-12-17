"""Rebuilding a missing ``state.json`` from evidence alone.

Only what the records prove is restored: the approval from the event log,
completed items from their completion intent, single archive and unchanged
verification evidence, and started items from the intent of their change.
The outcomes of an unfinished item's attempts cannot be proven; each attempt
its ``stage.started`` event names is restored as ``interrupted``, which keeps
attempt numbers and intent names unique and counts against no budget.
Besides the first approval, this is the only place that builds a state from
scratch, always of the current schema version. A started item records the
definition of the approved plan and an Apply round that begins after its
rebuilt attempts; the adaptive repairs of rebuilt attempts are not proven, so
the plan's count restarts from them.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from sinsekvo.core.clock import format_timestamp
from sinsekvo.execution.approval import item_definition_digest, pending_item
from sinsekvo.execution.policy import next_attempt_number
from sinsekvo.persistence.events import Event, new_transition, read_events
from sinsekvo.persistence.intents import IntentRecord, completion_intent_name, read_intent
from sinsekvo.persistence.runtime import target_prefix
from sinsekvo.persistence.state import (
    STATE_SCHEMA_VERSION,
    Approval,
    Attempt,
    Baseline,
    EvidenceRef,
    FinalState,
    ItemState,
    PlanState,
    PlanStatus,
    Provenance,
    Route,
    RunEndReason,
    RunRecord,
    StageName,
    Verification,
)
from sinsekvo.plans.models import PlanDocument, PlanItem
from sinsekvo.reconcile.observe import Observation
from sinsekvo.verification.evidence import VerificationEvidence, current_digest, load_evidence
from sinsekvo.verification.fingerprint import change_part

_STAGES: dict[str, StageName] = {
    "explore": "explore",
    "propose": "propose",
    "apply": "apply",
    "verify": "verify",
    "archive": "archive",
}
_ENDINGS: dict[str, RunEndReason] = {
    "run.paused": "paused",
    "run.released": "released",
    "run.interrupted": "interrupted",
    "approval.invalidated": "approval-invalidated",
}


class ReconstructionRefusedError(Exception):
    """The evidence does not prove the missing state; the message says why."""


@dataclass
class _Evidence:
    """Everything the events and intents prove, before it becomes a state."""

    events: list[Event]
    approvals: list[Approval]
    baseline: Baseline | None
    runs: list[RunRecord]
    items: dict[str, ItemState]
    completed: list[str] = field(default_factory=list)
    started: list[str] = field(default_factory=list)
    final_completed_at: str | None = None


def _events(observation: Observation) -> list[Event]:
    paths = observation.paths
    if not paths.events.is_file():
        raise ReconstructionRefusedError("the event log is missing")
    try:
        events = read_events(paths.events)
    except (OSError, ValidationError) as error:
        raise ReconstructionRefusedError(
            f"the event log cannot be read ({type(error).__name__})"
        ) from error
    if not events:
        raise ReconstructionRefusedError("the event log is empty")
    revision = 0
    for event in events:
        if event.plan_id != observation.plan_id or event.state_revision <= revision:
            raise ReconstructionRefusedError(
                "the event log does not hold one increasing sequence of this plan"
            )
        revision = event.state_revision
    return events


def _approvals(
    events: list[Event], document: PlanDocument, digest: str, version: int
) -> list[Approval]:
    approvals: list[Approval] = []
    current: str | None = None
    for event in events:
        if event.type == "plan.approved":
            current = str(event.data.get("digest"))
            approvals.append(
                Approval(
                    plan_revision=int(event.data.get("planRevision", document.plan.revision)),
                    digest=current,
                    algorithm="sha256",
                    digest_version=version,
                    approved_at=event.at,
                    note=_note(event.data.get("note")),
                    amended_items=[str(item) for item in event.data.get("amendedItems") or []],
                )
            )
        elif event.type == "approval.invalidated":
            current = None
    if current is None:
        raise ReconstructionRefusedError("the event log proves no current approval")
    if current != digest:
        raise ReconstructionRefusedError(
            f"the last approval in the event log is {current}, the plan is {digest}"
        )
    return approvals


def _note(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _restarted(record: ItemState, item: PlanItem) -> ItemState:
    """A started item rebuilt with its definition and an Apply round after its attempts."""
    if record.attempts:
        record.definition_digest = item_definition_digest(item)
        record.apply_round_start = next_attempt_number(record.attempts, "apply")
    return record


def _runs(events: list[Event], at: str) -> tuple[list[RunRecord], Baseline | None]:
    runs: dict[str, RunRecord] = {}
    baseline: Baseline | None = None
    for event in events:
        if event.type == "run.started" and event.run_id is not None:
            data: dict[str, Any] = event.data
            routing: dict[StageName, Route] = {
                stage: Route.model_validate(route) for stage, route in data["routing"].items()
            }
            runs[event.run_id] = RunRecord(
                run_id=event.run_id,
                started_at=event.at,
                ended_at=None,
                end_reason=None,
                config_digest=data["configDigest"],
                routing=routing,
                assets_digest=data.get("assetsDigest"),
                skill_versions=dict(data.get("skillVersions") or {}),
                acknowledged_provenance=data.get("acknowledgedProvenance"),
            )
            if baseline is None and data.get("baseline") is not None:
                baseline = Baseline.model_validate(data["baseline"])
        elif event.type in _ENDINGS and event.run_id in runs:
            record = runs[event.run_id]
            if record.ended_at is None:
                record.ended_at = event.at
                record.end_reason = _ENDINGS[event.type]
    for record in runs.values():
        if record.ended_at is None:
            record.ended_at = at
            record.end_reason = "interrupted"
    return list(runs.values()), baseline


def _intent(observation: Observation, name: str) -> IntentRecord | None:
    if name not in observation.intents:
        return None
    try:
        return read_intent(
            observation.paths, observation.relative(observation.paths.intents_dir / name)
        )
    except (OSError, ValueError) as error:
        raise ReconstructionRefusedError(f"intent record {name} cannot be read") from error


def _completed_item(observation: Observation, item: PlanItem, intent: IntentRecord) -> ItemState:
    label = f"item {item.id}"
    if (intent.operation, intent.plan_id, intent.item_id, intent.change_id) != (
        "complete-item",
        observation.plan_id,
        item.id,
        item.change_id,
    ):
        raise ReconstructionRefusedError(f"{label}: its completion intent names another operation")
    archives = observation.archives_of(item.change_id)
    if item.change_id in observation.active or len(archives) != 1:
        raise ReconstructionRefusedError(
            f"{label}: its change is not archived exactly once without an active copy"
        )
    archive_path = observation.relative(archives[0])
    if intent.pre_operation.get("archivePath") != archive_path:
        raise ReconstructionRefusedError(f"{label}: its completion intent names another archive")
    try:
        ref = EvidenceRef.model_validate(intent.pre_operation.get("verificationEvidence"))
    except ValueError as error:
        raise ReconstructionRefusedError(
            f"{label}: its completion intent names no verification evidence"
        ) from error
    if current_digest(observation.paths, ref) != ref.digest:
        raise ReconstructionRefusedError(
            f"{label}: verification evidence {ref.path} changed or is gone"
        )
    document = load_evidence(observation.paths, ref.path).document
    if (
        not isinstance(document, VerificationEvidence)
        or (document.item_id, document.stage, document.outcome) != (item.id, "verify", "passed")
        or document.fingerprint.change != change_part(archives[0])
    ):
        raise ReconstructionRefusedError(
            f"{label}: its verification evidence does not judge the archived change"
        )
    return ItemState(
        status="completed",
        stage="done",
        change_id=item.change_id,
        change_owned=True,
        attempts=[],
        checkpoints={},
        verification=Verification(
            attempt=document.attempt, evidence=ref, fingerprint=document.fingerprint
        ),
        blocker=None,
        archive_path=archive_path,
        completed_at=intent.recorded_at,
        definition_digest=item_definition_digest(item),
    )


def _started(observation: Observation, item: PlanItem) -> bool:
    prefix = f"{target_prefix(item.id)}-propose-"
    for name in sorted(observation.intents):
        if not name.startswith(prefix):
            continue
        intent = _intent(observation, name)
        if intent is not None and (
            intent.operation,
            intent.plan_id,
            intent.item_id,
            intent.change_id,
        ) == ("create-change", observation.plan_id, item.id, item.change_id):
            return True
    return False


def _interrupted_attempts(proven: _Evidence, item_id: str, at: str) -> list[Attempt]:
    """Each attempt of the item that an event shows was started, closed as ``interrupted``."""
    runs = {run.run_id: run for run in proven.runs}
    attempts: list[Attempt] = []
    approval: str | None = None
    for event in proven.events:
        if event.type == "plan.approved":
            approval = str(event.data.get("digest"))
        if event.type != "stage.started" or event.item_id != item_id or approval is None:
            continue
        run = runs.get(event.run_id or "")
        stage = _STAGES.get(str(event.data.get("stage")))
        route = None if run is None or stage is None else run.routing.get(stage)
        if run is None or stage is None or route is None:
            raise ReconstructionRefusedError(
                f"item {item_id}: an attempt names a run or stage the event log does not hold"
            )
        intent = event.data.get("intent")
        attempts.append(
            Attempt(
                stage=stage,
                number=int(event.data["attempt"]),
                run_id=run.run_id,
                approval_digest=approval,
                started_at=event.at,
                finished_at=at,
                result="interrupted",
                reason="state.reconstructed",
                evidence=None,
                intent=intent if isinstance(intent, str) else None,
                provenance=Provenance(
                    worker=route.worker,
                    requested_model=route.model,
                    requested_effort=route.effort,
                    observed_model=None,
                    observed_effort=None,
                    config_digest=run.config_digest,
                ),
                usage=None,
            )
        )
    return attempts


def _items(observation: Observation, document: PlanDocument, proven: _Evidence, at: str) -> None:
    for item in document.plan.items:
        completion = _intent(observation, completion_intent_name(item.id))
        archives = observation.archives_of(item.change_id)
        active = item.change_id in observation.active
        own_intents = [n for n in observation.intents if n.startswith(f"{target_prefix(item.id)}-")]
        if completion is not None:
            proven.items[item.id] = _completed_item(observation, item, completion)
            proven.completed.append(item.id)
        elif not own_intents and not active and not archives and not item.checked:
            record = pending_item(item.change_id)
            record.attempts = _interrupted_attempts(proven, item.id, at)
            proven.items[item.id] = _restarted(record, item)
        elif _started(observation, item) and not archives:
            record = pending_item(item.change_id)
            record.change_owned = True
            record.attempts = _interrupted_attempts(proven, item.id, at)
            proven.items[item.id] = _restarted(record, item)
            proven.started.append(item.id)
        else:
            raise ReconstructionRefusedError(
                f"item {item.id}: neither completed with evidence, untouched, nor started with "
                "the intent of its change"
            )


def _final(observation: Observation, proven: _Evidence, digest: str) -> None:
    intent = _intent(observation, completion_intent_name(None))
    metadata = observation.metadata
    completion = None if metadata is None else metadata.completion
    if intent is None or completion is None or len(proven.completed) != len(proven.items):
        return
    try:
        ref = EvidenceRef.model_validate(intent.pre_operation.get("finalEvidence"))
    except ValueError:
        return
    if (
        intent.plan_digest == digest
        and completion.digest == digest
        and current_digest(observation.paths, ref) == ref.digest
    ):
        proven.final_completed_at = completion.completed_at


def _prove(observation: Observation, at: str) -> tuple[_Evidence, PlanDocument, Approval]:
    """What the evidence proves; a malformed record refuses instead of failing."""
    try:
        return _proven(observation, at)
    except (KeyError, TypeError, ValueError) as error:
        raise ReconstructionRefusedError(
            f"a record of the event log or an intent is malformed ({type(error).__name__}: {error})"
        ) from error


def _proven(observation: Observation, at: str) -> tuple[_Evidence, PlanDocument, Approval]:
    if observation.state is not None or observation.state_error is not None:
        raise ReconstructionRefusedError("state.json exists")
    validation = observation.validation
    document = observation.document
    if validation is None or document is None or validation.digest is None:
        raise ReconstructionRefusedError("the plan does not validate")
    digest = validation.digest
    events = _events(observation)
    approvals = _approvals(events, document, digest.value, digest.version)
    runs, baseline = _runs(events, at)
    proven = _Evidence(events, approvals, baseline, runs, {})
    _items(observation, document, proven, at)
    _final(observation, proven, digest.value)
    return proven, document, approvals[-1]


def reconstruction_problems(observation: Observation) -> list[str]:
    """Why the missing state cannot be rebuilt; empty when it can."""
    try:
        _prove(observation, format_timestamp(datetime.now().astimezone()))
    except ReconstructionRefusedError as refusal:
        return [str(refusal)]
    return []


def reconstruct(observation: Observation, at: datetime) -> PlanState:
    """The state the evidence proves, at the revision after the last event."""
    stamp = format_timestamp(at)
    proven, document, approval = _prove(observation, stamp)
    last = proven.events[-1]
    completed = proven.final_completed_at is not None
    status: PlanStatus = "completed" if completed else "paused" if proven.runs else "approved"
    transition = new_transition(
        "state.reconstructed",
        at,
        run_id=None,
        item_id=None,
        data={
            "lastEventRevision": last.state_revision,
            "completedItems": proven.completed,
            "startedItems": proven.started,
            "note": "attempts of unfinished items are recorded as interrupted; their outcomes "
            "and budgets are not proven",
        },
    )
    return PlanState(
        schema_version=STATE_SCHEMA_VERSION,
        plan_id=observation.plan_id,
        state_revision=last.state_revision + 1,
        last_transition=transition,
        status=status,
        created_at=proven.events[0].at,
        updated_at=max(stamp, last.at),
        completed_at=proven.final_completed_at,
        approval=approval,
        approvals=proven.approvals,
        baseline=proven.baseline,
        run=None,
        runs=proven.runs,
        items={item.id: proven.items[item.id] for item in document.plan.items},
        final=FinalState(
            status="completed" if completed else "pending",
            stage="done" if completed else "verify",
            attempts=[],
            checkpoints={},
            blocker=None,
        ),
        archive=None,
    )

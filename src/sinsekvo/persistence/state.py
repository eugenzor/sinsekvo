"""``state.json``: the authoritative progress of one plan, schema version 1.

Every change is one transition: :func:`next_state` copies the state with the
next revision and a new transition, the caller adjusts the copy, and
:func:`persist` writes it atomically and appends its event. ``lastTransition``
carries everything the event holds, so a lost event can be regenerated from
the state alone.
"""

import json
from typing import Final, Literal

from pydantic import Field, ValidationError

from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.fields import ChangeIdText, NonBlankText, PlanIdText, Sha256Value, Timestamp
from sinsekvo.errors import InvalidInputError
from sinsekvo.persistence.events import Transition, append_event, event_for
from sinsekvo.persistence.records import RuntimeRecord, describe_validation_error
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.verification.fingerprint import Fingerprint

STATE_SCHEMA_VERSION: Final = 1

STATE_INVALID = "state.invalid"
STATE_UNSUPPORTED_SCHEMA_VERSION = "state.unsupported_schema_version"

PlanStatus = Literal["proposed", "approved", "running", "paused", "blocked", "completed"]
TargetStatus = Literal["pending", "running", "blocked", "completed"]
StageName = Literal["explore", "propose", "apply", "verify", "archive"]
ItemStage = Literal["explore", "propose", "apply", "verify", "archive", "done"]
FinalStage = Literal["verify", "done"]
AttemptResult = Literal["open", "passed", "failed", "blocked"]
RunEndReason = Literal["paused", "released", "approval-invalidated"]
BaselineSource = Literal["flag", "config"]


class Approval(RuntimeRecord):
    """One recorded approval of a plan revision."""

    plan_revision: int = Field(ge=1)
    digest: Sha256Value
    algorithm: Literal["sha256"]
    digest_version: int = Field(ge=1)
    approved_at: Timestamp


class BaselineEntry(RuntimeRecord):
    status: str
    path: str


class Baseline(RuntimeRecord):
    """The worktree as found at the first start; ``approved_by`` is set when it was dirty."""

    recorded_at: Timestamp
    clean: bool
    approved_by: BaselineSource | None
    entries: list[BaselineEntry]


class Route(RuntimeRecord):
    worker: str
    model: str
    effort: str


class RunRecord(RuntimeRecord):
    """One run and the routing it started with; ``ended_at`` is set when it ended."""

    run_id: str
    started_at: Timestamp
    ended_at: Timestamp | None
    end_reason: RunEndReason | None
    config_digest: Sha256Value
    routing: dict[StageName, Route]


class EvidenceRef(RuntimeRecord):
    """An accepted evidence file: its repository-relative path and digest."""

    path: str
    digest: Sha256Value


class Provenance(RuntimeRecord):
    """Requested and observed execution settings of one attempt."""

    worker: str
    requested_model: str
    requested_effort: str
    observed_model: str | None
    observed_effort: str | None
    config_digest: Sha256Value


class Attempt(RuntimeRecord):
    """One attempt of a stage; ``result`` is ``open`` until it is closed."""

    stage: StageName
    number: int = Field(ge=1)
    run_id: str
    approval_digest: Sha256Value
    started_at: Timestamp
    finished_at: Timestamp | None
    result: AttemptResult
    reason: str | None
    evidence: EvidenceRef | None
    intent: str | None
    provenance: Provenance


class Checkpoint(RuntimeRecord):
    """The passed attempt of a stage."""

    attempt: int = Field(ge=1)
    at: Timestamp
    evidence: EvidenceRef | None


class Verification(RuntimeRecord):
    """The current passed verification and the fingerprint it judged."""

    attempt: int = Field(ge=1)
    evidence: EvidenceRef
    fingerprint: Fingerprint


class Blocker(RuntimeRecord):
    stage: StageName
    code: NonBlankText
    message: NonBlankText
    at: Timestamp
    approval_digest: Sha256Value | None


class ItemState(RuntimeRecord):
    """The progress of one plan item."""

    status: TargetStatus
    stage: ItemStage
    change_id: ChangeIdText
    change_owned: bool
    attempts: list[Attempt]
    checkpoints: dict[StageName, Checkpoint]
    verification: Verification | None
    blocker: Blocker | None
    archive_path: str | None
    completed_at: Timestamp | None
    definition_digest: Sha256Value | None


class FinalState(RuntimeRecord):
    """The progress of the final verification stage."""

    status: TargetStatus
    stage: FinalStage
    attempts: list[Attempt]
    checkpoints: dict[StageName, Checkpoint]
    blocker: Blocker | None


class PlanState(RuntimeRecord):
    """The content of ``state.json``, members in the order they are written."""

    schema_version: Literal[1]
    plan_id: PlanIdText
    state_revision: int = Field(ge=1)
    last_transition: Transition
    status: PlanStatus
    created_at: Timestamp
    updated_at: Timestamp
    completed_at: Timestamp | None
    approval: Approval | None
    approvals: list[Approval]
    baseline: Baseline | None
    run: RunRecord | None
    runs: list[RunRecord]
    items: dict[str, ItemState]
    final: FinalState

    def owned_change_ids(self) -> frozenset[str]:
        """The change IDs this plan created or adopted."""
        return frozenset(item.change_id for item in self.items.values() if item.change_owned)


def serialize_state(state: PlanState) -> bytes:
    """Indented JSON with a final newline."""
    document = state.model_dump(mode="json", by_alias=True)
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _invalid(paths: RuntimePaths, detail: str) -> InvalidInputError:
    return InvalidInputError(
        f"{paths.relative(paths.state)} is not a valid state document: {detail}",
        code=STATE_INVALID,
        remediation="restore the file; Sinsekvo never overwrites a state it cannot read",
    )


def parse_state(raw: bytes, paths: RuntimePaths) -> PlanState:
    """Validate the bytes of ``state.json`` for the plan of ``paths``."""
    try:
        document = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise _invalid(paths, f"it is not JSON ({error})") from error
    if not isinstance(document, dict):
        raise _invalid(paths, "it must be one JSON object")
    if "schemaVersion" not in document:
        raise _invalid(paths, "schemaVersion: missing")
    version = document["schemaVersion"]
    if type(version) is not int or version != STATE_SCHEMA_VERSION:
        raise InvalidInputError(
            f"{paths.relative(paths.state)} has schemaVersion {version!r}; this Sinsekvo "
            f"reads schemaVersion {STATE_SCHEMA_VERSION}",
            code=STATE_UNSUPPORTED_SCHEMA_VERSION,
            remediation="use the Sinsekvo release that wrote the file",
        )
    try:
        state = PlanState.model_validate_json(raw)
    except ValidationError as error:
        raise _invalid(paths, describe_validation_error(error)) from error
    if state.plan_id != paths.plan_id:
        raise _invalid(paths, f"planId: `{state.plan_id}` is not the plan `{paths.plan_id}`")
    return state


def load_state(paths: RuntimePaths) -> PlanState | None:
    """Read the state of a plan; ``None`` if it was never approved. Nothing is written."""
    if not paths.state.exists():
        return None
    try:
        raw = paths.state.read_bytes()
    except OSError as error:
        raise _invalid(paths, f"it cannot be read ({error.strerror})") from error
    return parse_state(raw, paths)


def save_state(paths: RuntimePaths, state: PlanState) -> None:
    """Replace ``state.json`` atomically after checking that the new content is valid."""
    data = serialize_state(state)
    parse_state(data, paths)
    atomic_write_bytes(paths.state, data)


def next_state(state: PlanState, transition: Transition) -> PlanState:
    """A copy of ``state`` at the next revision, recording ``transition``.

    ``updatedAt`` advances to the transition time and never moves back.
    """
    following = state.model_copy(deep=True)
    following.state_revision = state.state_revision + 1
    following.last_transition = transition
    following.updated_at = max(state.updated_at, transition.at)
    return following


def end_active_run(state: PlanState, at: str, reason: RunEndReason) -> None:
    """End the active run of ``state`` in place, in ``run`` and in its ``runs`` entry."""
    active = state.run
    if active is None:
        return
    for record in state.runs:
        if record.run_id == active.run_id:
            record.ended_at = at
            record.end_reason = reason
    state.run = None


def persist(paths: RuntimePaths, state: PlanState) -> None:
    """Write the state, then append the event of its last transition."""
    save_state(paths, state)
    append_event(
        paths.events, event_for(state.plan_id, state.state_revision, state.last_transition)
    )

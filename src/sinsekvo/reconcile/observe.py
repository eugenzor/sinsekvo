"""One read-only snapshot of a plan and everything reconciliation compares it with.

Observing reads the plan directory, the runtime store, the lock and the
OpenSpec tree from disk. It writes nothing, takes no lock and starts no
program: the OpenSpec tree is read from its directories, not through the
executable, so a view works without OpenSpec and while a run holds the lock.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sinsekvo.agents.router import CODEX_MODELS_MISSING
from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.errors import InvalidInputError, SinsekvoError
from sinsekvo.execution.plan_access import Workspace, version_1_approval
from sinsekvo.execution.provenance import ProvenanceSnapshot, current_snapshot
from sinsekvo.openspec.inspect import active_changes, archived_changes
from sinsekvo.persistence.events import LastEvent, last_event, read_events
from sinsekvo.persistence.intents import IntentRecord
from sinsekvo.persistence.lock import LockState, Ownership, classify_owner, read_lock
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import PlanState, load_state
from sinsekvo.plans.collisions import CollisionCache
from sinsekvo.plans.directory import (
    EXPLORATION_FILE,
    LEGACY_JSON_PLAN_FILE,
    METADATA_FILE,
    PLAN_FILE,
    PLAN_NOT_FOUND,
    companion_problem,
    is_present,
)
from sinsekvo.plans.metadata import PlanMetadata, load_metadata
from sinsekvo.plans.models import PlanDocument, parse_plan
from sinsekvo.plans.service import ValidationResult, validate_plan

_DATE_LENGTH = len("YYYY-MM-DD")


def archived_plan_directories(workspace: Workspace, plan_id: str) -> tuple[Path, ...]:
    """Directories ``sinsekvo/archive/YYYY-MM-DD-<plan-id>``, sorted."""
    archive = workspace.layout.archive_dir
    if not archive.is_dir():
        return ()
    found = []
    for entry in sorted(archive.iterdir()):
        name = entry.name
        if name[_DATE_LENGTH : _DATE_LENGTH + 1] != "-" or name[_DATE_LENGTH + 1 :] != plan_id:
            continue
        try:
            datetime.strptime(name[:_DATE_LENGTH], "%Y-%m-%d")
        except ValueError:
            continue
        if entry.is_dir():
            found.append(entry)
    return tuple(found)


@dataclass(frozen=True)
class Observation:
    """What a plan's records claim and what the repository holds, read once."""

    workspace: Workspace
    plan_id: str
    paths: RuntimePaths
    plan_dir: Path | None
    archived_dirs: tuple[Path, ...]
    exploring: bool
    validation: ValidationResult | None
    plan_error: SinsekvoError | None
    state: PlanState | None
    state_error: SinsekvoError | None
    runtime_traces: bool
    last_event: LastEvent
    lock: LockState
    ownership: Ownership | None
    metadata: PlanMetadata | None
    metadata_error: str | None
    active: frozenset[str]
    archives: Mapping[str, tuple[Path, ...]]
    intents: frozenset[str]
    # None while the configured provider's routing cannot be resolved; doctor
    # and preflight report that, and a view must still show the plan.
    provenance: ProvenanceSnapshot | None

    @property
    def document(self) -> PlanDocument | None:
        return None if self.validation is None else self.validation.document

    @property
    def located(self) -> bool:
        return self.plan_dir is not None or bool(self.archived_dirs)

    def archives_of(self, change_id: str) -> tuple[Path, ...]:
        return self.archives.get(change_id, ())

    def relative(self, path: Path) -> str:
        return self.workspace.layout.relative(path)


def plan_not_found(plan_id: str) -> InvalidInputError:
    return InvalidInputError(
        f"plan `{plan_id}` not found: neither sinsekvo/plans/{plan_id}/ nor an archive of it "
        "exists",
        code=PLAN_NOT_FOUND,
        remediation="check the plan identifier against the directories in sinsekvo/plans/",
    )


def _exploring(plan_dir: Path) -> bool:
    if is_present(plan_dir / PLAN_FILE) or is_present(plan_dir / LEGACY_JSON_PLAN_FILE):
        return False
    return is_present(plan_dir / EXPLORATION_FILE) or is_present(plan_dir / METADATA_FILE)


def _metadata(directory: Path | None, plan_id: str) -> tuple[PlanMetadata | None, str | None]:
    if directory is None or not is_present(directory / METADATA_FILE):
        return None, None
    problem = companion_problem(directory, METADATA_FILE)
    if problem is not None:
        return None, problem.message
    try:
        return load_metadata(directory / METADATA_FILE, plan_id=plan_id), None
    except SinsekvoError as error:
        return None, error.message


def _state(paths: RuntimePaths) -> tuple[PlanState | None, SinsekvoError | None]:
    try:
        return load_state(paths), None
    except SinsekvoError as error:
        return None, error


def _archives(workspace: Workspace) -> dict[str, tuple[Path, ...]]:
    found: dict[str, list[Path]] = {}
    for archived in archived_changes(workspace.openspec_dir):
        found.setdefault(archived.change_id, []).append(archived.directory)
    return {change_id: tuple(paths) for change_id, paths in found.items()}


def _intent_names(paths: RuntimePaths) -> frozenset[str]:
    if not paths.intents_dir.is_dir():
        return frozenset()
    return frozenset(entry.name for entry in paths.intents_dir.iterdir() if entry.is_file())


def _evidence_ownership(
    paths: RuntimePaths, plan_dir: Path, metadata: PlanMetadata | None, plan_id: str
) -> frozenset[str]:
    """The change IDs that evidence proves the plan owns when its state is missing.

    An intent record proves that the plan created or worked on its change; a
    completion record claims every change of the plan. A plan without either
    owns nothing, so its change IDs still collide with existing changes.
    """
    owned: set[str] = set()
    if paths.intents_dir.is_dir():
        for entry in paths.intents_dir.iterdir():
            try:
                record = IntentRecord.model_validate_json(entry.read_bytes())
            except (OSError, ValueError):
                continue
            if record.plan_id == plan_id and record.change_id is not None:
                owned.add(record.change_id)
    if metadata is not None and metadata.completion is not None:
        plan_file = plan_dir / PLAN_FILE
        if companion_problem(plan_dir, PLAN_FILE) is None:
            try:
                parsed = parse_plan(plan_file.read_bytes(), plan_id=plan_id, path=PLAN_FILE)
            except OSError:
                parsed = None
            if parsed is not None and parsed.plan is not None:
                owned.update(item.change_id for item in parsed.plan.items)
    return frozenset(owned)


def _earlier_approval(
    paths: RuntimePaths, state: PlanState | None, metadata: PlanMetadata | None
) -> str | None:
    """The approval digest that may have been recorded under digest version 1.

    With a state, its current approval. Without one, the last approval of the
    event log, whose version the log does not record, or else a completion
    record of version 1: comparing a version 2 value with a version 1 digest
    never matches, so trying version 1 is safe.
    """
    if state is not None:
        return version_1_approval(state)
    try:
        events = read_events(paths.events) if paths.events.is_file() else []
    except (OSError, ValueError):
        events = []
    approved = [event for event in events if event.type == "plan.approved"]
    if approved:
        digest = approved[-1].data.get("digest")
        return digest if isinstance(digest, str) else None
    completion = None if metadata is None else metadata.completion
    if completion is not None and completion.digest_version == 1:
        return completion.digest
    return None


def observe(
    workspace: Workspace, plan_id: str, *, collisions: CollisionCache | None = None
) -> Observation:
    """Read everything reconciliation needs about ``plan_id``; ``plan.not_found`` if absent."""
    validate_plan_id(plan_id)
    paths = workspace.runtime(plan_id)
    candidate = workspace.layout.plans_dir / plan_id
    plan_dir = candidate if candidate.is_dir() or candidate.is_symlink() else None
    archived = archived_plan_directories(workspace, plan_id)
    if plan_dir is None and not archived:
        raise plan_not_found(plan_id)
    state, state_error = _state(paths)
    exploring = plan_dir is not None and _exploring(plan_dir)
    metadata, metadata_error = _metadata(
        plan_dir if plan_dir is not None else (archived[0] if len(archived) == 1 else None),
        plan_id,
    )
    validation: ValidationResult | None = None
    plan_error: SinsekvoError | None = None
    if plan_dir is not None and not exploring:
        owned = (
            state.owned_change_ids()
            if state is not None
            else _evidence_ownership(paths, plan_dir, metadata, plan_id)
        )
        try:
            validation = validate_plan(
                workspace.layout,
                plan_id,
                openspec_dir=workspace.openspec_dir,
                owned_change_ids=owned,
                collisions=collisions,
                version_1_approval=_earlier_approval(paths, state, metadata),
            )
        except SinsekvoError as error:
            plan_error = error
    lock = read_lock(workspace.layout)
    return Observation(
        workspace=workspace,
        plan_id=plan_id,
        paths=paths,
        plan_dir=plan_dir,
        archived_dirs=archived,
        exploring=exploring,
        validation=validation,
        plan_error=plan_error,
        state=state,
        state_error=state_error,
        runtime_traces=paths.has_records(),
        last_event=last_event(paths.events),
        lock=lock,
        ownership=classify_owner(workspace.layout, lock) if lock.present else None,
        metadata=metadata,
        metadata_error=metadata_error,
        active=frozenset(active_changes(workspace.openspec_dir)),
        archives=_archives(workspace),
        intents=_intent_names(paths),
        provenance=_provenance(workspace),
    )


def _provenance(workspace: Workspace) -> ProvenanceSnapshot | None:
    """The snapshot a run would start under now, or None when no stage route resolves."""
    try:
        return current_snapshot(workspace.layout, workspace.loaded)
    except InvalidInputError as error:
        if error.code == CODEX_MODELS_MISSING:
            return None
        raise

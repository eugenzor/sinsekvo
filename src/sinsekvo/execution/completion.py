"""The Archive exit gate, item completion and final acceptance.

Completion persists before anything a human reads changes: the intent
record first, then the authoritative state and its event, and only then the
checkbox in ``plan.md`` or the completion record in ``metadata.json``.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.errors import InvalidInputError
from sinsekvo.execution.approval import invalidate
from sinsekvo.execution.gates import REPORT_MISSING, GateFailure
from sinsekvo.execution.plan_access import Workspace, check_approval, validate_with_state
from sinsekvo.openspec.deltas import confirm_spec_updates
from sinsekvo.openspec.inspect import archived_changes, find_archives
from sinsekvo.persistence.intents import IntentRecord, completion_intent_name, write_intent
from sinsekvo.persistence.lock import LockRecord
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import PlanState
from sinsekvo.plans.completion import (
    StagesNotWritableError,
    completion_line_ending,
    write_marker,
    write_marker_and_stages,
)
from sinsekvo.plans.digest import ApprovalDigest
from sinsekvo.plans.directory import (
    METADATA_FILE,
    REPORT_FILE,
    companion_problem,
    is_present,
    locate_plan_directory,
)
from sinsekvo.plans.metadata import load_metadata, open_metadata, record_completion, save_metadata
from sinsekvo.plans.models import PlanDocument
from sinsekvo.reporting.stage_table import StageTableError, stages_section
from sinsekvo.verification.fingerprint import (
    SPECS_PART,
    Fingerprint,
    change_part,
    changed_specs,
    compute_fingerprint,
)

CHANGE_STILL_ACTIVE = "gate.change_still_active"
ARCHIVE_MISSING = "gate.archive_missing"
ARCHIVE_AMBIGUOUS = "gate.archive_ambiguous"
ARCHIVE_CONTENT_CHANGED = "gate.archive_content_changed"
UNRELATED_CHANGE_TOUCHED = "gate.unrelated_change_touched"
SPECS_UNCONFIRMED = "gate.specs_unconfirmed"
INPUTS_CHANGED = "gate.inputs_changed"


def archive_preconditions(workspace: Workspace, change_id: str) -> dict[str, Any]:
    """What the Archive intent records about OpenSpec before the archive runs."""
    adapter = workspace.adapter()
    return {
        "activeChanges": sorted(adapter.list_changes().names()),
        "archives": [
            archived.directory.name for archived in archived_changes(workspace.openspec_dir)
        ],
    }


@dataclass(frozen=True)
class ArchiveOutcome:
    """The archive that passed the gate, as a repository-relative path."""

    path: str


def archive_exit(
    workspace: Workspace,
    intent: IntentRecord,
    change_id: str,
    verified: Fingerprint,
    active: Iterable[str] | None = None,
) -> GateFailure | ArchiveOutcome:
    """The change left the active set for exactly one new, unaltered archive.

    ``active`` names the active changes; without it the adapter lists them.
    Reconciliation passes the names it read from disk.
    """
    active = list(workspace.adapter().list_changes().names() if active is None else active)
    if change_id in active:
        return GateFailure(CHANGE_STILL_ACTIVE, f"OpenSpec change `{change_id}` is still active")
    before_archives = set(intent.pre_operation.get("archives", []))
    archives = find_archives(workspace.openspec_dir, change_id)
    if len(archives) > 1:
        return GateFailure(
            ARCHIVE_AMBIGUOUS,
            f"{len(archives)} archives match `{change_id}`: "
            + ", ".join(directory.name for directory in archives),
        )
    if not archives or archives[0].name in before_archives:
        return GateFailure(ARCHIVE_MISSING, f"no new archive `YYYY-MM-DD-{change_id}` was created")
    archive = archives[0]
    if change_part(archive) != verified.change:
        return GateFailure(
            ARCHIVE_CONTENT_CHANGED,
            f"{workspace.layout.relative(archive)} differs from the verified change",
        )
    before_active = set(intent.pre_operation.get("activeChanges", [])) - {change_id}
    now_archives = {
        archived.directory.name for archived in archived_changes(workspace.openspec_dir)
    }
    touched = sorted(
        (before_active ^ (set(active) - {change_id}))
        | (now_archives ^ (before_archives | {archive.name}))
    )
    if touched:
        return GateFailure(
            UNRELATED_CHANGE_TOUCHED,
            "OpenSpec changes other than the item's own were created, archived or removed: "
            + ", ".join(touched),
        )
    specs_dir = workspace.openspec_dir / "specs"
    confirmation = confirm_spec_updates(archive, specs_dir)
    if not confirmation.confirmed:
        return GateFailure(
            SPECS_UNCONFIRMED,
            "the base specifications do not reflect the archived delta: "
            + "; ".join(problem.describe() for problem in confirmation.problems),
        )
    current = compute_fingerprint(workspace.layout.root, workspace.openspec_dir, None)
    prefixes = tuple(f"{capability}/" for capability in confirmation.capabilities)
    changed = [
        f"{SPECS_PART}/{path}"
        for path in changed_specs(verified.specs, current.specs)
        if not path.startswith(prefixes)
    ]
    if current.source != verified.source:
        changed.insert(0, "source")
    if changed:
        return GateFailure(
            INPUTS_CHANGED, "verified inputs changed during Archive: " + ", ".join(changed)
        )
    return ArchiveOutcome(workspace.layout.relative(archive))


def write_completion_intent(
    paths: RuntimePaths,
    state: PlanState,
    item_id: str,
    archive_path: str,
    at: datetime,
    marker_offset: int,
    checked: bool,
) -> str:
    record = state.items[item_id]
    verification = record.verification
    run_id = state.run.run_id if state.run is not None else ""
    approval = state.approval
    if approval is None:
        raise RuntimeError("an item completes only under a current approval")
    return write_intent(
        paths,
        completion_intent_name(item_id),
        operation="complete-item",
        plan_digest=approval.digest,
        item_id=item_id,
        change_id=record.change_id,
        stage="archive",
        attempt=None,
        run_id=run_id,
        at=at,
        pre_operation={
            "archivePath": archive_path,
            "verificationEvidence": (
                None if verification is None else verification.evidence.model_dump(mode="json")
            ),
            "markerOffset": marker_offset,
            "checked": checked,
        },
    )


def tick_checkbox(
    workspace: Workspace,
    paths: RuntimePaths,
    state: PlanState,
    item_id: str,
    at: datetime,
    lock: LockRecord,
) -> None:
    """Re-read and re-validate the plan, compare the approval, then set the item's marker.

    The state already records the item as completed. Under an approval of
    digest version 2 the item's ``Stages`` section is inserted in the same
    replacement; when it cannot be, only the marker is set. A plan that no
    longer matches its approval is invalidated; a plan edited after the re-read
    is never overwritten.
    """
    valid = validate_with_state(workspace, paths.plan_id, state)
    if check_approval(state, valid.digest) != "matches":
        invalidate(paths, state, valid.digest, at, lock)
    section = (
        completed_section(valid.document, state, item_id) if valid.digest.version >= 2 else None
    )
    if section is not None:
        try:
            write_marker_and_stages(valid.document, item_id, section)
            return
        except StagesNotWritableError:
            pass
    write_marker(valid.document, item_id, checked=True)


def completed_section(document: PlanDocument, state: PlanState, item_id: str) -> bytes | None:
    """The ``Stages`` section of a completed item from its records; ``None`` if it has none."""
    try:
        newline = completion_line_ending(document, item_id)
        return stages_section(state.items[item_id].attempts, newline)
    except (StagesNotWritableError, StageTableError):
        return None


def report_problem(workspace: Workspace, plan_id: str) -> GateFailure | None:
    """``report.md`` must be a regular file inside the plan directory."""
    directory = workspace.layout.plans_dir / plan_id
    if not is_present(directory / REPORT_FILE):
        return GateFailure(
            REPORT_MISSING,
            f"{workspace.layout.relative(directory / REPORT_FILE)} does not exist",
        )
    problem = companion_problem(directory, REPORT_FILE)
    if problem is not None:
        return GateFailure(REPORT_MISSING, problem.message)
    return None


def write_final_intent(
    workspace: Workspace,
    paths: RuntimePaths,
    state: PlanState,
    evidence: dict[str, Any],
    at: datetime,
) -> str:
    approval = state.approval
    if approval is None:
        raise RuntimeError("final acceptance needs a current approval")
    report = workspace.layout.plans_dir / paths.plan_id / REPORT_FILE
    return write_intent(
        paths,
        completion_intent_name(None),
        operation="record-completion",
        plan_digest=approval.digest,
        item_id=None,
        change_id=None,
        stage="verify",
        attempt=None,
        run_id=state.run.run_id if state.run is not None else "",
        at=at,
        pre_operation={
            "finalEvidence": evidence,
            "report": REPORT_FILE,
            "reportDigest": sha256_digest(report.read_bytes()),
        },
    )


def record_plan_completion(
    workspace: Workspace, plan_id: str, digest: ApprovalDigest, at: datetime
) -> None:
    """Write the completion record of ``metadata.json``, creating the file when it is missing."""
    directory = locate_plan_directory(workspace.layout, plan_id)
    path: Path = directory.file(METADATA_FILE)
    if is_present(path):
        problem = companion_problem(directory.path, METADATA_FILE)
        if problem is not None:
            raise InvalidInputError(
                f"{directory.relative_file(METADATA_FILE)}: {problem.message}", code=problem.code
            )
    current = load_metadata(path, plan_id=plan_id)
    opened = open_metadata(current, plan_id, at)
    completed = record_completion(opened, digest, REPORT_FILE, at)
    save_metadata(path.resolve() if path.exists() else path, completed)

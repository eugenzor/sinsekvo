"""``sinsekvo archive``: moving a finished initiative to ``sinsekvo/archive/``.

Only a plan whose completion reconciliation confirms is archived. Every check
runs before anything is written, so the move itself can fail only through a
crash. The order follows the repository's convention: the intent naming
source, destination and the digest of every file, then the state
``archived`` and its event, then one ``rename`` of the directory, which is
atomic on one filesystem. A repeated ``archive``, ``run recover`` or
``run start`` finishes an interrupted move to the recorded destination.
OpenSpec archives are never touched, and the plan's runtime directory stays.
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import resolve_within
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.execution.commits import announcement, archive_message, plan_is_committed
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.intents import read_intent, write_intent
from sinsekvo.persistence.lock import LockRecord, acquire, release
from sinsekvo.persistence.runtime import require_runtime_directory
from sinsekvo.persistence.state import ArchiveRecord, PlanState, next_state, persist
from sinsekvo.reconcile import findings as codes
from sinsekvo.reconcile.engine import PLAN_ARCHIVE_INTENT, reconcile
from sinsekvo.reconcile.findings import Finding
from sinsekvo.reconcile.observe import Observation, observe
from sinsekvo.reconcile.repairs import apply_repairs

ARCHIVE_NOT_COMPLETED = "archive.not_completed"
ARCHIVE_COLLISION = "archive.collision"
ARCHIVE_CONTENT_CHANGED = "archive.content_changed"
PLAN_ARCHIVED = "plan.archived"

# Findings that the archive itself resolves.
_OWN_FINDINGS = frozenset({codes.ARCHIVE_PENDING, codes.ARCHIVE_POLICY_PENDING})


def _blocks_archive(finding: Finding) -> bool:
    """A difference about the plan, its items or its records; the lock and run are not."""
    if finding.code in _OWN_FINDINGS:
        return False
    return finding.action in ("resolve", "review") or finding.code in codes.DISCREPANCIES


@dataclass(frozen=True)
class ArchiveResult:
    plan_id: str
    archive_path: str
    archived_at: str | None
    changed: bool
    # The message of the commit the agent now makes: this call moved the plan
    # directory, and the plan is committed.
    commit_message: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "status": "archived",
            "archivePath": self.archive_path,
            "archivedAt": self.archived_at,
            "changed": self.changed,
            "commit": announcement(self.commit_message),
        }

    def to_text(self) -> str:
        if self.changed:
            commit = "" if self.commit_message is None else f"; commit: {self.commit_message}"
            return f"Archived plan {self.plan_id} to {self.archive_path}{commit}"
        return f"Plan {self.plan_id} is already archived at {self.archive_path}"


def plan_archived(plan_id: str, path: str | None) -> BlockedError:
    return BlockedError(
        f"plan `{plan_id}` was archived"
        + ("" if path is None else f" to {path}")
        + "; an archived plan is final",
        code=PLAN_ARCHIVED,
        remediation="start a new initiative under another plan ID",
    )


def _collision(message: str) -> BlockedError:
    return BlockedError(
        message,
        code=ARCHIVE_COLLISION,
        remediation="decide which directory is authoritative and move the other away by hand",
    )


def _file_digests(directory: Path) -> dict[str, str]:
    """Every file of the plan directory mapped to the digest of its bytes or link target."""
    digests: dict[str, str] = {}
    for current, directories, files in os.walk(directory):
        base = Path(current)
        linked = [name for name in directories if (base / name).is_symlink()]
        for name in sorted(files + linked):
            path = base / name
            relative = path.relative_to(directory).as_posix()
            if path.is_symlink():
                digests[relative] = sha256_digest(b"link:" + os.fsencode(path.readlink()))
            else:
                digests[relative] = sha256_digest(path.read_bytes())
    return digests


def _intent(observation: Observation) -> dict[str, Any] | None:
    if PLAN_ARCHIVE_INTENT not in observation.intents:
        return None
    paths = observation.paths
    record = read_intent(paths, paths.relative(paths.intents_dir / PLAN_ARCHIVE_INTENT))
    return record.pre_operation


def _destination(observation: Observation, at: datetime) -> str:
    state = observation.state
    if state is not None and state.archive is not None:
        return state.archive.path
    intent = _intent(observation)
    if intent is not None and isinstance(intent.get("destination"), str):
        return str(intent["destination"])
    local = at.astimezone().strftime("%Y-%m-%d")
    return observation.relative(
        observation.workspace.layout.archive_dir / f"{local}-{observation.plan_id}"
    )


def _record_archived(
    observation: Observation, state: PlanState, destination: str, at: datetime
) -> PlanState:
    updated = next_state(
        state,
        new_transition(
            "plan.archived",
            at,
            run_id=None if state.run is None else state.run.run_id,
            item_id=None,
            data={"archivePath": destination},
        ),
    )
    updated.status = "archived"
    updated.archive = ArchiveRecord(path=destination, archived_at=format_timestamp(at))
    persist(observation.paths, updated)
    return updated


def _not_completed(observation: Observation, reasons: list[str]) -> BlockedError:
    return BlockedError(
        f"plan `{observation.plan_id}` cannot be archived: " + "; ".join(reasons),
        code=ARCHIVE_NOT_COMPLETED,
        remediation="only a plan with confirmed final acceptance is archived",
    )


def _finished_elsewhere(observation: Observation, at: datetime) -> ArchiveResult:
    """The directory is no longer in ``sinsekvo/plans/``: record what its location shows."""
    state = observation.state
    directories = observation.archived_dirs
    recorded = None if state is None or state.archive is None else state.archive.path
    path = recorded or observation.relative(directories[-1])
    if state is not None and state.status != "archived":
        state = _record_archived(observation, state, path, at)
        return ArchiveResult(
            observation.plan_id, path, state.archive.archived_at if state.archive else None, True
        )
    archived_at = None if state is None or state.archive is None else state.archive.archived_at
    return ArchiveResult(observation.plan_id, path, archived_at, False)


def archive_plan(
    workspace: Workspace,
    plan_id: str,
    at: datetime,
    lock: LockRecord,
    *,
    active_run: str | None = None,
) -> ArchiveResult:
    """Archive a plan with confirmed final acceptance while ``lock`` is held."""
    observation = observe(workspace, plan_id)
    if observation.plan_dir is None:
        return _finished_elsewhere(observation, at)
    state = observation.state
    if state is None or state.status != "archived":
        apply_repairs(workspace, plan_id, lock, at, active_run=active_run)
        observation = observe(workspace, plan_id)
        report = reconcile(observation, "full")
        remaining = [f for f in report.findings if _blocks_archive(f)]
        if remaining or not report.completion_confirmed:
            reasons = [finding.to_text() for finding in remaining]
            if not report.completion_confirmed:
                reasons.insert(
                    0,
                    f"its completion is not confirmed (status {report.status}, "
                    f"{report.verified}/{report.total} items verified)",
                )
            raise _not_completed(observation, reasons)
        state = observation.state
    return _move(observation, state, at)


def _move(observation: Observation, state: PlanState | None, at: datetime) -> ArchiveResult:
    layout = observation.workspace.layout
    source = observation.plan_dir
    if source is None:
        raise RuntimeError("only a plan in sinsekvo/plans/ is moved")
    destination = _destination(observation, at)
    target = resolve_within(layout.root, destination)
    if target.parent.resolve() != layout.archive_dir.resolve():
        raise _collision(f"the recorded destination {destination} is not in sinsekvo/archive/")
    if source.is_symlink():
        raise InvalidInputError(
            f"{observation.relative(source)} is a symbolic link; Sinsekvo moves only a directory",
            code=ARCHIVE_COLLISION,
        )
    if target.exists() or target.is_symlink():
        raise _collision(
            f"{destination} already exists while {observation.relative(source)} is still there"
        )
    others = [path for path in observation.archived_dirs if path != target]
    if others:
        raise _collision(
            f"plan `{observation.plan_id}` was already archived to "
            + ", ".join(observation.relative(path) for path in others)
        )
    layout.archive_dir.mkdir(exist_ok=True)
    if layout.archive_dir.stat().st_dev != source.stat().st_dev:
        raise _collision(
            f"{layout.relative(layout.archive_dir)}/ is on another filesystem than the plan; "
            "the move would not be atomic"
        )
    digests = _file_digests(source)
    archived_at = format_timestamp(at)
    if state is not None:
        approval = state.approval
        if state.status != "archived":
            write_intent(
                observation.paths,
                PLAN_ARCHIVE_INTENT,
                operation="archive-plan",
                plan_digest=approval.digest if approval is not None else state.approvals[-1].digest,
                item_id=None,
                change_id=None,
                stage=None,
                attempt=None,
                run_id="" if state.run is None else state.run.run_id,
                at=at,
                pre_operation={
                    "source": observation.relative(source),
                    "destination": destination,
                    "files": digests,
                },
            )
            state = _record_archived(observation, state, destination, at)
        if state.archive is not None:
            archived_at = state.archive.archived_at
    source.rename(target)
    if _file_digests(target) != digests:
        raise BlockedError(
            f"{destination} differs from the plan directory it was moved from",
            code=ARCHIVE_CONTENT_CHANGED,
            remediation="inspect the archived directory",
        )
    committed = plan_is_committed(observation.workspace.loaded.config, state)
    return ArchiveResult(
        observation.plan_id,
        destination,
        archived_at,
        True,
        archive_message(observation.plan_id) if committed else None,
    )


def archive_repair(workspace: Workspace, plan_id: str, at: datetime, lock: LockRecord) -> None:
    """The repair of ``archive.pending`` and ``archive.policy_pending``."""
    archive_plan(workspace, plan_id, at, lock)


def archive_command(workspace: Workspace, plan_id: str, at: datetime) -> ArchiveResult:
    """``sinsekvo archive``: archive the plan under a ``command`` lock."""
    observe(workspace, plan_id)
    require_runtime_directory(workspace.layout)
    lock = acquire(workspace.layout, kind="command", plan_id=plan_id, command="archive", at=at)
    try:
        return archive_plan(workspace, plan_id, at, lock)
    finally:
        release(workspace.layout, lock)

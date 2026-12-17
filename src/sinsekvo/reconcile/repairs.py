"""Applying the safe repairs of a reconciliation under the lock.

Each repair is an engine operation applied again from the records: the
missing event from ``lastTransition``, the reconstruction from evidence, the
end of an interrupted run, item completion and final acceptance through the
same bookkeeping functions as a transition, the checkbox through
``tick_checkbox`` and the completion record through ``record_plan_completion``.
Repairs run one at a time in a fixed order, and the plan is reconciled again
after each, until no finding with the action ``repair`` can be applied.
Findings with the action ``resolve`` are never touched.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sinsekvo.core.clock import parse_timestamp
from sinsekvo.errors import SinsekvoError
from sinsekvo.execution.approval import invalidate
from sinsekvo.execution.bookkeeping import (
    accept_plan,
    complete_item,
    end_interrupted_run,
    return_to_verify,
)
from sinsekvo.execution.completion import (
    completed_section,
    record_plan_completion,
    tick_checkbox,
)
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.execution.policy import open_attempt
from sinsekvo.persistence.lock import LockRecord
from sinsekvo.persistence.state import EvidenceRef, PlanState, load_for_update, persist
from sinsekvo.plans.completion import write_stages
from sinsekvo.plans.models import PlanDocument
from sinsekvo.reconcile import findings as codes
from sinsekvo.reconcile.acceptance import pending_acceptance
from sinsekvo.reconcile.engine import Report, reconcile
from sinsekvo.reconcile.findings import Finding
from sinsekvo.reconcile.observe import Observation, observe
from sinsekvo.reconcile.rebuild import reconstruct
from sinsekvo.verification.evidence import load_evidence, require_match

ArchiveRepair = Callable[[Workspace, str, datetime, LockRecord], None]


@dataclass(frozen=True)
class Repair:
    """One repair that was applied."""

    code: str
    item_id: str | None
    message: str

    def to_json(self) -> dict[str, Any]:
        return {"code": self.code, "itemId": self.item_id, "message": self.message}


@dataclass(frozen=True)
class RepairOutcome:
    """The repairs applied and the reconciliation that followed them."""

    repairs: tuple[Repair, ...]
    report: Report


class _Repairer:
    def __init__(
        self,
        workspace: Workspace,
        plan_id: str,
        lock: LockRecord,
        at: datetime,
        active_run: str | None,
        archive_repair: ArchiveRepair | None,
    ) -> None:
        self.workspace = workspace
        self.plan_id = plan_id
        self.lock = lock
        self.at = at
        self.active_run = active_run
        self.archive_repair = archive_repair
        self.applied: list[Repair] = []

    def reconciled(self) -> Report:
        return reconcile(observe(self.workspace, self.plan_id), "full")

    def run(self) -> RepairOutcome:
        report = self.reconciled()
        for _ in range(4 * len(report.items) + 16):
            if not self.step(report):
                return RepairOutcome(tuple(self.applied), report)
            report = self.reconciled()
        raise RuntimeError("recovery did not settle")

    def record(self, finding: Finding, message: str) -> bool:
        self.applied.append(Repair(finding.code, finding.item_id, message))
        return True

    def first(self, report: Report, code: str) -> Finding | None:
        return next((f for f in report.findings if f.code == code and f.action == "repair"), None)

    def step(self, report: Report) -> bool:
        """Apply the first applicable repair in the fixed order; ``False`` when none is left."""
        observation = report.observation
        if report.has(codes.EVENTS_INCONSISTENT) or report.has(codes.STATE_INVALID):
            return False
        missing_event = self.first(report, codes.EVENTS_MISSING)
        if missing_event is not None:
            load_for_update(observation.paths)
            return self.record(missing_event, "appended the missing event from the state")
        missing_state = self.first(report, codes.STATE_MISSING)
        if missing_state is not None:
            persist(observation.paths, reconstruct(observation, self.at))
            return self.record(missing_state, "rebuilt state.json from the event log and evidence")
        if observation.plan_dir is None:
            moved = self.first(report, codes.ARCHIVE_PENDING)
            if moved is not None and self.archive_repair is not None:
                self.archive_repair(self.workspace, self.plan_id, self.at, self.lock)
                return self.record(moved, "recorded the archive of the moved plan directory")
            return False
        state = observation.state
        document = observation.document
        if state is None or document is None:
            return False
        interrupted = self.first(report, codes.RUN_INTERRUPTED)
        if interrupted is not None and self.active_run is None:
            ended = state.run.run_id if state.run is not None else None
            end_interrupted_run(observation.paths, state, self.at)
            return self.record(interrupted, f"ended interrupted run {ended}")
        if report.approval == "differs" and state.status not in ("completed", "archived"):
            validation = observation.validation
            if validation is None or validation.digest is None:
                raise RuntimeError("a compared approval has a current digest")
            invalidate(observation.paths, state, validation.digest, self.at, self.lock)
        if report.approval != "matches":
            return False
        return self.plan_step(report, observation, state, document)

    def plan_step(
        self, report: Report, observation: Observation, state: PlanState, document: PlanDocument
    ) -> bool:
        for finding in report.findings:
            if finding.action != "repair" or finding.item_id is None:
                continue
            item = document.plan.item(finding.item_id)
            if item is None:
                continue
            if finding.code == codes.ITEM_ARCHIVED_UNRECORDED:
                self.complete(observation, state, finding, item.id)
                return self.record(finding, f"recorded the completion of item {item.id}")
            if finding.code == codes.CHECKBOX_MISSING:
                tick_checkbox(self.workspace, observation.paths, state, item.id, self.at, self.lock)
                return self.record(finding, f"checked the box of completed item {item.id}")
            if finding.code == codes.STAGES_MISMATCH:
                section = completed_section(document, state, item.id)
                if section is None:
                    raise RuntimeError("a reported Stages mismatch has a rendered section")
                write_stages(document, item.id, section)
                return self.record(finding, f"restored the Stages section of item {item.id}")
            if finding.code == codes.VERIFICATION_STALE:
                return_to_verify(
                    observation.paths,
                    state,
                    item.id,
                    self.at,
                    {"outcome": "started", "reason": codes.VERIFICATION_STALE, "recovered": True},
                )
                return self.record(finding, f"returned item {item.id} to Verify")
        acceptance = self.first(report, codes.ACCEPTANCE_UNRECORDED)
        if acceptance is not None:
            self.accept(observation, state, document)
            return self.record(acceptance, "recorded the decided final acceptance")
        record = self.first(report, codes.COMPLETION_RECORD_MISSING)
        if record is not None and state.completed_at is not None:
            validation = observation.validation
            if validation is None or validation.digest is None:
                raise RuntimeError("a valid plan has a digest")
            record_plan_completion(
                self.workspace, self.plan_id, validation.digest, parse_timestamp(state.completed_at)
            )
            return self.record(record, "wrote the completion record of metadata.json")
        archive = self.first(report, codes.ARCHIVE_PENDING) or self.first(
            report, codes.ARCHIVE_POLICY_PENDING
        )
        if archive is not None and self.archive_repair is not None:
            self.archive_repair(self.workspace, self.plan_id, self.at, self.lock)
            return self.record(archive, "archived the plan")
        return False

    def complete(
        self, observation: Observation, state: PlanState, finding: Finding, item_id: str
    ) -> None:
        document = observation.document
        item = None if document is None else document.plan.item(item_id)
        record = state.items[item_id]
        attempt = open_attempt(record.attempts, "archive")
        if item is None or attempt is None:
            raise RuntimeError("an unrecorded archive belongs to an open Archive attempt")
        complete_item(
            self.workspace,
            observation.paths,
            state,
            item,
            attempt.number,
            self.archive_evidence(observation, item_id, attempt.number),
            str(finding.details["archivePath"]),
            self.at,
            self.lock,
            data={
                "outcome": "passed",
                "attempt": attempt.number,
                "evidence": None,
                "recovered": True,
            },
        )

    def archive_evidence(
        self, observation: Observation, item_id: str, attempt: int
    ) -> EvidenceRef | None:
        """The evidence the Archive worker wrote at its suggested path, if it is valid."""
        paths = observation.paths
        path = paths.evidence_path(item_id, "archive", attempt)
        if not path.is_file():
            return None
        try:
            accepted = load_evidence(paths, paths.relative(path))
            require_match(
                accepted.document,
                plan_id=self.plan_id,
                item_id=item_id,
                stage="archive",
                attempt=attempt,
                outcome="passed",
            )
        except SinsekvoError:
            return None
        return accepted.ref

    def accept(self, observation: Observation, state: PlanState, document: PlanDocument) -> None:
        pending = pending_acceptance(observation, state, document)
        attempt = open_attempt(state.final.attempts, "verify")
        validation = observation.validation
        if pending is None or pending.evidence is None or attempt is None or validation is None:
            raise RuntimeError("a pending acceptance has its evidence and open attempt")
        if validation.digest is None:
            raise RuntimeError("a valid plan has a digest")
        accept_plan(
            self.workspace,
            observation.paths,
            state,
            attempt.number,
            pending.evidence.ref,
            validation.digest,
            self.at,
            data={
                "outcome": "passed",
                "attempt": attempt.number,
                "evidence": pending.evidence.ref.path,
                "recovered": True,
            },
        )


def apply_repairs(
    workspace: Workspace,
    plan_id: str,
    lock: LockRecord,
    at: datetime,
    *,
    active_run: str | None = None,
    archive_repair: ArchiveRepair | None = None,
) -> RepairOutcome:
    """Apply every safe repair of ``plan_id`` while ``lock`` is held, then reconcile again.

    ``active_run`` is the run on whose behalf this runs; its own run is never
    treated as interrupted. A changed approval is invalidated (exit 6) before
    any repair that depends on the plan.
    """
    return _Repairer(workspace, plan_id, lock, at, active_run, archive_repair).run()

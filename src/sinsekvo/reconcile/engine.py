"""The reconciliation engine: classify every difference between records and repository.

``reconcile`` turns one :class:`Observation` into a :class:`Report`: the derived
status, the approval comparison, a classification of each item, the findings
and whether completion is confirmed. It is the only place that compares
records with the repository, so every command that needs the answer gets the
same one. It writes nothing.

``light`` depth (``list``) skips what costs file reads per item: fingerprints,
evidence digests of completed items, archive content and spec confirmation.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sinsekvo.core.paths import resolve_within
from sinsekvo.errors import InvalidInputError
from sinsekvo.execution.completion import completed_section
from sinsekvo.execution.plan_access import check_approval
from sinsekvo.execution.policy import open_attempt
from sinsekvo.execution.provenance import snapshot_differences, snapshot_of
from sinsekvo.persistence.intents import read_intent
from sinsekvo.persistence.lock import lock_subject
from sinsekvo.persistence.state import ItemState, PlanState, event_gap
from sinsekvo.plans.models import PlanDocument, PlanItem
from sinsekvo.reconcile import findings as codes
from sinsekvo.reconcile.acceptance import pending_acceptance
from sinsekvo.reconcile.archives import match_archive
from sinsekvo.reconcile.findings import Action, Finding
from sinsekvo.reconcile.observe import Observation
from sinsekvo.reconcile.rebuild import reconstruction_problems
from sinsekvo.verification.evidence import current_digest
from sinsekvo.verification.fingerprint import change_part, compute_fingerprint, differing_parts

Depth = Literal["light", "full"]
ApprovalComparison = Literal["matches", "differs", "missing", "none"]

PLAN_ARCHIVE_INTENT = "plan-archive.json"
_CREATED_STAGES = frozenset({"apply", "verify", "archive"})


@dataclass(frozen=True)
class ItemReport:
    """One item: what the state records, what the repository shows, and the verdict."""

    item_id: str
    title: str | None
    status: str | None
    stage: str | None
    checked: bool | None
    change_id: str
    change_active: bool
    archives: tuple[str, ...]
    classification: str
    verified: bool
    record: ItemState | None = field(default=None, compare=False)

    def to_json(self) -> dict[str, Any]:
        return {
            "itemId": self.item_id,
            "title": self.title,
            "status": self.status,
            "stage": self.stage,
            "checked": self.checked,
            "changeId": self.change_id,
            "changeActive": self.change_active,
            "archives": list(self.archives),
            "classification": self.classification,
        }


@dataclass(frozen=True)
class Report:
    """The reconciliation of one plan."""

    observation: Observation
    status: str
    approval: ApprovalComparison
    items: tuple[ItemReport, ...]
    findings: tuple[Finding, ...]
    verified: int
    total: int | None
    completion_confirmed: bool
    completed_at: str | None
    archive_path: str | None

    @property
    def state(self) -> PlanState | None:
        return self.observation.state

    @property
    def plan_id(self) -> str:
        return self.observation.plan_id

    def with_action(self, action: Action) -> list[Finding]:
        return [finding for finding in self.findings if finding.action == action]

    @property
    def blocking(self) -> list[Finding]:
        return self.with_action("resolve")

    def has(self, code: str, item_id: str | None = None) -> bool:
        return any(
            finding.code == code and (item_id is None or finding.item_id == item_id)
            for finding in self.findings
        )

    def to_json(self) -> dict[str, Any]:
        state = self.state
        observation = self.observation
        plan_path = (
            None
            if observation.plan_dir is None
            else observation.relative(observation.plan_dir / "plan.md")
        )
        return {
            "planId": self.plan_id,
            "planPath": plan_path,
            "status": self.status,
            "persistedStatus": None if state is None else state.status,
            "stateRevision": None if state is None else state.state_revision,
            "approval": self.approval,
            "archivePath": self.archive_path,
            "items": [item.to_json() for item in self.items],
            "findings": [finding.to_json() for finding in self.findings],
            "summary": {
                "completedItems": self.verified,
                "totalItems": self.total,
                "completion": "confirmed" if self.completion_confirmed else "unconfirmed",
                "blocked": bool(self.blocking),
                "repairable": bool(self.with_action("repair")),
            },
        }


class _Engine:
    def __init__(self, observation: Observation, depth: Depth) -> None:
        self.observation = observation
        self.state = observation.state
        self.full = depth == "full"
        self.findings: list[Finding] = []

    def add(
        self,
        code: str,
        action: Action,
        message: str,
        *,
        item_id: str | None = None,
        remediation: str | None = None,
        **details: Any,
    ) -> None:
        self.findings.append(Finding(code, action, item_id, message, remediation, details))

    def report(
        self,
        status: str,
        *,
        approval: ApprovalComparison = "none",
        items: tuple[ItemReport, ...] = (),
        total: int | None = None,
        confirmed: bool = False,
        completed_at: str | None = None,
        archive_path: str | None = None,
    ) -> Report:
        return Report(
            observation=self.observation,
            status=status,
            approval=approval,
            items=items,
            findings=tuple(self.findings),
            verified=sum(1 for item in items if item.verified),
            total=total,
            completion_confirmed=confirmed,
            completed_at=completed_at,
            archive_path=archive_path,
        )

    # The whole plan

    def run(self) -> Report:
        observation = self.observation
        if observation.plan_dir is None:
            return self.archived_away()
        if observation.exploring:
            return self.report("exploring")
        self.lock_findings()
        document = observation.document
        state = self.state
        if document is None:
            self.plan_invalid()
            if observation.state_error is not None:
                self.state_invalid()
            return self.report("invalid", items=self.recorded_items())
        if observation.state_error is not None:
            self.state_invalid()
            return self.report("unknown", total=len(document.plan.items))
        if state is None:
            return self.without_state(document)
        self.state_findings(state)
        approval = self.approval(state)
        items = tuple(self.item(state, item) for item in document.plan.items)
        self.final_findings(state, document)
        confirmed = self.confirmed(state, items)
        self.terminal_findings(state, confirmed)
        return self.report(
            self.derived_status(state),
            approval=approval,
            items=items,
            total=len(items),
            confirmed=confirmed,
            completed_at=state.completed_at if confirmed else None,
            archive_path=None if state.archive is None else state.archive.path,
        )

    def archived_away(self) -> Report:
        observation = self.observation
        state = self.state
        recorded = None if state is None or state.archive is None else state.archive.path
        path = recorded or observation.relative(observation.archived_dirs[-1])
        completed_at = state.completed_at if state is not None else None
        if completed_at is None and observation.metadata is not None:
            completion = observation.metadata.completion
            completed_at = None if completion is None else completion.completed_at
        if state is not None and state.status != "archived":
            self.add(
                codes.ARCHIVE_PENDING,
                "repair",
                f"the plan directory was moved to {path}, but the state does not record it",
                remediation=f"run `sinsekvo archive {observation.plan_id}`",
                destination=path,
            )
        items = self.recorded_items()
        return self.report(
            "archived",
            items=items,
            total=len(items) if items else None,
            confirmed=True,
            completed_at=completed_at,
            archive_path=path,
        )

    def recorded_items(self) -> tuple[ItemReport, ...]:
        state = self.state
        if state is None:
            return ()
        return tuple(
            ItemReport(
                item_id=item_id,
                title=None,
                status=record.status,
                stage=record.stage,
                checked=None,
                change_id=record.change_id,
                change_active=record.change_id in self.observation.active,
                archives=self.archive_paths(record.change_id),
                classification=record.status,
                verified=record.status == "completed",
                record=record,
            )
            for item_id, record in state.items.items()
        )

    def archive_paths(self, change_id: str) -> tuple[str, ...]:
        observation = self.observation
        return tuple(observation.relative(path) for path in observation.archives_of(change_id))

    def plan_invalid(self) -> None:
        observation = self.observation
        validation = observation.validation
        if validation is not None:
            diagnostics = [d.to_json() for d in validation.diagnostics if d.severity == "error"]
            message = f"the plan has {validation.error_count} validation error(s)"
        else:
            error = observation.plan_error
            diagnostics = []
            message = "the plan cannot be validated" + (
                "" if error is None else f": {error.message}"
            )
        self.add(
            codes.PLAN_INVALID,
            "resolve",
            message,
            remediation=f"run `sinsekvo plan validate {observation.plan_id}` and repair the plan",
            diagnostics=diagnostics,
        )

    def state_invalid(self) -> None:
        error = self.observation.state_error
        self.add(
            codes.STATE_INVALID,
            "resolve",
            "state.json cannot be read" if error is None else error.message,
            remediation="restore the file; Sinsekvo never overwrites a state it cannot read",
        )

    # Without a state

    def without_state(self, document: PlanDocument) -> Report:
        observation = self.observation
        total = len(document.plan.items)
        if self.clone_completion(document):
            completion = observation.metadata.completion if observation.metadata else None
            items = tuple(self.clone_item(item, verified=True) for item in document.plan.items)
            return self.report(
                "completed",
                items=items,
                total=total,
                confirmed=True,
                completed_at=None if completion is None else completion.completed_at,
            )
        items = tuple(self.clone_item(item, verified=False) for item in document.plan.items)
        metadata = observation.metadata
        traces = (
            observation.runtime_traces
            or any(item.checked for item in document.plan.items)
            or (metadata is not None and metadata.completion is not None)
        )
        if not traces:
            return self.report("proposed", items=items, total=total)
        problems = reconstruction_problems(observation)
        if problems:
            self.add(
                codes.STATE_MISSING,
                "resolve",
                "state.json is missing and the evidence does not prove it: " + "; ".join(problems),
                remediation="restore state.json; Sinsekvo rebuilds it only from complete evidence",
                reasons=problems,
            )
        else:
            self.add(
                codes.STATE_MISSING,
                "repair",
                "state.json is missing; the event log, intents and evidence prove it",
                remediation=f"run `sinsekvo run recover {observation.plan_id}`",
            )
        return self.report("unknown", items=items, total=total)

    def clone_item(self, item: PlanItem, *, verified: bool) -> ItemReport:
        return ItemReport(
            item_id=item.id,
            title=item.title,
            status=None,
            stage=None,
            checked=item.checked,
            change_id=item.change_id,
            change_active=item.change_id in self.observation.active,
            archives=self.archive_paths(item.change_id),
            classification="completed" if verified else "pending",
            verified=verified,
        )

    def clone_completion(self, document: PlanDocument) -> bool:
        """A completed plan in a clone: its completion record, its boxes and its archives agree."""
        observation = self.observation
        validation = observation.validation
        metadata = observation.metadata
        completion = None if metadata is None else metadata.completion
        if completion is None or validation is None or validation.digest is None:
            return False
        if observation.runtime_traces:
            return False
        if (completion.digest, completion.digest_version) != (
            validation.digest.value,
            validation.digest.version,
        ):
            return False
        return all(
            item.checked
            and item.change_id not in observation.active
            and len(observation.archives_of(item.change_id)) == 1
            for item in document.plan.items
        )

    # Locks, events, runs and provenance

    def lock_findings(self) -> None:
        observation = self.observation
        ownership = observation.ownership
        if ownership is None:
            return
        record = observation.lock.record
        if ownership.verdict == "inactive" and record is not None:
            plan_id = record.plan_id or observation.plan_id
            self.add(
                codes.LOCK_ABANDONED,
                "repair",
                f"the repository lock {record.lock_id} of {lock_subject(record)} was left "
                f"behind: {ownership.reason}",
                remediation=f"run `sinsekvo run recover {plan_id}` or invoke Apply again",
                lockId=record.lock_id,
            )
        elif ownership.verdict == "ambiguous":
            lock_id = None if record is None else record.lock_id
            self.add(
                codes.LOCK_OWNERSHIP_AMBIGUOUS,
                "confirm",
                f"the ownership of the repository lock cannot be established: {ownership.reason}",
                remediation=(
                    "remove the unreadable lock file by hand"
                    if lock_id is None
                    else f"once the holder is known to be gone, pass `--take-over-lock {lock_id}`"
                ),
                lockId=lock_id,
                option="--take-over-lock",
            )

    def run_holder_alive(self, state: PlanState) -> bool:
        """Whether the state's active run holds the lock and its owner is not proven gone."""
        observation = self.observation
        record = observation.lock.record
        ownership = observation.ownership
        run = state.run
        return (
            run is not None
            and record is not None
            and ownership is not None
            and record.kind == "run"
            and record.plan_id == state.plan_id
            and record.run_id == run.run_id
            and ownership.verdict in ("live", "ambiguous")
        )

    def state_findings(self, state: PlanState) -> None:
        observation = self.observation
        gap = event_gap(state, observation.last_event)
        if gap == "missing":
            self.add(
                codes.EVENTS_MISSING,
                "repair",
                f"the event of state revision {state.state_revision} is missing from the log",
                remediation="the next state-changing command appends it from the state",
            )
        elif gap == "inconsistent":
            self.add(
                codes.EVENTS_INCONSISTENT,
                "resolve",
                f"the event log does not match the state at revision {state.state_revision}",
                remediation="inspect the event log and the state; Sinsekvo never rewrites either",
            )
        if state.run is not None and not self.run_holder_alive(state):
            self.add(
                codes.RUN_INTERRUPTED,
                "repair",
                f"run {state.run.run_id} is recorded as active, but no live lock holds it",
                remediation="invoke Apply again; `sinsekvo run start` ends it and continues",
                runId=state.run.run_id,
            )
        current = observation.provenance
        if state.runs and state.status not in ("completed", "archived") and current is not None:
            previous = snapshot_of(state.runs[-1])
            differences = snapshot_differences(previous, current)
            if differences:
                digest = current.digest()
                self.add(
                    codes.PROVENANCE_CHANGED,
                    "confirm",
                    "the routing, configuration or managed assets changed since run "
                    f"{state.runs[-1].run_id}: " + "; ".join(differences),
                    remediation=f"review the change, then pass `--acknowledge-provenance {digest}`",
                    differences=differences,
                    provenanceDigest=digest,
                    option="--acknowledge-provenance",
                )

    def approval(self, state: PlanState) -> ApprovalComparison:
        validation = self.observation.validation
        if validation is None or validation.digest is None:
            return "none"
        digest = validation.digest
        comparison = check_approval(state, digest)
        if comparison == "missing":
            if state.status not in ("completed", "archived"):
                self.add(
                    codes.APPROVAL_MISSING,
                    "review",
                    f"the plan has no current approval; its digest is {digest.value}",
                    remediation=(
                        f"review the plan, then run `sinsekvo plan approve {state.plan_id} "
                        f"--digest {digest.value}`"
                    ),
                    currentDigest=digest.value,
                )
        elif comparison == "differs" and state.status in ("completed", "archived"):
            approved = state.approval.digest if state.approval is not None else None
            self.add(
                codes.APPROVAL_DIGEST_MISMATCH,
                "resolve",
                f"the accepted plan was edited after completion: accepted {approved}, current "
                f"{digest.value}; a completed plan is final and is never reopened",
                remediation="restore the accepted content of the plan; add new work as a new plan",
                approvedDigest=approved,
                currentDigest=digest.value,
            )
        elif comparison == "differs":
            approved = state.approval.digest if state.approval is not None else None
            self.add(
                codes.APPROVAL_DIGEST_MISMATCH,
                "review",
                f"the plan no longer matches its approval: approved {approved}, current "
                f"{digest.value}",
                remediation=(
                    f"review the edit, then run `sinsekvo plan approve {state.plan_id} "
                    f"--digest {digest.value}`"
                ),
                approvedDigest=approved,
                currentDigest=digest.value,
            )
        return comparison

    # Items

    def item(self, state: PlanState, item: PlanItem) -> ItemReport:
        observation = self.observation
        record = state.items.get(item.id)
        change_id = item.change_id if record is None else record.change_id
        active = change_id in observation.active
        archives = observation.archives_of(change_id)
        paths = self.archive_paths(change_id)
        if record is None:
            classification = "pending"
            if item.checked:
                self.unearned_checkmark(item)
            verified = False
        elif record.status == "completed":
            classification = self.completed_item(item, record, active, paths)
            verified = classification == "completed" and item.checked
        else:
            classification = self.open_item(item, record, active, archives, paths)
            if item.checked and classification != codes.ITEM_ARCHIVED_UNRECORDED:
                self.unearned_checkmark(item)
            verified = False
        return ItemReport(
            item_id=item.id,
            title=item.title,
            status=None if record is None else record.status,
            stage=None if record is None else record.stage,
            checked=item.checked,
            change_id=change_id,
            change_active=active,
            archives=paths,
            classification=classification,
            verified=verified,
            record=record,
        )

    def unearned_checkmark(self, item: PlanItem) -> None:
        self.add(
            codes.CHECKBOX_WITHOUT_COMPLETION,
            "resolve",
            f"item `{item.id}` is checked, but the state does not record it as completed",
            item_id=item.id,
            remediation=(
                "uncheck the box; a checkmark without completion evidence never skips work"
            ),
        )

    def copies_conflict(
        self, item_id: str, change_id: str, active: bool, paths: tuple[str, ...]
    ) -> str | None:
        observation = self.observation
        if active and paths:
            active_path = observation.relative(
                observation.workspace.openspec_dir / "changes" / change_id
            )
            self.add(
                codes.ITEM_ACTIVE_AND_ARCHIVED,
                "resolve",
                f"change `{change_id}` is both active ({active_path}) and archived "
                f"({', '.join(paths)})",
                item_id=item_id,
                remediation="decide which copy is authoritative and remove the other",
                active=active_path,
                archives=list(paths),
            )
            return codes.ITEM_ACTIVE_AND_ARCHIVED
        if len(paths) > 1:
            self.add(
                codes.ITEM_ARCHIVE_AMBIGUOUS,
                "resolve",
                f"{len(paths)} archives carry change `{change_id}`: {', '.join(paths)}",
                item_id=item_id,
                remediation="keep exactly one archive of the change",
                archives=list(paths),
            )
            return codes.ITEM_ARCHIVE_AMBIGUOUS
        return None

    def completed_item(
        self, item: PlanItem, record: ItemState, active: bool, paths: tuple[str, ...]
    ) -> str:
        conflict = self.copies_conflict(item.id, record.change_id, active, paths)
        if conflict is not None:
            return conflict
        problems: list[str] = []
        recorded = record.archive_path
        if recorded is None or paths != (recorded,):
            problems.append(
                f"its recorded archive {recorded} is not the single archive of its change"
            )
        elif self.full:
            problems += self.completed_evidence_problems(record, recorded)
        if problems:
            self.add(
                codes.ITEM_COMPLETION_CONTRADICTED,
                "resolve",
                f"completed item `{item.id}` is contradicted by the repository: "
                + "; ".join(problems),
                item_id=item.id,
                remediation="investigate the archive and the evidence; the item is never reapplied",
                problems=problems,
            )
            return codes.ITEM_COMPLETION_CONTRADICTED
        if not item.checked:
            self.add(
                codes.CHECKBOX_MISSING,
                "repair",
                f"item `{item.id}` is completed but its box in plan.md is unchecked",
                item_id=item.id,
                remediation=(
                    f"invoke Apply again or run `sinsekvo run recover {self.observation.plan_id}`"
                ),
            )
        self.check_stages(item)
        return "completed"

    def check_stages(self, item: PlanItem) -> None:
        """A completed item's ``Stages`` section must equal the section rendered from its records.

        A missing section is no finding; under an approval of digest version 1 the
        section is part of the approved bytes, and nothing is compared.
        """
        observation = self.observation
        validation = observation.validation
        document = observation.document
        state = observation.state
        if item.stages_range is None or validation is None or document is None or state is None:
            return
        if validation.digest is None or validation.digest.version < 2:
            return
        rendered = completed_section(document, state, item.id)
        start, end = item.stages_range
        if rendered is None or document.source[start:end] == rendered:
            return
        self.add(
            codes.STAGES_MISMATCH,
            "repair",
            f"the Stages section of completed item `{item.id}` differs from its records",
            item_id=item.id,
            remediation=(f"invoke Apply again or run `sinsekvo run recover {observation.plan_id}`"),
        )

    def completed_evidence_problems(self, record: ItemState, recorded: str) -> list[str]:
        observation = self.observation
        verification = record.verification
        if verification is None:
            return ["no verification is recorded"]
        problems = []
        if current_digest(observation.paths, verification.evidence) != verification.evidence.digest:
            problems.append(
                f"verification evidence {verification.evidence.path} changed or is gone"
            )
        # The recorded path equals the relative path of an archive directory found on disk.
        archive = observation.workspace.layout.root / recorded
        if change_part(archive) != verification.fingerprint.change:
            problems.append(f"{recorded} differs from the verified change")
        return problems

    def open_item(
        self,
        item: PlanItem,
        record: ItemState,
        active: bool,
        archives: tuple[Any, ...],
        paths: tuple[str, ...],
    ) -> str:
        conflict = self.copies_conflict(item.id, record.change_id, active, paths)
        if conflict is not None:
            return conflict
        if record.status == "blocked":
            return "blocked"
        if len(paths) == 1 and not active:
            match = match_archive(self.observation, item.id, record, full=self.full)
            if match.matched:
                self.add(
                    codes.ITEM_ARCHIVED_UNRECORDED,
                    "repair",
                    f"change `{record.change_id}` of item `{item.id}` was archived as {match.path} "
                    "before the transition recorded it",
                    item_id=item.id,
                    remediation="invoke Apply again; recovery records the completion",
                    archivePath=match.path,
                )
                return codes.ITEM_ARCHIVED_UNRECORDED
            self.add(
                codes.ITEM_ARCHIVE_UNVERIFIED,
                "resolve",
                f"archive {match.path} of item `{item.id}` cannot be verified: "
                + "; ".join(match.reasons),
                item_id=item.id,
                remediation="investigate the archive; completion is never inferred from a name",
                archivePath=match.path,
                reasons=list(match.reasons),
            )
            return codes.ITEM_ARCHIVE_UNVERIFIED
        if active:
            self.stale_verification(item, record)
            return "in_progress"
        created = "propose" in record.checkpoints or record.stage in _CREATED_STAGES
        if created:
            self.add(
                codes.ITEM_CHANGE_MISSING,
                "resolve",
                f"change `{record.change_id}` of item `{item.id}` was created but is neither "
                "active nor archived",
                item_id=item.id,
                remediation="restore the change; Sinsekvo never creates a replacement silently",
            )
            return codes.ITEM_CHANGE_MISSING
        return "pending"

    def stale_verification(self, item: PlanItem, record: ItemState) -> None:
        verification = record.verification
        if (
            not self.full
            or record.stage != "archive"
            or record.status != "running"
            or verification is None
            or open_attempt(record.attempts, "archive") is not None
        ):
            return
        observation = self.observation
        workspace = observation.workspace
        reasons = []
        if current_digest(observation.paths, verification.evidence) != verification.evidence.digest:
            reasons.append(f"evidence {verification.evidence.path} changed or disappeared")
        change_dir = workspace.openspec_dir / "changes" / record.change_id
        current = compute_fingerprint(workspace.layout.root, workspace.openspec_dir, change_dir)
        reasons += [
            f"{part} changed" for part in differing_parts(verification.fingerprint, current)
        ]
        if reasons:
            self.add(
                codes.VERIFICATION_STALE,
                "repair",
                f"the passed verification of item `{item.id}` is stale: " + "; ".join(reasons),
                item_id=item.id,
                remediation=(
                    "recovery returns the item to Verify; it is never archived on stale evidence"
                ),
                reasons=reasons,
            )

    # Final stage, completion and the terminal states

    def final_findings(self, state: PlanState, document: PlanDocument) -> None:
        if not self.full or state.status in ("completed", "archived"):
            return
        pending = pending_acceptance(self.observation, state, document)
        if pending is not None and pending.ready:
            self.add(
                codes.ACCEPTANCE_UNRECORDED,
                "repair",
                "final acceptance was decided but the state does not record it",
                remediation="invoke Apply again; recovery records the completion",
            )

    def confirmed(self, state: PlanState, items: tuple[ItemReport, ...]) -> bool:
        if state.status not in ("completed", "archived") or state.final.status != "completed":
            return False
        if not all(item.verified for item in items):
            return False
        metadata = self.observation.metadata
        completion = None if metadata is None else metadata.completion
        approval = state.approval
        return (
            completion is not None
            and approval is not None
            and completion.completed_at == state.completed_at
            and completion.digest == approval.digest
        )

    def terminal_findings(self, state: PlanState, confirmed: bool) -> None:
        observation = self.observation
        if state.status not in ("completed", "archived"):
            return
        metadata = observation.metadata
        if observation.metadata_error is not None:
            self.add(
                codes.METADATA_INVALID,
                "resolve",
                f"metadata.json cannot be read: {observation.metadata_error}",
                remediation="repair metadata.json by hand",
            )
        elif metadata is None or metadata.completion is None:
            self.add(
                codes.COMPLETION_RECORD_MISSING,
                "repair",
                "the state records final acceptance, but metadata.json has no completion record",
                remediation="invoke Apply again or run `sinsekvo run recover`",
            )
        else:
            completion = metadata.completion
            approval = state.approval
            if completion.completed_at != state.completed_at or (
                approval is not None and completion.digest != approval.digest
            ):
                self.add(
                    codes.COMPLETION_RECORD_MISMATCH,
                    "resolve",
                    f"the completion record ({completion.completed_at}, {completion.digest}) "
                    f"differs from the state ({state.completed_at})",
                    remediation="repair metadata.json by hand",
                )
        if state.status == "archived":
            self.archive_pending(
                "the state records the plan as archived, but its directory is still in "
                "sinsekvo/plans/"
            )
        elif PLAN_ARCHIVE_INTENT in observation.intents:
            self.archive_pending("an archive of the plan was started but not recorded")
        elif observation.workspace.loaded.config.execution.archive_plan_automatically and confirmed:
            self.add(
                codes.ARCHIVE_POLICY_PENDING,
                "repair",
                "the automatic archive policy is enabled and the completed plan is not archived",
                remediation="invoke Apply again or run `sinsekvo run recover`",
            )

    def archive_pending(self, message: str) -> None:
        observation = self.observation
        destination = _archive_destination(observation)
        target = None if destination is None else _contained(observation, destination)
        if target is not None and target.exists():
            self.add(
                codes.ARCHIVE_PENDING,
                "resolve",
                f"{message}; the plan directory and its destination {destination} both exist",
                remediation="decide which directory is authoritative and remove the other",
                destination=destination,
            )
            return
        self.add(
            codes.ARCHIVE_PENDING,
            "repair",
            message,
            remediation=f"run `sinsekvo archive {observation.plan_id}`",
            destination=destination,
        )

    def derived_status(self, state: PlanState) -> str:
        if state.status == "running":
            return "running" if self.run_holder_alive(state) else "interrupted"
        if state.status == "archived":
            return "completed"
        return state.status


def _contained(observation: Observation, relative: str) -> Path | None:
    """A repository-relative path read from a record, or ``None`` if it leaves the repository."""
    try:
        return resolve_within(observation.workspace.layout.root, relative)
    except InvalidInputError:
        return None


def _archive_destination(observation: Observation) -> str | None:
    """Where an interrupted archive of the plan was going, as its intent or state records."""
    state = observation.state
    if state is not None and state.archive is not None:
        return state.archive.path
    if PLAN_ARCHIVE_INTENT not in observation.intents:
        return None
    try:
        intent = read_intent(
            observation.paths,
            observation.relative(observation.paths.intents_dir / PLAN_ARCHIVE_INTENT),
        )
    except (OSError, ValueError):
        return None
    destination = intent.pre_operation.get("destination")
    return destination if isinstance(destination, str) else None


def reconcile(observation: Observation, depth: Depth = "full") -> Report:
    """Classify every difference between the plan's records and the repository."""
    return _Engine(observation, depth).run()

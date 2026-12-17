"""Building a plan of many items, with the records a completed run leaves, in seconds.

Driving hundreds of items through the simulated agent takes far too long for
the suite, so this builder writes the same records directly, in the order and
shape the engine writes them: the plan is approved by the package's own
approval, and for each completed item it creates the OpenSpec change, the
source file, every stage's evidence and intent, the verification fingerprint,
the merged base specification and the archive, the completion intent and the
checked box. With every item completed it adds the final verification, the
report, the completion intent and the completion record. Every digest,
fingerprint and marker comes from the package's own functions; nothing is
copied from a recorded run.

The state is assembled as one document and its events are written at the end,
because copying a multi-megabyte state for each of thousands of transitions is
what makes driving a large plan slow. Each transition still advances the
revision by one and has its own event, as the engine's transitions do.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sinsekvo.core.clock import format_timestamp
from sinsekvo.execution.approval import approve_plan, item_definition_digest
from sinsekvo.execution.bookkeeping import close_attempt
from sinsekvo.execution.completion import (
    completed_section,
    record_plan_completion,
    write_completion_intent,
    write_final_intent,
)
from sinsekvo.execution.plan_access import Workspace, validate_with_state
from sinsekvo.execution.provenance import current_routing, current_snapshot
from sinsekvo.persistence.events import (
    Event,
    TransitionType,
    event_for,
    new_transition,
    serialize_event,
)
from sinsekvo.persistence.intents import Operation, stage_intent_name, write_intent
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Attempt,
    Baseline,
    Checkpoint,
    EvidenceRef,
    FinalState,
    ItemStage,
    ItemState,
    PlanState,
    Provenance,
    RunRecord,
    StageName,
    Verification,
    end_active_run,
    load_state,
    save_state,
)
from sinsekvo.plans.completion import marker_and_stages_update, write_marker_and_stages
from sinsekvo.plans.models import PlanDocument, PlanItem
from sinsekvo.verification.evidence import load_evidence
from sinsekvo.verification.fingerprint import (
    FINGERPRINT_VERSION,
    Fingerprint,
    change_part,
    compute_fingerprint,
    source_part,
    specs_part,
)
from tests.fixtures.engine import commit_all, write_demo_plan
from tests.fixtures.evidence import check_run, criteria_met, evidence_document, write_evidence
from tests.fixtures.plans import chained_items

STARTED_AT = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
STAGES: tuple[StageName, ...] = ("explore", "propose", "apply", "verify", "archive")
_NEXT_STAGE: dict[str, ItemStage] = {
    "explore": "propose",
    "propose": "apply",
    "apply": "verify",
    "verify": "archive",
}
_INTENT_OPERATIONS: dict[str, Operation] = {
    "propose": "create-change",
    "apply": "implement-change",
    "archive": "archive-change",
}


@dataclass(frozen=True)
class LargePlan:
    """A built plan: where it is and how many of its items are completed."""

    repo: Path
    plan_id: str
    items: int
    completed: int

    @property
    def accepted(self) -> bool:
        return self.completed == self.items


@dataclass
class _Assembly:
    """The state under construction, its pending events and the clock of its transitions."""

    workspace: Workspace
    paths: RuntimePaths
    state: PlanState
    now: datetime
    document: PlanDocument
    events: list[Event] = field(default_factory=list)
    # The specs part so far: each archive adds one capability, so it is never walked again.
    specs: dict[str, str] = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return self.workspace.layout.root

    @property
    def stamp(self) -> str:
        return format_timestamp(self.now)

    @property
    def run_id(self) -> str:
        assert self.state.run is not None
        return self.state.run.run_id

    def tick(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def transition(
        self, kind: TransitionType, *, item_id: str | None, data: dict[str, Any]
    ) -> None:
        """Record one transition: the next revision, its ``lastTransition`` and its event."""
        at = self.tick()
        run_id = None if self.state.run is None else self.state.run.run_id
        transition = new_transition(kind, at, run_id=run_id, item_id=item_id, data=data)
        self.state.state_revision += 1
        self.state.last_transition = transition
        self.state.updated_at = max(self.state.updated_at, transition.at)
        self.events.append(event_for(self.state.plan_id, self.state.state_revision, transition))

    def provenance(self, stage: StageName) -> Provenance:
        assert self.state.run is not None
        route = self.state.run.routing[stage]
        return Provenance(
            worker=route.worker,
            requested_model=route.model,
            requested_effort=route.effort,
            observed_model=None,
            observed_effort=None,
            config_digest=self.state.run.config_digest,
        )

    def evidence(self, item_id: str | None, stage: StageName, **members: Any) -> EvidenceRef:
        """Write the passed evidence of attempt 1 and accept it as the engine does."""
        name = self.paths.evidence_path(item_id, stage, 1).name
        document = evidence_document(
            plan_id=self.state.plan_id, item_id=item_id, stage=stage, attempt=1, **members
        )
        relative = write_evidence(self.root, self.state.plan_id, name, document)
        return load_evidence(self.paths, relative).ref

    def checks(self, configured: list[list[str]]) -> list[dict[str, Any]]:
        return [check_run(argv) for argv in configured]

    def start(self, target: ItemState | FinalState, item_id: str | None, stage: StageName) -> None:
        intent = None
        if item_id is not None and stage in _INTENT_OPERATIONS:
            intent = self.stage_intent(item_id, stage)
        data = {
            "target": "final" if item_id is None else "item",
            "stage": stage,
            "outcome": "started",
            "attempt": 1,
            "intent": intent,
        }
        self.transition("stage.started", item_id=item_id, data=data)
        target.attempts.append(
            Attempt(
                stage=stage,
                number=1,
                run_id=self.run_id,
                approval_digest=self.approval_digest,
                started_at=self.stamp,
                finished_at=None,
                result="open",
                reason=None,
                evidence=None,
                intent=intent,
                provenance=self.provenance(stage),
            )
        )
        target.status = "running"
        if stage == "propose" and isinstance(target, ItemState):
            target.change_owned = True

    def close(
        self, target: ItemState | FinalState, stage: StageName, evidence: EvidenceRef
    ) -> None:
        assert self.state.run is not None
        route = self.state.run.routing[stage]
        close_attempt(
            target,
            stage,
            1,
            self.now,
            "passed",
            None,
            observed_model=route.model,
            observed_effort=route.effort,
        ).evidence = evidence
        target.checkpoints[stage] = Checkpoint(attempt=1, at=self.stamp, evidence=evidence)

    @property
    def approval_digest(self) -> str:
        assert self.state.approval is not None
        return self.state.approval.digest

    def stage_intent(self, item_id: str, stage: StageName) -> str:
        record = self.state.items[item_id]
        change_id = record.change_id
        if stage == "propose":
            pre_operation: dict[str, Any] = {"changeActive": False, "archives": []}
        elif stage == "apply":
            pre_operation = {"tasks": {"total": 1, "complete": 0, "remaining": 1}}
        else:
            assert record.verification is not None
            pre_operation = {
                "activeChanges": [change_id],
                "archives": sorted(path.name for path in self.archive_dir.iterdir()),
                "verifiedFingerprint": record.verification.fingerprint.model_dump(
                    mode="json", by_alias=True
                ),
                "verificationEvidence": record.verification.evidence.model_dump(mode="json"),
            }
        return write_intent(
            self.paths,
            stage_intent_name(item_id, stage, 1),
            operation=_INTENT_OPERATIONS[stage],
            plan_digest=self.approval_digest,
            item_id=item_id,
            change_id=change_id,
            stage=stage,
            attempt=1,
            run_id=self.run_id,
            at=self.now,
            pre_operation=pre_operation,
        )

    @property
    def archive_dir(self) -> Path:
        return self.workspace.openspec_dir / "changes" / "archive"

    def change_dir(self, change_id: str) -> Path:
        return self.workspace.openspec_dir / "changes" / change_id

    # The work of each stage, as the simulated agent and the fake OpenSpec do it

    def propose(self, item_id: str, change_id: str) -> None:
        change = self.change_dir(change_id)
        change.mkdir(parents=True)
        (change / ".openspec.yaml").write_text(
            f"schema: spec-driven\ncreated: {self.now.date().isoformat()}\n", encoding="utf-8"
        )
        (change / "proposal.md").write_text(
            f"## Why\n\nItem {item_id} needs its behavior.\n\n## What Changes\n\n- Add it\n",
            encoding="utf-8",
        )
        (change / "design.md").write_text(f"# Design\n\nItem {item_id}.\n", encoding="utf-8")
        spec = change / "specs" / f"cap-{item_id}" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(f"## ADDED Requirements\n\n{_requirement(item_id)}", encoding="utf-8")
        (change / "tasks.md").write_text(
            f"## 1. Item {item_id}\n\n- [ ] 1.1 Implement it\n", encoding="utf-8"
        )

    def implement(self, item_id: str, change_id: str) -> None:
        source = self.root / "src" / f"item_{item_id}.txt"
        source.parent.mkdir(exist_ok=True)
        source.write_text(f"Implementation of item {item_id}, pass 1.\n", encoding="utf-8")
        tasks = self.change_dir(change_id) / "tasks.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("- [ ]", "- [x]"))

    def fingerprint(self, change_id: str) -> Fingerprint:
        """What ``compute_fingerprint`` returns for the change, with the specs part accumulated."""
        openspec_dir = self.workspace.openspec_dir
        return Fingerprint(
            version=FINGERPRINT_VERSION,
            source=source_part(self.root, openspec_dir),
            change=change_part(self.change_dir(change_id)),
            specs=dict(self.specs),
        )

    def archive(self, item_id: str, change_id: str) -> str:
        """Merge the delta of a new capability into the base specifications and move the change."""
        merged = self.workspace.openspec_dir / "specs" / f"cap-{item_id}" / "spec.md"
        merged.parent.mkdir(parents=True)
        merged.write_text(
            f"# cap-{item_id} Specification\n\n## Purpose\n\nTBD - created by archiving change "
            f"{change_id}. Update Purpose after archive.\n\n## Requirements\n\n"
            + _requirement(item_id),
            encoding="utf-8",
        )
        capability = merged.parent.name
        self.specs.update(
            {f"{capability}/{path}": digest for path, digest in specs_part(merged.parent).items()}
        )
        target = self.archive_dir / f"{self.now.date().isoformat()}-{change_id}"
        self.change_dir(change_id).rename(target)
        return self.workspace.layout.relative(target)

    def tick_box(self, item_id: str) -> None:
        """Check the item's box and insert its ``Stages`` section, as item completion does."""
        section = completed_section(self.document, self.state, item_id)
        assert section is not None
        updated = marker_and_stages_update(self.document, item_id, section)
        write_marker_and_stages(self.document, item_id, section)
        self.document = _after_insertion(self.document, item_id, updated, section)


def _after_insertion(
    document: PlanDocument, item_id: str, updated: bytes, section: bytes
) -> PlanDocument:
    """The document after ``section`` was inserted at the end of ``item_id``, without a parse.

    The completed item is checked and holds the section; every later item moves
    by the inserted bytes and lines. A parse of each version would make building
    a 300-item plan quadratic; ``run reconcile`` in the tests parses the result.
    """
    shift = len(section)
    lines = section.count(b"\n") or section.count(b"\r")
    items = []
    at: int | None = None
    for item in document.plan.items:
        if item.id == item_id:
            assert item.end_offset is not None
            at = item.end_offset
            items.append(
                item.model_copy(
                    update={
                        "checked": True,
                        "stages_range": (at, at + shift),
                        "end_offset": at + shift,
                    }
                )
            )
        elif at is not None:
            assert item.end_offset is not None
            items.append(
                item.model_copy(
                    update={
                        "line": item.line + lines,
                        "marker_offset": item.marker_offset + shift,
                        "end_offset": item.end_offset + shift,
                    }
                )
            )
        else:
            items.append(item)
    plan = document.plan.model_copy(update={"items": tuple(items)})
    return PlanDocument(document.path, updated, plan)


def _requirement(item_id: str) -> str:
    return (
        f"### Requirement: Item {item_id} behavior\n"
        f"The system SHALL provide the behavior of item {item_id}.\n\n"
        f"#### Scenario: Item {item_id} works\n- **WHEN** it is used\n- **THEN** it works\n"
    )


def _start_run(assembly: _Assembly) -> None:
    workspace = assembly.workspace
    snapshot = current_snapshot(workspace.layout, workspace.loaded)
    routing = current_routing(workspace.loaded)
    stamp = format_timestamp(assembly.now + timedelta(seconds=1))
    record = RunRecord(
        run_id=str(uuid.uuid4()),
        started_at=stamp,
        ended_at=None,
        end_reason=None,
        config_digest=workspace.loaded.digest,
        routing=routing,
        assets_digest=snapshot.assets_digest,
        skill_versions=dict(snapshot.skill_versions),
        acknowledged_provenance=None,
    )
    baseline = Baseline(recorded_at=stamp, clean=True, approved_by=None, entries=[])
    state = assembly.state
    state.run = record
    assembly.transition(
        "run.started",
        item_id=None,
        data={
            "routing": {stage: route.model_dump(mode="json") for stage, route in routing.items()},
            "configDigest": record.config_digest,
            "assetsDigest": record.assets_digest,
            "skillVersions": dict(record.skill_versions),
            "provenanceDigest": snapshot.digest(),
            "acknowledgedProvenance": None,
            "baseline": baseline.model_dump(mode="json", by_alias=True),
            "resumedTargets": [],
        },
    )
    state.baseline = baseline
    state.runs.append(record.model_copy(deep=True))
    state.status = "running"


def _complete_item(assembly: _Assembly, item: PlanItem) -> None:
    state = assembly.state
    record = state.items[item.id]
    change_id = record.change_id
    item_checks = [list(argv) for argv in assembly.workspace.loaded.config.verification.item_checks]
    archive_path = ""
    for stage in STAGES:
        assembly.start(record, item.id, stage)
        if stage == "propose":
            assembly.propose(item.id, change_id)
        elif stage == "apply":
            assembly.implement(item.id, change_id)
        elif stage == "archive":
            archive_path = assembly.archive(item.id, change_id)
        if stage == "explore":
            evidence = assembly.evidence(item.id, stage, scopeConflicts=[], references=[])
        elif stage == "verify":
            fingerprint = assembly.fingerprint(change_id)
            evidence = assembly.evidence(
                item.id,
                stage,
                checks=assembly.checks(item_checks),
                criteria=criteria_met(item.criteria),
                fingerprint=fingerprint.model_dump(mode="json"),
                review="The implementation follows the prompt.",
            )
        else:
            evidence = assembly.evidence(item.id, stage)
        if stage != "archive":
            assembly.transition(
                "stage.passed",
                item_id=item.id,
                data={
                    "target": "item",
                    "stage": stage,
                    "outcome": "passed",
                    "attempt": 1,
                    "evidence": evidence.path,
                    "nextStage": _NEXT_STAGE[stage],
                },
            )
            assembly.close(record, stage, evidence)
            record.stage = _NEXT_STAGE[stage]
            if stage == "verify":
                record.verification = Verification(
                    attempt=1, evidence=evidence, fingerprint=fingerprint
                )
            continue
        write_completion_intent(
            assembly.paths, state, item.id, archive_path, assembly.now, item.marker_offset, False
        )
        assembly.transition(
            "item.completed",
            item_id=item.id,
            data={
                "target": "item",
                "stage": "archive",
                "outcome": "passed",
                "attempt": 1,
                "evidence": evidence.path,
                "archivePath": archive_path,
            },
        )
        assembly.close(record, stage, evidence)
        record.status = "completed"
        record.stage = "done"
        record.archive_path = archive_path
        record.completed_at = assembly.stamp
        record.definition_digest = item_definition_digest(item)
        assembly.tick_box(item.id)


def _accept(assembly: _Assembly, plan_id: str) -> None:
    state = assembly.state
    workspace = assembly.workspace
    plan = assembly.document.plan
    final = state.final
    assembly.start(final, None, "verify")
    report = workspace.layout.plans_dir / plan_id / "report.md"
    report.write_text("# Final report\n\nEvery criterion was verified.\n", encoding="utf-8")
    fingerprint = compute_fingerprint(assembly.root, workspace.openspec_dir, None)
    assert fingerprint.specs == assembly.specs, "the accumulated specs part is incomplete"
    final_checks = [list(argv) for argv in workspace.loaded.config.verification.final_checks]
    evidence = assembly.evidence(
        None,
        "verify",
        checks=assembly.checks(final_checks),
        criteria=criteria_met(plan.criteria),
        fingerprint=fingerprint.model_dump(mode="json"),
        review="The implementation follows the prompt.",
    )
    write_final_intent(
        workspace, assembly.paths, state, evidence.model_dump(mode="json"), assembly.now
    )
    assembly.transition(
        "plan.completed",
        item_id=None,
        data={
            "target": "final",
            "stage": "verify",
            "outcome": "passed",
            "attempt": 1,
            "evidence": evidence.path,
            "report": "report.md",
        },
    )
    assembly.close(final, "verify", evidence)
    final.status = "completed"
    final.stage = "done"
    state.status = "completed"
    state.completed_at = assembly.stamp
    digest = validate_with_state(workspace, plan_id, state).digest
    record_plan_completion(workspace, plan_id, digest, assembly.now)


def _end_run(assembly: _Assembly) -> None:
    accepted = assembly.state.status == "completed"
    assembly.transition("run.released" if accepted else "run.paused", item_id=None, data={})
    end_active_run(assembly.state, assembly.stamp, "released" if accepted else "paused")
    if assembly.state.status == "running":
        assembly.state.status = "paused"


def build_large_plan(
    repo: Path,
    items: int,
    completed: int,
    *,
    plan_id: str = "demo",
    started_at: datetime = STARTED_AT,
) -> LargePlan:
    """Write, approve and, for ``completed`` > 0, complete a plan of ``items`` chained items.

    ``repo`` is an initialized repository. The first ``completed`` items are
    completed by one run; with ``completed == items`` the plan is accepted and
    the run released, otherwise the run is paused before the next item starts.
    """
    if not 0 <= completed <= items:
        raise ValueError(f"cannot complete {completed} of {items} items")
    write_demo_plan(repo, chained_items(items, plan_id), plan_id=plan_id)
    commit_all(repo, "plan")
    workspace = Workspace.discover(repo)
    digest = validate_with_state(workspace, plan_id, None).digest
    approve_plan(workspace, plan_id, digest.value, started_at)
    if completed == 0:
        return LargePlan(repo, plan_id, items, completed)
    paths = workspace.runtime(plan_id)
    state = load_state(paths)
    assert state is not None
    document = validate_with_state(workspace, plan_id, state).document
    assembly = _Assembly(workspace, paths, state, started_at, document)
    _start_run(assembly)
    for item in document.plan.items[:completed]:
        current = assembly.document.plan.item(item.id)
        assert current is not None
        _complete_item(assembly, current)
    if completed == items:
        _accept(assembly, plan_id)
    _end_run(assembly)
    save_state(paths, assembly.state)
    with paths.events.open("ab") as log:
        log.write(b"".join(serialize_event(event) for event in assembly.events))
    return LargePlan(repo, plan_id, items, completed)

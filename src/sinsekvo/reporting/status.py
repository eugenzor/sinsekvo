"""``sinsekvo status``: where one plan stands, from its records and the repository.

The view keeps what ``state.json`` records (``persisted``) apart from what
reconciliation found in the repository (``drift``); a finding never alters a
persisted value. It writes nothing, takes no lock and starts no OpenSpec
program, so it works while a run holds the lock.
"""

from dataclasses import dataclass
from typing import Any

from sinsekvo.execution.plan_access import Workspace
from sinsekvo.persistence.state import FinalState, ItemState, PlanState
from sinsekvo.reconcile.engine import ItemReport, Report, reconcile
from sinsekvo.reconcile.findings import Finding
from sinsekvo.reconcile.observe import observe
from sinsekvo.reporting.terminal import choose, printable

TITLE_COLUMN = 23

_STAGE_ACTIONS = {
    "explore": "explore the item and record what the exploration found.",
    "propose": "create the owned OpenSpec change.",
    "apply": "finish the owned OpenSpec change and verify acceptance.",
    "verify": "verify the implementation against the acceptance criteria.",
    "archive": "archive the verified OpenSpec change.",
}


@dataclass(frozen=True)
class NextAction:
    code: str
    message: str

    def to_json(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def _dump(record: Any) -> Any:
    return None if record is None else record.model_dump(mode="json", by_alias=True)


def _blockers(state: PlanState | None) -> list[dict[str, Any]]:
    if state is None:
        return []
    targets: list[tuple[str | None, ItemState | FinalState]] = list(state.items.items())
    targets.append((None, state.final))
    return [
        {
            "target": "final" if item_id is None else "item",
            "itemId": item_id,
            "stage": target.blocker.stage,
            "code": target.blocker.code,
            "message": target.blocker.message,
            "at": target.blocker.at,
        }
        for item_id, target in targets
        if target.blocker is not None
    ]


def _first_open(report: Report) -> ItemReport | None:
    return next(
        (item for item in report.items if item.status != "completed" and item.status != "blocked"),
        None,
    )


def next_action(report: Report, blockers: list[dict[str, Any]]) -> NextAction:
    """The one next action, chosen in a fixed order."""
    plan_id = report.plan_id
    state = report.state
    first: Finding | None = next((f for f in report.findings if f.action == "resolve"), None)
    if first is not None:
        fix = f" ({first.remediation})" if first.remediation else ""
        return NextAction(first.code, f"resolve [{first.code}]: {first.message}{fix}")
    if report.status == "archived":
        return NextAction("none", "nothing; the initiative is archived.")
    if report.status == "exploring":
        return NextAction("propose", "write plan.md from the exploration, then review it.")
    validation = report.observation.validation
    digest = None if validation is None or validation.digest is None else validation.digest.value
    if digest is not None and report.approval != "matches" and not report.completion_confirmed:
        return NextAction(
            "approve",
            f"review the plan, then run `sinsekvo plan approve {plan_id} --digest {digest}`.",
        )
    confirm = next((f for f in report.findings if f.action == "confirm"), None)
    if confirm is not None:
        return NextAction(confirm.code, f"confirm [{confirm.code}]: {confirm.remediation}.")
    if report.with_action("repair") or report.status == "interrupted":
        return NextAction(
            "repair",
            f"invoke Apply again; `sinsekvo run recover {plan_id}` repairs without starting a run.",
        )
    if blockers:
        blocker = blockers[0]
        target = "the final stage" if blocker["itemId"] is None else f"item {blocker['itemId']}"
        return NextAction(
            blocker["code"],
            f"resolve the blocker of {target} at {blocker['stage']}: "
            f"[{blocker['code']}] {blocker['message']}",
        )
    if report.completion_confirmed or (state is not None and state.status == "completed"):
        return NextAction("archive", f"run `sinsekvo archive {plan_id}`.")
    item = _first_open(report)
    if item is not None:
        stage = item.stage or "explore"
        return NextAction("stage", _STAGE_ACTIONS.get(stage, _STAGE_ACTIONS["explore"]))
    if state is not None and state.final.status != "completed":
        return NextAction("final", "run the final verification of the initiative.")
    return NextAction("none", "nothing to do.")


@dataclass(frozen=True)
class StatusView:
    report: Report
    blockers: list[dict[str, Any]]
    action: NextAction

    @property
    def title(self) -> str | None:
        document = self.report.observation.document
        return None if document is None else document.plan.title

    @property
    def revision(self) -> int | None:
        document = self.report.observation.document
        return None if document is None else document.plan.revision

    def _persisted(self) -> dict[str, Any] | None:
        state = self.report.state
        if state is None:
            return None
        return {
            "status": state.status,
            "stateRevision": state.state_revision,
            "createdAt": state.created_at,
            "updatedAt": state.updated_at,
            "completedAt": state.completed_at,
            "run": _dump(state.run),
            "items": [
                {
                    "itemId": item_id,
                    "status": record.status,
                    "stage": record.stage,
                    "changeId": record.change_id,
                    "attempts": [_dump(attempt) for attempt in record.attempts],
                    "blocker": _dump(record.blocker),
                    "archivePath": record.archive_path,
                    "completedAt": record.completed_at,
                }
                for item_id, record in state.items.items()
            ],
            "final": _dump(state.final),
            "archive": _dump(state.archive),
        }

    def to_json(self) -> dict[str, Any]:
        report = self.report
        state = report.state
        approval = None if state is None else state.approval
        validation = report.observation.validation
        measured = report.status not in ("invalid", "exploring", "unknown")
        return {
            "planId": report.plan_id,
            "title": self.title,
            "status": report.status,
            "planRevision": self.revision,
            "approvedRevision": None if approval is None else approval.plan_revision,
            "approvedDigest": None if approval is None else approval.digest,
            "currentDigest": (
                None if validation is None or validation.digest is None else validation.digest.value
            ),
            "progress": (
                {"completedItems": report.verified, "totalItems": report.total}
                if measured
                else None
            ),
            "completedAt": report.completed_at,
            "archivePath": report.archive_path,
            "items": [
                {
                    "itemId": item.item_id,
                    "title": item.title,
                    "status": item.status or "pending",
                    "stage": item.stage,
                    "checked": item.checked,
                    "classification": item.classification,
                }
                for item in (report.items if measured or report.status == "unknown" else ())
            ],
            "persisted": self._persisted(),
            "drift": [finding.to_json() for finding in report.findings],
            "blockers": self.blockers,
            "archivedChanges": [
                {"itemId": item.item_id, "changeId": item.change_id, "path": record.archive_path}
                for item in report.items
                if (record := item.record) is not None
                and record.status == "completed"
                and record.archive_path is not None
            ],
            "nextAction": self.action.to_json(),
            "diagnostics": (
                []
                if validation is None
                else [d.to_json() for d in validation.diagnostics if d.severity == "error"]
            ),
        }

    def to_text(self) -> list[str]:
        report = self.report
        dash = choose("\N{EM DASH}", "-")
        if self.title is None:
            lines = [f"Plan {report.plan_id}"]
        else:
            lines = [f"{self.title} {dash} revision {self.revision}"]
        state = report.state
        measured = report.status not in ("invalid", "exploring", "unknown")
        if measured and report.total is not None:
            lines.append(f"Progress: {report.verified}/{report.total} items archived")
        approval = None if state is None else state.approval
        lines.append(
            f"Approved: revision {approval.plan_revision}" if approval else "Approved: none"
        )
        lines.append(f"Status: {report.status.upper()}")
        if report.archive_path is not None:
            lines.append(f"Archive: {report.archive_path}")
        rows = [item for item in report.items if item.title is not None]
        if rows and report.status != "invalid":
            width = max(TITLE_COLUMN, *(len(item.title or "") for item in rows))
            lines.append("")
            for item in rows:
                status = (item.status or "pending").upper()
                shown = status
                if item.status in ("running", "blocked") and item.stage:
                    shown = f"{status} / {item.stage.upper()}"
                lines.append(f"{item.item_id} {(item.title or '').ljust(width)}  {shown}")
            if state is not None and (state.final.status != "pending" or state.final.attempts):
                label = "Final verification".ljust(len(rows[0].item_id) + 1 + width)
                lines.append(f"{label}  {state.final.status.upper()}")
        lines += self._sections()
        lines += ["", f"Next action: {self.action.message}"]
        return [printable(line) for line in lines]

    def _sections(self) -> list[str]:
        report = self.report
        sections: list[tuple[str, list[str]]] = []
        attempts = []
        for item in report.items:
            record = item.record
            if record is None or record.status == "completed":
                continue
            current = [a for a in record.attempts if a.stage == record.stage]
            if current:
                attempts.append(
                    f"  {item.item_id} {record.stage}: "
                    + ", ".join(f"#{a.number} {a.result}" for a in current)
                )
        state = report.state
        if state is not None and state.final.attempts and state.final.status != "completed":
            attempts.append(
                "  final verify: "
                + ", ".join(f"#{a.number} {a.result}" for a in state.final.attempts)
            )
        sections.append(("Attempts:", attempts))
        sections.append(
            (
                "Blockers:",
                [
                    f"  {'final' if b['itemId'] is None else b['itemId']} at {b['stage']}: "
                    f"[{b['code']}] {b['message']}"
                    for b in self.blockers
                ],
            )
        )
        validation = report.observation.validation
        if validation is not None and not validation.valid:
            sections.append(("Diagnostics:", [f"  {d.to_text()}" for d in validation.diagnostics]))
        sections.append(
            (
                "Archived OpenSpec changes:",
                [
                    f"  {item.item_id} {record.archive_path}"
                    for item in report.items
                    if (record := item.record) is not None
                    and record.status == "completed"
                    and record.archive_path is not None
                ],
            )
        )
        sections.append(
            (
                "Drift (found in the repository, not recorded in the state):",
                [f"  {finding.to_text()}" for finding in report.findings],
            )
        )
        lines: list[str] = []
        for heading, body in sections:
            if body:
                lines += ["", heading, *body]
        return lines


def plan_status(workspace: Workspace, plan_id: str) -> StatusView:
    """The status of ``plan_id``. Nothing is written or locked."""
    report = reconcile(observe(workspace, plan_id), "full")
    blockers = _blockers(report.state)
    return StatusView(report, blockers, next_action(report, blockers))

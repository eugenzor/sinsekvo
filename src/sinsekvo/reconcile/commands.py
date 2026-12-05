"""``run reconcile``: the read-only report; ``run recover``: the safe repairs under the lock."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sinsekvo.errors import InvalidInputError
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.execution.plan_archive import archive_repair
from sinsekvo.persistence.lock import (
    acquire_or_take_over,
    plan_mutex,
    release,
    state_mutex,
    verify_run_owner,
)
from sinsekvo.persistence.runtime import require_runtime_directory
from sinsekvo.reconcile.engine import Report, reconcile
from sinsekvo.reconcile.observe import observe
from sinsekvo.reconcile.repairs import Repair, apply_repairs


def reconcile_plan(workspace: Workspace, plan_id: str) -> Report:
    """Observe and reconcile ``plan_id`` at full depth. Nothing is written or locked."""
    return reconcile(observe(workspace, plan_id), "full")


def report_lines(report: Report) -> list[str]:
    """The text form: a header and one line per finding."""
    state = report.state
    revision = "no state" if state is None else f"state revision {state.state_revision}"
    total = "?" if report.total is None else str(report.total)
    lines = [
        f"Plan {report.plan_id}: {report.status} ({revision}); "
        f"{report.verified}/{total} items verified; approval {report.approval}"
    ]
    if not report.findings:
        lines.append("No drift found.")
    lines.extend(finding.to_text() for finding in report.findings)
    return lines


@dataclass(frozen=True)
class RecoverResult:
    """What ``run recover`` reports: the repairs it applied and the findings that remain."""

    repairs: tuple[Repair, ...]
    report: Report

    @property
    def blocked(self) -> bool:
        return bool(self.report.blocking)

    def to_json(self) -> dict[str, Any]:
        state = self.report.state
        return {
            "planId": self.report.plan_id,
            "status": self.report.status,
            "stateRevision": None if state is None else state.state_revision,
            "repairs": [repair.to_json() for repair in self.repairs],
            "findings": [finding.to_json() for finding in self.report.findings],
            "blocked": self.blocked,
        }

    def to_text(self) -> list[str]:
        report = self.report
        lines = [f"Plan {report.plan_id}: {report.status}; {len(self.repairs)} repair(s) applied"]
        lines += [
            f"repaired [{repair.code}]"
            + ("" if repair.item_id is None else f" item {repair.item_id}")
            + f": {repair.message}"
            for repair in self.repairs
        ]
        lines += [finding.to_text() for finding in report.findings]
        return lines


def recover_plan(
    workspace: Workspace,
    plan_id: str,
    at: datetime,
    *,
    run_id: str | None = None,
    token: str | None = None,
    take_over_lock: str | None = None,
) -> RecoverResult:
    """Apply the safe repairs of ``plan_id`` under the lock and report what remains.

    Without run credentials it holds a ``command`` lock, taking over an
    inactive one (or the ambiguous one ``take_over_lock`` names), and removes
    it before it returns. With the active run's credentials it works under
    that run's lock and state mutex and leaves the run active.
    """
    observe(workspace, plan_id)
    require_runtime_directory(workspace.layout)
    if run_id is not None:
        if token is None:
            raise InvalidInputError(
                "--run-id needs the run token too",
                code="run.token_missing",
                remediation="pass --run-token or set SINSEKVO_RUN_TOKEN",
            )
        paths = workspace.runtime(plan_id)
        verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
        with state_mutex(paths.mutex):
            lock = verify_run_owner(workspace.layout, plan_id=plan_id, run_id=run_id, token=token)
            outcome = apply_repairs(
                workspace, plan_id, lock, at, active_run=run_id, archive_repair=archive_repair
            )
        return RecoverResult(outcome.repairs, outcome.report)
    acquired = acquire_or_take_over(
        workspace.layout,
        kind="command",
        plan_id=plan_id,
        command="run recover",
        at=at,
        take_over_lock=take_over_lock,
    )
    try:
        with plan_mutex(workspace.runtime(plan_id)):
            outcome = apply_repairs(
                workspace, plan_id, acquired.record, at, archive_repair=archive_repair
            )
    finally:
        release(workspace.layout, acquired.record)
    return RecoverResult(outcome.repairs, reconcile_plan(workspace, plan_id))

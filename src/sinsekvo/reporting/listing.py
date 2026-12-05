"""``sinsekvo list``: every initiative in ``sinsekvo/plans/`` with its verified progress.

Each row comes from a light reconciliation of the plan, so a count includes
only items that the state records as completed, whose archive is the single
archive of their change and whose box is checked. Nothing is locked or
written, and a plan whose progress cannot be determined is shown as such
instead of with an invented count.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sinsekvo.core.clock import parse_timestamp
from sinsekvo.errors import SinsekvoError
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.plans.collisions import CollisionCache
from sinsekvo.plans.directory import PLAN_NOT_FOUND
from sinsekvo.reconcile import findings as codes
from sinsekvo.reconcile.engine import Report, reconcile
from sinsekvo.reconcile.observe import observe
from sinsekvo.reporting.terminal import choose
from sinsekvo.reporting.timefmt import local_date, relative

LIST_CHANGED_DURING_READ = "list.changed_during_read"
ID_GAP = 6
TIME_GAP = 4


@dataclass(frozen=True)
class Row:
    """One plan as ``list`` shows it."""

    plan_id: str
    status: str
    completed_items: int | None
    total_items: int | None
    created_at: str | None
    updated_at: str | None
    completed_at: str | None
    diagnostic: dict[str, str] | None = None
    note: str | None = None

    @property
    def confirmed(self) -> bool:
        return self.status == "completed" and self.completed_at is not None

    def to_json(self) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": self.plan_id,
            "status": self.status,
            "completedItems": self.completed_items,
            "totalItems": self.total_items,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "completedAt": self.completed_at,
        }
        if self.diagnostic is not None:
            entry["diagnostic"] = self.diagnostic
        return entry


def _diagnostic(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _times(report: Report) -> tuple[str | None, str | None]:
    observation = report.observation
    created = []
    updated = []
    for record in (observation.metadata, observation.state):
        if record is not None:
            created.append(record.created_at)
            updated.append(record.updated_at)
    return (min(created) if created else None, max(updated) if updated else None)


def _note(report: Report) -> tuple[str | None, dict[str, str] | None]:
    discrepancy = next((f for f in report.findings if f.code in codes.DISCREPANCIES), None)
    if discrepancy is not None:
        return "discrepancy", _diagnostic(discrepancy.code, discrepancy.message)
    pending = next((f for f in report.findings if f.code == codes.ARCHIVE_PENDING), None)
    if pending is not None:
        return "archive pending", _diagnostic(pending.code, pending.message)
    state = report.state
    if report.status == "blocked" or (state is not None and state.final.status == "blocked"):
        return "blocked", None
    if report.status == "interrupted":
        return "interrupted", None
    every_item = report.total is not None and report.verified == report.total
    if every_item and not report.completion_confirmed:
        return "verification pending", None
    return None, None


def row_of(report: Report) -> Row:
    """The row of one reconciled plan."""
    created_at, updated_at = _times(report)
    status = report.status
    if status == "exploring":
        return Row(report.plan_id, "exploring", None, None, created_at, updated_at, None)
    if status in ("invalid", "unknown"):
        first = report.findings[0] if report.findings else None
        diagnostic = None if first is None else _diagnostic(first.code, first.message)
        return Row(
            report.plan_id,
            status,
            None,
            report.total if status == "unknown" else None,
            created_at,
            updated_at,
            None,
            diagnostic,
        )
    note, diagnostic = _note(report)
    if report.completion_confirmed:
        return Row(
            report.plan_id,
            "completed",
            report.total,
            report.total,
            created_at,
            updated_at,
            report.completed_at,
            diagnostic,
            note,
        )
    return Row(
        report.plan_id,
        status,
        report.verified,
        report.total,
        created_at,
        updated_at,
        None,
        diagnostic,
        note,
    )


def _failed_row(plan_id: str, status: str, code: str, message: str) -> Row:
    return Row(plan_id, status, None, None, None, None, None, _diagnostic(code, message))


def _row(workspace: Workspace, plan_id: str, cache: CollisionCache) -> Row:
    try:
        observation = observe(workspace, plan_id, collisions=cache)
        return row_of(reconcile(observation, "light"))
    except SinsekvoError as error:
        if error.code == PLAN_NOT_FOUND:
            return _failed_row(
                plan_id,
                "unknown",
                LIST_CHANGED_DURING_READ,
                "the plan directory changed while it was read",
            )
        status = "invalid" if error.code.startswith(("identifier", "path")) else "unknown"
        return _failed_row(plan_id, status, error.code, error.message)
    except OSError as error:
        return _failed_row(
            plan_id,
            "unknown",
            LIST_CHANGED_DURING_READ,
            f"the plan directory changed while it was read ({error.strerror or error})",
        )


def _order(rows: Sequence[Row]) -> list[Row]:
    def key(row: Row) -> tuple[int, int, str, str]:
        if row.confirmed:
            return (1, 0, _descending(row.completed_at), row.plan_id)
        if row.updated_at is None:
            return (0, 1, "", row.plan_id)
        return (0, 0, _descending(row.updated_at), row.plan_id)

    return sorted(rows, key=key)


def _descending(stamp: str | None) -> str:
    """A key that sorts canonical timestamps newest first."""
    return "".join(chr(0x10FFFF - ord(character)) for character in stamp or "")


def list_plans(workspace: Workspace) -> list[Row]:
    """Every plan directory of ``sinsekvo/plans/``, ordered. Nothing is written or locked."""
    plans = workspace.layout.plans_dir
    if not plans.is_dir():
        return []
    names = sorted(
        entry.name for entry in plans.iterdir() if not entry.name.startswith(".") and entry.is_dir()
    )
    cache = CollisionCache()
    return _order([_row(workspace, name, cache) for name in names])


def _progress(row: Row, complete: str, fraction_width: int) -> str:
    if row.confirmed:
        return complete
    if row.status == "exploring":
        return "Exploring"
    if row.status == "invalid":
        return "invalid"
    if row.total_items is None:
        return "unknown"
    done = "?" if row.completed_items is None else str(row.completed_items)
    return f"{done}/{row.total_items}".rjust(fraction_width) + " items"


def _fraction_width(rows: Sequence[Row]) -> int:
    widths = [
        len(f"{'?' if row.completed_items is None else row.completed_items}/{row.total_items}")
        for row in rows
        if not row.confirmed and row.total_items is not None and row.status != "exploring"
    ]
    return max(widths, default=0)


def _time(row: Row, now: datetime) -> str:
    if row.confirmed and row.completed_at is not None:
        return local_date(parse_timestamp(row.completed_at))
    stamp = row.updated_at or row.created_at
    return "-" if stamp is None else relative(now, parse_timestamp(stamp))


def text_lines(rows: Sequence[Row], now: datetime) -> list[str]:
    """``Plans:`` and one aligned row per plan, or ``No plans found.``."""
    if not rows:
        return ["No plans found."]
    complete = choose("\N{CHECK MARK} Complete", "[x] Complete")
    fraction_width = _fraction_width(rows)
    cells = [_progress(row, complete, fraction_width) for row in rows]
    times = [_time(row, now) for row in rows]
    id_width = max(len(row.plan_id) for row in rows) + ID_GAP
    cell_width = max(len(cell) for cell in cells)
    time_width = max(len(time) for time in times)
    lines = ["Plans:"]
    for row, cell, time in zip(rows, cells, times, strict=True):
        note = f"  {row.note}" if row.note else ""
        line = f"  {row.plan_id.ljust(id_width)}{cell.ljust(cell_width)}{' ' * TIME_GAP}"
        lines.append((line + time.ljust(time_width) + note).rstrip())
    return lines

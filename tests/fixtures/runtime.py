"""Building runtime records for tests."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.execution.approval import item_definition_digest
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    Approval,
    FinalState,
    ItemState,
    PlanState,
    load_state,
    save_state,
)
from sinsekvo.plans.models import parse_plan
from tests.fixtures.repos import snapshot_tree

MOMENT = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
DIGEST = "sha256:" + "a" * 64


def runtime_paths(repo: Path, plan_id: str = "demo") -> RuntimePaths:
    """The runtime store of ``plan_id`` with its directories created."""
    paths = RuntimePaths.for_plan(ProjectLayout(repo), plan_id)
    paths.evidence_dir.mkdir(parents=True, exist_ok=True)
    paths.intents_dir.mkdir(parents=True, exist_ok=True)
    return paths


def pending_item(change_id: str) -> ItemState:
    return ItemState(
        status="pending",
        stage="explore",
        change_id=change_id,
        change_owned=False,
        attempts=[],
        checkpoints={},
        verification=None,
        blocker=None,
        archive_path=None,
        completed_at=None,
        definition_digest=None,
    )


def approved_state(plan_id: str = "demo", item_ids: tuple[str, ...] = ("001",)) -> PlanState:
    """A freshly approved state at revision 1."""
    approval = Approval(
        plan_revision=1,
        digest=DIGEST,
        algorithm="sha256",
        digest_version=1,
        approved_at="2026-12-03T10:00:00Z",
    )
    return PlanState(
        schema_version=1,
        plan_id=plan_id,
        state_revision=1,
        last_transition=new_transition("plan.approved", MOMENT, run_id=None, item_id=None),
        status="approved",
        created_at="2026-12-03T10:00:00Z",
        updated_at="2026-12-03T10:00:00Z",
        completed_at=None,
        approval=approval,
        approvals=[approval],
        baseline=None,
        run=None,
        runs=[],
        items={item_id: pending_item(f"sv-{plan_id}-{item_id}-step") for item_id in item_ids},
        final=FinalState(
            status="pending", stage="verify", attempts=[], checkpoints={}, blocker=None
        ),
        archive=None,
    )


def edit_state(repo: Path, plan_id: str, change: Callable[[PlanState], None]) -> PlanState:
    """Apply ``change`` to the stored state and save it, to prepare a scenario."""
    paths = RuntimePaths.for_plan(ProjectLayout(repo), plan_id)
    state = load_state(paths)
    assert state is not None
    change(state)
    save_state(paths, state)
    return state


def mark_completed(repo: Path, plan_id: str, item_id: str) -> PlanState:
    """Record ``item_id`` as completed with the definition digest of its current plan item."""
    plan_bytes = (repo / "sinsekvo" / "plans" / plan_id / "plan.md").read_bytes()
    parsed = parse_plan(plan_bytes, plan_id=plan_id, path="plan.md")
    assert parsed.plan is not None
    item = parsed.plan.item(item_id)
    assert item is not None

    def complete(state: PlanState) -> None:
        record = state.items[item_id]
        record.status = "completed"
        record.stage = "done"
        record.completed_at = "2026-12-03T10:00:00Z"
        record.definition_digest = item_definition_digest(item)

    return edit_state(repo, plan_id, complete)


def runtime_snapshot(repo: Path, plan_id: str = "demo") -> dict[str, bytes | str]:
    """Every file of the runtime directory and the lock, for byte-identity checks."""
    snapshot = snapshot_tree(repo / "sinsekvo" / ".runtime")
    snapshot.update(
        {f"plan/{key}": value for key, value in snapshot_tree(repo / "sinsekvo" / "plans").items()}
    )
    return snapshot

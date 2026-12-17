"""Building runtime records for tests."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.execution.approval import item_definition_digest
from sinsekvo.persistence.events import new_transition
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    STATE_SCHEMA_VERSION,
    Approval,
    Attempt,
    AttemptResult,
    FinalState,
    ItemState,
    ModelUsage,
    PlanState,
    Provenance,
    StageName,
    Usage,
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


def usage_of(
    *models: tuple[str, int, int, int, int],
    cost: int | None = None,
    worker_ids: tuple[str, ...] = ("a1b2c3",),
    calls: int = 1,
) -> Usage:
    """A recorded usage: per model its input, output, cache write and cache read tokens."""
    return Usage(
        source="claude-code-transcript",
        worker_ids=list(worker_ids),
        calls=calls,
        models=[
            ModelUsage(
                model=model,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cache_write_tokens=written,
                cache_read_tokens=read,
            )
            for model, tokens_in, tokens_out, written, read in models
        ],
        cost_micro_usd=cost,
    )


def attempt(
    stage: StageName,
    number: int = 1,
    *,
    result: AttemptResult = "passed",
    started_at: str = "2026-12-03T10:00:00Z",
    finished_at: str | None = "2026-12-03T10:05:00Z",
    model: str = "opus",
    effort: str = "medium",
    usage: Usage | None = None,
) -> Attempt:
    """One attempt of ``stage``; an open attempt has no finish time."""
    return Attempt(
        stage=stage,
        number=number,
        run_id="run",
        approval_digest=DIGEST,
        started_at=started_at,
        finished_at=None if result == "open" else finished_at,
        result=result,
        reason=None,
        evidence=None,
        intent=None,
        provenance=Provenance(
            worker=f"sinsekvo-{stage}",
            requested_model=model,
            requested_effort=effort,
            observed_model=None,
            observed_effort=None,
            config_digest=DIGEST,
        ),
        usage=usage,
    )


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
        schema_version=STATE_SCHEMA_VERSION,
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


def approve_as_version_1(repo: Path, plan_id: str = "demo") -> str:
    """Record the plan's approvals as an earlier release did: digest version 1.

    Returns the version 1 digest of the plan as it is on disk.
    """
    from sinsekvo.plans.digest import approval_digest
    from tests.fixtures.plans import document_for

    directory = repo / "sinsekvo" / "plans" / plan_id
    proposal = directory / "proposal.md"
    companions = {"proposal.md": proposal.read_bytes()} if proposal.exists() else {}
    document = document_for((directory / "plan.md").read_bytes(), plan_id)
    digest = approval_digest(document, companions, version=1).value

    def earlier(state: PlanState) -> None:
        for approval in [state.approval, *state.approvals]:
            assert approval is not None
            approval.digest = digest
            approval.digest_version = 1

    edit_state(repo, plan_id, earlier)
    return digest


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

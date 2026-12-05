"""The runtime record members added for recovery, archive and provenance."""

from pathlib import Path

from sinsekvo.persistence.events import new_transition, read_events
from sinsekvo.persistence.intents import read_intent, write_intent
from sinsekvo.persistence.state import (
    ArchiveRecord,
    Attempt,
    Provenance,
    Route,
    RunRecord,
    load_state,
    next_state,
    persist,
    save_state,
)
from tests.fixtures.runtime import DIGEST, MOMENT, approved_state, runtime_paths

ROUTE = Route(worker="sinsekvo-apply", model="opus", effort="medium")


def _run(run_id: str, *, ended: bool) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        started_at="2026-12-03T10:00:00Z",
        ended_at="2026-12-03T11:00:00Z" if ended else None,
        end_reason="interrupted" if ended else None,
        config_digest=DIGEST,
        routing={"apply": ROUTE},
        assets_digest="sha256:" + "b" * 64,
        skill_versions={},
        acknowledged_provenance="sha256:" + "c" * 64,
    )


def test_run_members_round_trip(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    state.runs = [_run("run-1", ended=True)]
    state.run = None
    save_state(paths, state)

    loaded = load_state(paths)

    assert loaded is not None
    record = loaded.runs[0]
    assert record.end_reason == "interrupted"
    assert record.assets_digest == "sha256:" + "b" * 64
    assert record.acknowledged_provenance == "sha256:" + "c" * 64


def test_interrupted_attempt_round_trips(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    state.items["001"].attempts.append(
        Attempt(
            stage="apply",
            number=1,
            run_id="run-1",
            approval_digest=DIGEST,
            started_at="2026-12-03T10:00:00Z",
            finished_at="2026-12-03T11:00:00Z",
            result="interrupted",
            reason="provenance.changed",
            evidence=None,
            intent=None,
            provenance=Provenance(
                worker="sinsekvo-apply",
                requested_model="opus",
                requested_effort="medium",
                observed_model=None,
                observed_effort=None,
                config_digest=DIGEST,
            ),
        )
    )
    save_state(paths, state)

    loaded = load_state(paths)

    assert loaded is not None
    assert loaded.items["001"].attempts[0].result == "interrupted"


def test_archived_plan_keeps_its_completion_time(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    state.status = "completed"
    state.completed_at = "2026-12-03T10:00:00Z"
    persist(paths, state)

    archived = next_state(state, new_transition("plan.archived", MOMENT, run_id=None, item_id=None))
    archived.status = "archived"
    archived.archive = ArchiveRecord(
        path="sinsekvo/archive/2026-12-03-demo", archived_at="2026-12-03T10:00:00Z"
    )
    persist(paths, archived)

    loaded = load_state(paths)
    assert loaded is not None
    assert loaded.status == "archived"
    assert loaded.archive == archived.archive
    assert loaded.completed_at == "2026-12-03T10:00:00Z"
    assert [event.type for event in read_events(paths.events)][-1] == "plan.archived"


def test_new_transition_types_are_accepted() -> None:
    for kind in ("run.interrupted", "state.reconstructed", "plan.archived"):
        assert new_transition(kind, MOMENT, run_id=None, item_id=None).type == kind


def test_archive_plan_intent_round_trips(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)

    relative = write_intent(
        paths,
        "plan-archive.json",
        operation="archive-plan",
        plan_digest=DIGEST,
        item_id=None,
        change_id=None,
        stage=None,
        attempt=None,
        run_id="",
        at=MOMENT,
        pre_operation={"source": "sinsekvo/plans/demo"},
    )

    assert read_intent(paths, relative).operation == "archive-plan"

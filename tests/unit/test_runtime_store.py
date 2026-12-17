"""The runtime store: paths, the state document, transitions, events and intents."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.persistence.events import event_for, new_transition, read_events
from sinsekvo.persistence.intents import (
    completion_intent_name,
    read_intent,
    stage_intent_name,
    write_intent,
)
from sinsekvo.persistence.runtime import RuntimePaths, repository_lock_path, target_prefix
from sinsekvo.persistence.state import (
    PlanState,
    load_state,
    next_state,
    persist,
    save_state,
    serialize_state,
)
from tests.fixtures.runtime import (
    DIGEST,
    MOMENT,
    approved_state,
    attempt,
    runtime_paths,
    usage_of,
)


def test_runtime_paths_of_a_plan(tmp_path: Path) -> None:
    layout = ProjectLayout(tmp_path)
    paths = RuntimePaths.for_plan(layout, "demo")
    base = tmp_path / "sinsekvo" / ".runtime" / "demo"

    assert paths.directory == base
    assert paths.state == base / "state.json"
    assert paths.events == base / "events.jsonl"
    assert paths.evidence_dir == base / "evidence"
    assert paths.intents_dir == base / "intents"
    assert paths.mutex == base / "state.mutex"
    assert paths.lock == tmp_path / "sinsekvo" / ".runtime" / "repository.lock"
    assert repository_lock_path(layout) == paths.lock
    assert paths.evidence_path("001", "verify", 2) == base / "evidence" / "item-001-verify-2.json"
    assert paths.evidence_path(None, "verify", 1) == base / "evidence" / "final-verify-1.json"


def test_an_item_named_final_does_not_share_files_with_the_final_stage() -> None:
    assert target_prefix("final") != target_prefix(None)
    assert completion_intent_name("final") != completion_intent_name(None)


@pytest.mark.parametrize("plan_id", ["../escape", "Demo", "", "a/b", "demo--x"])
def test_unsafe_plan_id_is_rejected_before_any_path(tmp_path: Path, plan_id: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        RuntimePaths.for_plan(ProjectLayout(tmp_path), plan_id)

    assert caught.value.code == "identifier.invalid"
    assert not (tmp_path / "sinsekvo").exists()


def test_state_round_trip_keeps_member_order(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()

    save_state(paths, state)
    loaded = load_state(paths)

    assert loaded == state
    document = json.loads(paths.state.read_text(encoding="utf-8"))
    assert list(document) == [
        "schemaVersion",
        "planId",
        "stateRevision",
        "lastTransition",
        "status",
        "createdAt",
        "updatedAt",
        "completedAt",
        "approval",
        "approvals",
        "baseline",
        "run",
        "runs",
        "items",
        "final",
        "archive",
    ]
    assert document["completedAt"] is None
    assert document["archive"] is None
    assert paths.state.read_bytes() == serialize_state(state)


def test_absent_state_is_none(tmp_path: Path) -> None:
    assert load_state(runtime_paths(tmp_path)) is None


def _write_document(paths: RuntimePaths, document: Any) -> bytes:
    raw = (json.dumps(document) if not isinstance(document, bytes) else document.decode()).encode()
    paths.state.write_bytes(raw)
    return raw


def _base_document() -> dict[str, Any]:
    document = json.loads(serialize_state(approved_state()))
    assert isinstance(document, dict)
    return document


def test_unsupported_schema_version_is_named_and_the_file_kept(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    raw = _write_document(paths, {**_base_document(), "schemaVersion": 4})

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.unsupported_schema_version"
    assert caught.value.exit_code == 2
    assert paths.state.read_bytes() == raw


@pytest.mark.parametrize(
    ("change", "member"),
    [
        ("not json", "not JSON"),
        ("missing", "stateRevision"),
        ("unknown", "surprise: unknown member"),
        ("other plan", "planId"),
        ("bad timestamp", "updatedAt"),
        ("bad status", "status"),
        ("no version", "schemaVersion"),
    ],
)
def test_malformed_state_names_the_member_and_is_kept(
    tmp_path: Path, change: str, member: str
) -> None:
    paths = runtime_paths(tmp_path)
    document = _base_document()
    if change == "missing":
        del document["stateRevision"]
    elif change == "unknown":
        document["surprise"] = 1
    elif change == "other plan":
        document["planId"] = "other"
    elif change == "bad timestamp":
        document["updatedAt"] = "2026-12-03 10:00"
    elif change == "bad status":
        document["status"] = "exploring"
    elif change == "no version":
        del document["schemaVersion"]
    raw = b"{not json" if change == "not json" else json.dumps(document).encode()
    paths.state.write_bytes(raw)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert member in caught.value.message
    assert paths.state.read_bytes() == raw


def test_save_refuses_an_invalid_state_and_keeps_the_file(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    save_state(paths, state)
    before = paths.state.read_bytes()
    broken = state.model_copy(deep=True)
    broken.updated_at = "yesterday"

    with pytest.raises(InvalidInputError):
        save_state(paths, broken)

    assert paths.state.read_bytes() == before


def test_consecutive_transitions_increase_the_revision_by_one() -> None:
    state = approved_state()
    state.state_revision = 4
    first = next_state(state, new_transition("run.started", MOMENT, run_id="r", item_id=None))
    second = next_state(first, new_transition("run.paused", MOMENT, run_id="r", item_id=None))

    assert (first.state_revision, second.state_revision) == (5, 6)
    assert first.last_transition.id != second.last_transition.id
    assert state.state_revision == 4


def test_updated_at_never_moves_back() -> None:
    state = approved_state()
    earlier = MOMENT - timedelta(days=1)
    later = MOMENT + timedelta(hours=1)

    moved = next_state(state, new_transition("run.started", later, run_id=None, item_id=None))
    kept = next_state(moved, new_transition("run.paused", earlier, run_id=None, item_id=None))

    assert moved.updated_at == "2026-12-03T11:00:00Z"
    assert kept.updated_at == "2026-12-03T11:00:00Z"


def test_persist_appends_one_event_equal_to_the_last_transition(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    persist(paths, state)
    following = next_state(
        state,
        new_transition("stage.started", MOMENT, run_id="r", item_id="001", data={"attempt": 1}),
    )
    first_line = paths.events.read_bytes()

    persist(paths, following)

    events = read_events(paths.events)
    assert [event.state_revision for event in events] == [1, 2]
    assert paths.events.read_bytes().startswith(first_line)
    last = events[-1]
    transition = following.last_transition
    assert (last.transition_id, last.type, last.at, last.run_id, last.item_id, last.data) == (
        transition.id,
        transition.type,
        transition.at,
        transition.run_id,
        transition.item_id,
        transition.data,
    )
    assert last.state_revision == following.state_revision
    assert len({event.event_id for event in events}) == 2
    assert load_state(paths) == following


def test_event_ids_are_unique_for_the_same_transition() -> None:
    transition = new_transition("plan.approved", MOMENT, run_id=None, item_id=None)

    assert event_for("demo", 1, transition).event_id != event_for("demo", 1, transition).event_id


@pytest.mark.parametrize(
    ("operation", "item_id", "stage", "attempt", "pre"),
    [
        ("create-change", "001", "propose", 1, {"changeActive": False, "archives": []}),
        ("implement-change", "001", "apply", 1, {"tasks": {"total": 2, "complete": 0}}),
        ("archive-change", "001", "archive", 1, {"activeChanges": ["x"], "archives": []}),
        ("complete-item", "001", None, None, {"archivePath": "a", "markerOffset": 40}),
        ("record-completion", None, None, None, {"report": "report.md"}),
    ],
)
def test_intent_records_hold_their_operation(
    tmp_path: Path,
    operation: Any,
    item_id: str | None,
    stage: str | None,
    attempt: int | None,
    pre: dict[str, Any],
) -> None:
    paths = runtime_paths(tmp_path)
    name = (
        stage_intent_name(item_id, stage, attempt)
        if item_id is not None and stage is not None and attempt is not None
        else completion_intent_name(item_id)
    )

    relative = write_intent(
        paths,
        name,
        operation=operation,
        plan_digest=DIGEST,
        item_id=item_id,
        change_id=None if item_id is None else "sv-demo-001-step",
        stage=stage,
        attempt=attempt,
        run_id="run-1",
        at=MOMENT,
        pre_operation=pre,
    )

    record = read_intent(paths, relative)
    assert relative.startswith("sinsekvo/.runtime/demo/intents/")
    assert record.operation == operation
    assert (record.plan_id, record.plan_digest, record.item_id) == ("demo", DIGEST, item_id)
    assert (record.stage, record.attempt, record.run_id) == (stage, attempt, "run-1")
    assert record.recorded_at == "2026-12-03T10:00:00Z"
    assert record.pre_operation == pre
    document = json.loads((tmp_path / relative).read_text(encoding="utf-8"))
    assert document["schemaVersion"] == 1
    assert "intentId" in document


def test_intent_is_never_overwritten(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    arguments: dict[str, Any] = {
        "operation": "create-change",
        "plan_digest": DIGEST,
        "item_id": "001",
        "change_id": "sv-demo-001-step",
        "stage": "propose",
        "attempt": 1,
        "run_id": "run-1",
        "at": MOMENT,
        "pre_operation": {"changeActive": False},
    }
    relative = write_intent(paths, stage_intent_name("001", "propose", 1), **arguments)
    before = (tmp_path / relative).read_bytes()

    with pytest.raises(BlockedError) as caught:
        write_intent(
            paths,
            stage_intent_name("001", "propose", 1),
            **{**arguments, "pre_operation": {"changeActive": True}},
        )

    assert caught.value.code == "intent.exists"
    assert (tmp_path / relative).read_bytes() == before
    assert sorted(path.name for path in paths.intents_dir.iterdir()) == ["item-001-propose-1.json"]


def _version_1_state() -> PlanState:
    state = approved_state(item_ids=("001", "002"))
    state.schema_version = 1
    return state


def test_version_1_state_is_read_with_the_initial_values(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _version_1_state())
    document = json.loads(paths.state.read_bytes())
    assert document["schemaVersion"] == 1
    assert "note" not in document["approval"]
    assert "applyRoundStart" not in document["items"]["001"]

    loaded = load_state(paths)

    assert loaded is not None
    assert loaded.schema_version == 1
    assert loaded.items["001"].apply_round_start == 1
    assert (loaded.approval and loaded.approval.note, loaded.approvals[0].amended_items) == (
        None,
        [],
    )


def test_version_1_state_is_written_back_unchanged(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _version_1_state())
    before = paths.state.read_bytes()
    loaded = load_state(paths)
    assert loaded is not None

    save_state(paths, loaded)

    assert paths.state.read_bytes() == before


def test_next_state_upgrades_a_version_1_state(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _version_1_state())
    loaded = load_state(paths)
    assert loaded is not None

    following = next_state(loaded, new_transition("run.started", MOMENT, run_id="r", item_id=None))
    persist(paths, following)

    document = json.loads(paths.state.read_bytes())
    assert document["schemaVersion"] == 3
    assert document["items"]["001"]["applyRoundStart"] == 1
    assert document["approvals"][0]["note"] is None
    assert document["approvals"][0]["amendedItems"] == []
    assert document["stateRevision"] == loaded.state_revision + 1


@pytest.mark.parametrize(
    ("location", "member"),
    [
        (("approval",), "note"),
        (("approvals", 0), "amendedItems"),
        (("items", "001"), "applyRoundStart"),
    ],
)
def test_version_2_member_in_a_version_1_state_is_refused(
    tmp_path: Path, location: tuple[str | int, ...], member: str
) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _version_1_state())
    document = json.loads(paths.state.read_bytes())
    record: Any = document
    for key in location:
        record = record[key]
    record[member] = 1 if member == "applyRoundStart" else None
    raw = _write_document(paths, document)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert member in caught.value.message
    assert paths.state.read_bytes() == raw


def test_version_3_state_lacking_a_version_2_member_is_refused(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, approved_state())
    document = json.loads(paths.state.read_bytes())
    del document["items"]["001"]["applyRoundStart"]
    _write_document(paths, document)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert "items.001.applyRoundStart" in caught.value.message


def test_returned_stage_event_is_appended_and_read_back(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    returned = next_state(
        state,
        new_transition(
            "stage.returned",
            MOMENT,
            run_id="r",
            item_id="001",
            data={"from": "verify", "to": "apply", "reason": "verify.tasks_open"},
        ),
    )

    persist(paths, returned)

    events = read_events(paths.events)
    assert [event.type for event in events] == ["stage.returned"]
    assert events[0].data == {"from": "verify", "to": "apply", "reason": "verify.tasks_open"}


def _with_attempts(version: Literal[1, 2, 3]) -> PlanState:
    """A state of ``version`` whose item and final stage hold closed attempts."""
    state = approved_state(item_ids=("001", "002"))
    state.items["001"].attempts = [attempt("explore"), attempt("propose", result="open")]
    state.final.attempts = [attempt("verify", result="failed")]
    state.schema_version = version
    return state


@pytest.mark.parametrize("version", [1, 2])
def test_older_state_is_read_without_usage(tmp_path: Path, version: Literal[1, 2]) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _with_attempts(version))
    document = json.loads(paths.state.read_bytes())
    assert document["schemaVersion"] == version
    assert "usage" not in document["items"]["001"]["attempts"][0]
    assert "usage" not in document["final"]["attempts"][0]
    assert ("adaptiveRepair" in document["items"]["001"]["attempts"][0]) is (version == 2)

    loaded = load_state(paths)

    assert loaded is not None
    assert loaded.schema_version == version
    assert [a.usage for a in loaded.items["001"].attempts + loaded.final.attempts] == [None] * 3


@pytest.mark.parametrize("version", [1, 2])
def test_older_state_with_attempts_is_written_back_unchanged(
    tmp_path: Path, version: Literal[1, 2]
) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _with_attempts(version))
    before = paths.state.read_bytes()
    loaded = load_state(paths)
    assert loaded is not None

    save_state(paths, loaded)

    assert paths.state.read_bytes() == before


@pytest.mark.parametrize("version", [1, 2])
def test_next_state_upgrades_an_older_state_to_version_3(
    tmp_path: Path, version: Literal[1, 2]
) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _with_attempts(version))
    loaded = load_state(paths)
    assert loaded is not None

    following = next_state(loaded, new_transition("run.started", MOMENT, run_id="r", item_id=None))
    persist(paths, following)

    document = json.loads(paths.state.read_bytes())
    assert document["schemaVersion"] == 3
    assert document["stateRevision"] == loaded.state_revision + 1
    attempts = document["items"]["001"]["attempts"] + document["final"]["attempts"]
    assert [entry["usage"] for entry in attempts] == [None, None, None]
    assert [entry["adaptiveRepair"] for entry in attempts] == [[], [], []]


def test_version_3_usage_is_written_and_read_back(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _with_attempts(3)
    state.items["001"].attempts[0].usage = usage_of(
        ("claude-opus-5-5", 10, 20, 30, 40), ("claude-sonnet-5-5", 1, 2, 3, 4), cost=1234
    )
    save_state(paths, state)

    document = json.loads(paths.state.read_bytes())
    assert document["items"]["001"]["attempts"][0]["usage"] == {
        "source": "claude-code-transcript",
        "workerIds": ["a1b2c3"],
        "calls": 1,
        "models": [
            {
                "model": "claude-opus-5-5",
                "inputTokens": 10,
                "outputTokens": 20,
                "cacheWriteTokens": 30,
                "cacheReadTokens": 40,
            },
            {
                "model": "claude-sonnet-5-5",
                "inputTokens": 1,
                "outputTokens": 2,
                "cacheWriteTokens": 3,
                "cacheReadTokens": 4,
            },
        ],
        "costMicroUsd": 1234,
    }
    assert document["items"]["001"]["attempts"][1]["usage"] is None
    loaded = load_state(paths)
    assert loaded is not None
    assert loaded.items["001"].attempts[0].usage == state.items["001"].attempts[0].usage


@pytest.mark.parametrize("location", [("items", "001", "attempts", 0), ("final", "attempts", 0)])
def test_usage_in_a_version_2_state_is_refused(
    tmp_path: Path, location: tuple[str | int, ...]
) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _with_attempts(2))
    document = json.loads(paths.state.read_bytes())
    record: Any = document
    for key in location:
        record = record[key]
    record["usage"] = None
    raw = _write_document(paths, document)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert "usage: unknown member in schemaVersion 2" in caught.value.message
    assert paths.state.read_bytes() == raw


def test_version_3_attempt_lacking_usage_is_refused(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    save_state(paths, _with_attempts(3))
    document = json.loads(paths.state.read_bytes())
    del document["items"]["001"]["attempts"][0]["usage"]
    raw = _write_document(paths, document)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert "items.001.attempts.0.usage" in caught.value.message
    assert paths.state.read_bytes() == raw


@pytest.mark.parametrize(
    ("change", "member"),
    [
        ({"calls": 0}, "calls"),
        ({"costMicroUsd": -1}, "costMicroUsd"),
        ({"workerIds": []}, "workerIds"),
        ({"source": "codex"}, "source"),
        (
            {
                "models": [
                    {
                        "model": "m",
                        "inputTokens": -1,
                        "outputTokens": 0,
                        "cacheWriteTokens": 0,
                        "cacheReadTokens": 0,
                    }
                ]
            },
            "inputTokens",
        ),
    ],
)
def test_malformed_usage_is_refused(tmp_path: Path, change: dict[str, Any], member: str) -> None:
    paths = runtime_paths(tmp_path)
    state = _with_attempts(3)
    state.items["001"].attempts[0].usage = usage_of(("m", 1, 1, 1, 1), cost=1)
    save_state(paths, state)
    document = json.loads(paths.state.read_bytes())
    document["items"]["001"]["attempts"][0]["usage"].update(change)
    raw = _write_document(paths, document)

    with pytest.raises(InvalidInputError) as caught:
        load_state(paths)

    assert caught.value.code == "state.invalid"
    assert member in caught.value.message
    assert paths.state.read_bytes() == raw

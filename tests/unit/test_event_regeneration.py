"""Regenerating the missing last event before a state change, and reading the log's tail."""

import json
from pathlib import Path

import pytest

from sinsekvo.errors import BlockedError
from sinsekvo.persistence.events import (
    append_event,
    event_for,
    last_event,
    new_transition,
    read_events,
)
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import (
    PlanState,
    event_gap,
    load_for_update,
    next_state,
    persist,
    save_state,
)
from tests.fixtures.runtime import MOMENT, approved_state, runtime_paths


def _at_revision(paths: RuntimePaths, revision: int) -> PlanState:
    """A state persisted with every event up to ``revision``."""
    state = approved_state()
    persist(paths, state)
    while state.state_revision < revision:
        state = next_state(state, new_transition("run.paused", MOMENT, run_id=None, item_id=None))
        persist(paths, state)
    return state


def _state_only(paths: RuntimePaths, state: PlanState) -> PlanState:
    """The next revision written without its event, as a crash leaves it."""
    following = next_state(
        state,
        new_transition("run.paused", MOMENT, run_id="run-1", item_id="001", data={"k": 1}),
    )
    save_state(paths, following)
    return following


def test_last_event_of_a_long_log_reads_its_tail(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _at_revision(paths, 300)

    last = last_event(paths.events)

    assert last.readable
    assert last.event is not None
    assert last.event.state_revision == 300
    assert last.event.transition_id == state.last_transition.id
    assert paths.events.stat().st_size > 4096 * 4


def test_last_event_of_an_absent_or_empty_log(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    assert last_event(paths.events).empty
    paths.events.write_bytes(b"")
    assert last_event(paths.events).empty
    paths.events.write_bytes(b"\n\n")
    assert last_event(paths.events).empty


def test_last_event_of_an_unparseable_line(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    _at_revision(paths, 2)
    with paths.events.open("ab") as handle:
        handle.write(b'{"truncated":\n')

    last = last_event(paths.events)

    assert not last.readable
    assert last.event is None


def test_consistent_log_is_left_alone(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    _at_revision(paths, 3)
    before = paths.events.read_bytes()

    loaded = load_for_update(paths)

    assert loaded is not None
    assert paths.events.read_bytes() == before


def test_event_one_revision_behind_is_regenerated(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _state_only(paths, _at_revision(paths, 6))
    before = paths.events.read_bytes()

    load_for_update(paths)

    after = paths.events.read_bytes()
    assert after.startswith(before)
    events = read_events(paths.events)
    assert [event.state_revision for event in events] == list(range(1, 8))
    regenerated = events[-1]
    transition = state.last_transition
    assert (regenerated.transition_id, regenerated.type, regenerated.at) == (
        transition.id,
        transition.type,
        transition.at,
    )
    assert (regenerated.run_id, regenerated.item_id, regenerated.data) == ("run-1", "001", {"k": 1})


def test_empty_log_at_revision_one_is_regenerated(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    save_state(paths, state)

    load_for_update(paths)

    events = read_events(paths.events)
    assert [(event.state_revision, event.transition_id) for event in events] == [
        (1, state.last_transition.id)
    ]


def test_regeneration_happens_once(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    _state_only(paths, _at_revision(paths, 2))

    load_for_update(paths)
    once = paths.events.read_bytes()
    load_for_update(paths)

    assert paths.events.read_bytes() == once


def _assert_inconsistent(paths: RuntimePaths) -> None:
    state_before = paths.state.read_bytes()
    events_before = paths.events.read_bytes()
    with pytest.raises(BlockedError) as caught:
        load_for_update(paths)
    assert caught.value.code == "events.inconsistent"
    assert paths.state.read_bytes() == state_before
    assert paths.events.read_bytes() == events_before


def test_log_ahead_of_the_state(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _at_revision(paths, 3)
    ahead = next_state(state, new_transition("run.paused", MOMENT, run_id=None, item_id=None))
    append_event(paths.events, event_for("demo", ahead.state_revision, ahead.last_transition))

    _assert_inconsistent(paths)


def test_same_revision_with_another_transition(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _at_revision(paths, 3)
    other = new_transition("run.paused", MOMENT, run_id=None, item_id=None)
    save_state(paths, state.model_copy(update={"last_transition": other}))

    _assert_inconsistent(paths)


def test_log_two_revisions_behind(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _state_only(paths, _at_revision(paths, 3))
    _state_only(paths, state)

    _assert_inconsistent(paths)


def test_unparseable_last_line_blocks(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    _at_revision(paths, 2)
    with paths.events.open("ab") as handle:
        handle.write(b"not json\n")

    _assert_inconsistent(paths)


def test_event_gap_classification(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = _at_revision(paths, 2)
    assert event_gap(state, last_event(paths.events)) == "none"
    later = _state_only(paths, state)
    assert event_gap(later, last_event(paths.events)) == "missing"
    document = json.loads(paths.state.read_text())
    assert document["stateRevision"] == 3

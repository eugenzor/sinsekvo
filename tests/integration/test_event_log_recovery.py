"""A missing last event and an adopted intent record, through the real commands (AC-18)."""

from pathlib import Path

from tests.fixtures.agent import prepare
from tests.fixtures.engine import events_of, state_of
from tests.fixtures.fake import FakeOpenSpec


def _drop_last_event(repo: Path) -> bytes:
    path = repo / "sinsekvo" / ".runtime" / "demo" / "events.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(lines[:-1]))
    return path.read_bytes()


def test_next_transition_appends_the_missing_event_first(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.step()
    revision = state_of(initialized_repo)["stateRevision"]
    earlier = _drop_last_event(initialized_repo)

    offered = agent.next()
    assert offered["stateRevision"] == revision
    assert (initialized_repo / "sinsekvo" / ".runtime" / "demo" / "events.jsonl").read_bytes() == (
        earlier
    )

    started = agent.transition(offered["itemId"], offered["stage"], "started", revision=revision)
    assert started.returncode == 0, started.stderr

    events = events_of(initialized_repo)
    assert [event["stateRevision"] for event in events] == list(range(1, revision + 2))
    regenerated = events[revision - 1]
    transition = state_of(initialized_repo)
    assert regenerated["stateRevision"] == revision
    path = initialized_repo / "sinsekvo" / ".runtime" / "demo" / "events.jsonl"
    assert path.read_bytes().startswith(earlier)
    assert transition["stateRevision"] == revision + 1


def test_pause_appends_the_missing_event_first(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    _drop_last_event(initialized_repo)

    paused = agent.pause()

    assert paused.returncode == 0, paused.stderr
    events = events_of(initialized_repo)
    assert [event["type"] for event in events] == ["plan.approved", "run.started", "run.paused"]


def test_log_ahead_stops_a_transition(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    path = initialized_repo / "sinsekvo" / ".runtime" / "demo" / "events.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(
        path.read_bytes() + lines[-1].replace(b'"stateRevision":2', b'"stateRevision":3')
    )
    state_before = (path.parent / "state.json").read_bytes()
    events_before = path.read_bytes()

    offered = agent.next()
    result = agent.transition(offered["itemId"], offered["stage"], "started", revision=2)

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "events.inconsistent"
    assert (path.parent / "state.json").read_bytes() == state_before
    assert path.read_bytes() == events_before


def test_repeated_transition_adopts_its_intent(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "propose")
    runtime = initialized_repo / "sinsekvo" / ".runtime" / "demo"
    state_before = (runtime / "state.json").read_bytes()
    events_before = (runtime / "events.jsonl").read_bytes()
    first = agent.transition("001", "propose", "started", revision=offered["stateRevision"])
    assert first.returncode == 0, first.stderr
    intent = runtime / "intents" / "item-001-propose-1.json"
    intent_bytes = intent.read_bytes()
    # A crash after the intent and before the state change leaves exactly this behind.
    (runtime / "state.json").write_bytes(state_before)
    (runtime / "events.jsonl").write_bytes(events_before)

    again = agent.transition("001", "propose", "started", revision=offered["stateRevision"])

    assert again.returncode == 0, again.stderr
    assert intent.read_bytes() == intent_bytes
    attempt = state_of(initialized_repo)["items"]["001"]["attempts"][-1]
    assert attempt["intent"] == "sinsekvo/.runtime/demo/intents/item-001-propose-1.json"

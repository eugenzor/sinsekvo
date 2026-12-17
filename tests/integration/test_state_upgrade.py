"""A ``state.json`` of schema version 1 or 2 is read as it is and upgraded by the next write."""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.persistence.state import PlanState
from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.engine import state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.reconciling import complete_through
from tests.fixtures.runtime import edit_state
from tests.fixtures.snapshots import tree_snapshot

STATE = "sinsekvo/.runtime/demo/state.json"
# The members versions 2 and 3 added, which an older document does not hold.
ADDED = {
    1: {"applyRoundStart", "adaptiveRepair", "note", "amendedItems", "usage"},
    2: {"usage"},
}


def _downgrade(repo: Path, version: int = 1) -> None:
    """Write the stored state as an earlier release did: its version, its members only."""

    def to_version(state: PlanState) -> None:
        state.schema_version = version  # type: ignore[assignment]

    edit_state(repo, "demo", to_version)
    assert json.loads((repo / STATE).read_text())["schemaVersion"] == version


def _without_added(value: Any, version: int = 1) -> Any:
    if isinstance(value, dict):
        return {
            key: _without_added(member, version)
            for key, member in value.items()
            if key not in ADDED[version]
        }
    if isinstance(value, list):
        return [_without_added(member, version) for member in value]
    return value


def _in_progress(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake)
    complete_through(agent, "001")
    agent.open("002", "apply")
    return agent


@pytest.mark.parametrize("version", [1, 2])
def test_read_only_commands_leave_an_older_state_unchanged(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, version: int
) -> None:
    agent = _in_progress(initialized_repo, fake_openspec)
    _downgrade(initialized_repo, version)
    before = tree_snapshot(initialized_repo / "sinsekvo" / ".runtime")

    for arguments in (
        ("status", "demo", "--json"),
        ("list", "--json"),
        ("run", "next", "demo", "--run-id", agent.run_id, "--json"),
        ("run", "context", "demo", "002", "--json"),
    ):
        result = agent.cli(*arguments)
        assert result.returncode == 0, (arguments, result.stderr)

    assert tree_snapshot(initialized_repo / "sinsekvo" / ".runtime") == before
    status = agent.cli("status", "demo", "--json").json()
    assert status["progress"] == {"completedItems": 1, "totalItems": 3}
    second = next(item for item in status["persisted"]["items"] if item["itemId"] == "002")
    assert (second["stage"], second["attempts"][-1]["result"]) == ("apply", "open")
    assert all(stage["tokens"] is None for stage in second["stages"])


@pytest.mark.parametrize("version", [1, 2])
def test_first_start_writes_version_3_and_keeps_every_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, version: int
) -> None:
    agent = _in_progress(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    _downgrade(initialized_repo, version)
    earlier = state_of(initialized_repo)

    result = agent.start()

    assert result.returncode == 0, result.stderr
    upgraded = state_of(initialized_repo)
    assert upgraded["schemaVersion"] == 3
    assert upgraded["stateRevision"] == earlier["stateRevision"] + 1
    for item_id, record in earlier["items"].items():
        assert _without_added(upgraded["items"][item_id], version) == record, item_id
    assert upgraded["items"]["002"]["applyRoundStart"] == 1
    assert upgraded["approvals"][0]["amendedItems"] == []
    attempts = [a for item in upgraded["items"].values() for a in item["attempts"]]
    assert attempts
    assert all(attempt["usage"] is None for attempt in attempts)

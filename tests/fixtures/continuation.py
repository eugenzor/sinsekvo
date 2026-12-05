"""What every continuation after an interruption or a crash must leave behind."""

import json
from pathlib import Path

from tests.fixtures.agent import AGENT, SimulatedAgent
from tests.fixtures.fake import FakeOpenSpec


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def completed_attempts(repo: Path) -> dict[str, int]:
    """The number of attempts of each completed item."""
    state = json.loads((_runtime(repo) / "state.json").read_text())
    return {
        item_id: len(item["attempts"])
        for item_id, item in state["items"].items()
        if item["status"] == "completed"
    }


def continue_in_new_session(agent: SimulatedAgent) -> SimulatedAgent:
    """End the session and invoke Apply again from a new one; drive the plan to its end."""
    agent.end_session()
    successor = agent.new_session()
    started = successor.start()
    if started.returncode == 6:
        assert successor.approve().returncode == 0
        started = successor.start()
    assert started.returncode == 0, started.stdout + started.stderr
    if started.json()["runId"] is not None:
        last = successor.drive()
        assert last.next["disposition"] == "completed", last
        assert successor.release().returncode == 0
    return successor


def assert_consistent(
    repo: Path, fake: FakeOpenSpec, items: int, earlier: dict[str, int] | None = None
) -> None:
    """The plan completed, each change was created and archived once, the log is whole."""
    state = json.loads((_runtime(repo) / "state.json").read_text())
    assert state["status"] in ("completed", "archived"), state["status"]
    commands = [argv[:2] for argv in fake.invocations_by(AGENT)]
    assert commands.count(["new", "change"]) == items
    assert sum(1 for argv in commands if argv[0] == "archive") == items
    archive = repo / "openspec" / "changes" / "archive"
    for number in range(1, items + 1):
        change = f"sv-demo-{number:03d}-step"
        assert len([p for p in archive.iterdir() if p.name.endswith(f"-{change}")]) == 1
    for item_id, count in (earlier or {}).items():
        assert len(state["items"][item_id]["attempts"]) == count
    revisions = [
        json.loads(line)["stateRevision"]
        for line in (_runtime(repo) / "events.jsonl").read_text().splitlines()
    ]
    assert revisions == list(range(1, state["stateRevision"] + 1))
    location = (
        repo / state["archive"]["path"]
        if state["status"] == "archived"
        else repo / "sinsekvo" / "plans" / "demo"
    )
    assert (location / "plan.md").read_bytes().count(b"- [x] Complete") == items

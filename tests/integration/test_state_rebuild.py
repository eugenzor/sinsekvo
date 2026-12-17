"""Rebuilding a missing state.json only from evidence."""

import json
import shutil
from pathlib import Path

from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.engine import events_of, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.reconciling import archive_dirs, complete_through

CHANGE_1 = "sv-demo-001-step"
CHANGE_2 = "sv-demo-002-step"


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def _lose_state_mid_item(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake)
    complete_through(agent, "001")
    agent.open("002", "apply")
    assert agent.pause().returncode == 0
    (_runtime(repo) / "state.json").unlink()
    return agent


def test_rebuild_after_the_state_file_is_lost(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _lose_state_mid_item(initialized_repo, fake_openspec)
    last_revision = events_of(initialized_repo)[-1]["stateRevision"]
    approved = events_of(initialized_repo)[0]["data"]["digest"]

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["state.missing"]
    state = state_of(initialized_repo)
    assert state["stateRevision"] == last_revision + 1
    assert state["approval"]["digest"] == approved
    assert state["status"] == "paused"
    first = state["items"]["001"]
    assert first["status"] == "completed"
    assert (
        first["archivePath"]
        == archive_dirs(initialized_repo, CHANGE_1)[0].relative_to(initialized_repo).as_posix()
    )
    assert first["verification"]["evidence"]["path"].endswith("item-001-verify-1.json")
    second = state["items"]["002"]
    assert (second["status"], second["stage"], second["changeOwned"]) == (
        "pending",
        "explore",
        True,
    )
    assert [(a["stage"], a["number"], a["result"]) for a in second["attempts"]] == [
        ("explore", 1, "interrupted"),
        ("propose", 1, "interrupted"),
        ("apply", 1, "interrupted"),
    ]
    assert state["schemaVersion"] == 3
    assert second["applyRoundStart"] == 2
    assert second["definitionDigest"] is not None
    assert all(attempt["adaptiveRepair"] == [] for attempt in second["attempts"])
    every_attempt = [
        attempt
        for target in [*state["items"].values(), state["final"]]
        for attempt in target["attempts"]
    ]
    assert every_attempt
    assert all(attempt["usage"] is None for attempt in every_attempt)
    event = events_of(initialized_repo)[-1]
    assert event["type"] == "state.reconstructed"
    assert event["data"]["completedItems"] == ["001"]
    assert event["data"]["startedItems"] == ["002"]
    assert all(run["endedAt"] is not None for run in state["runs"])

    successor = agent.new_session()
    assert successor.start().returncode == 0
    offered = successor.next()
    assert (offered["itemId"], offered["stage"], offered["attempt"]) == ("002", "explore", 2)
    last = successor.drive()
    assert last.next["disposition"] == "completed", last
    assert len(archive_dirs(initialized_repo, CHANGE_1)) == 1
    assert [argv[:2] for argv in fake_openspec.invocations_by("agent")].count(
        ["new", "change"]
    ) == 3


def test_event_log_missing_too(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _lose_state_mid_item(initialized_repo, fake_openspec)
    (_runtime(initialized_repo) / "events.jsonl").unlink()

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 3
    assert [f["code"] for f in result.json()["findings"]] == ["state.missing"]
    assert not (_runtime(initialized_repo) / "state.json").exists()


def test_last_approval_names_another_digest(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _lose_state_mid_item(initialized_repo, fake_openspec)
    events = _runtime(initialized_repo) / "events.jsonl"
    approved = events_of(initialized_repo)[0]["data"]["digest"]
    events.write_text(events.read_text().replace(approved, "sha256:" + "0" * 64))

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 3
    finding = result.json()["findings"][0]
    assert finding["code"] == "state.missing"
    assert "the last approval" in finding["message"]
    assert not (_runtime(initialized_repo) / "state.json").exists()


def test_archive_without_completion_evidence(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    (_runtime(initialized_repo) / "state.json").unlink()
    (_runtime(initialized_repo) / "intents" / "item-001-complete.json").unlink()

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 3
    assert [f["code"] for f in result.json()["findings"]] == ["state.missing"]
    assert "item 001" in result.json()["findings"][0]["message"]
    assert not (_runtime(initialized_repo) / "state.json").exists()


def test_verification_evidence_changed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _lose_state_mid_item(initialized_repo, fake_openspec)
    evidence = _runtime(initialized_repo) / "evidence" / "item-001-verify-1.json"
    evidence.write_text(evidence.read_text().replace("follows", "matches"))

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 3
    assert not (_runtime(initialized_repo) / "state.json").exists()
    shutil.rmtree(_runtime(initialized_repo))


def test_rebuild_accepts_version_1_evidence(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """Evidence an earlier release wrote proves a completed item after the upgrade."""
    agent = prepare(initialized_repo, fake_openspec)
    agent.evidence_version = 1
    complete_through(agent, "001")
    agent.open("002", "apply")
    assert agent.pause().returncode == 0
    evidence = _runtime(initialized_repo) / "evidence" / "item-001-verify-1.json"
    assert json.loads(evidence.read_text())["schemaVersion"] == 1
    (_runtime(initialized_repo) / "state.json").unlink()

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 0, result.stderr
    first = state_of(initialized_repo)["items"]["001"]
    assert first["status"] == "completed"
    assert first["verification"]["evidence"]["path"].endswith("item-001-verify-1.json")

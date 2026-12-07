"""The agent session ends before or after a worker's upstream operation (AC-08, AC-09, AC-32)."""

from pathlib import Path

import pytest

from tests.fixtures.agent import prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.continuation import (
    assert_consistent,
    completed_attempts,
    continue_in_new_session,
)
from tests.fixtures.engine import git, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.reconciling import archive_dirs, interrupt_after, plan_file
from tests.fixtures.snapshots import tree_snapshot

ITEMS = 2


@pytest.mark.parametrize("stage", ["propose", "apply", "archive"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_interrupted_around_an_upstream_operation(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, stage: str, when: str
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(ITEMS))
    agent.script[("002", stage, 1)] = "interrupt-before" if when == "before" else "interrupt-after"
    stopped = agent.drive()
    assert stopped.interrupted
    earlier = completed_attempts(initialized_repo)
    item = state_of(initialized_repo)["items"]["002"]
    assert (item["stage"], item["attempts"][-1]["result"]) == (stage, "open")

    successor = continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)
    offered = [step.next for step in successor.history if step.next["disposition"] == "stage"]
    if when == "before" or stage != "archive":
        assert (offered[0]["itemId"], offered[0]["stage"], offered[0]["attemptOpen"]) == (
            "002",
            stage,
            True,
        )
    else:
        assert offered[0]["target"] == "final"


def test_owned_uncommitted_changes(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(ITEMS))
    agent.script[("001", "apply", 1)] = "interrupt-after"
    assert agent.drive().interrupted
    assert "src/" in git(initialized_repo, "status", "--porcelain")
    change = state_of(initialized_repo)["items"]["001"]["changeId"]

    agent.end_session()
    successor = agent.new_session()
    started = successor.start()

    assert started.returncode == 0, started.stderr
    assert successor.next()["changeId"] == change
    assert successor.drive().next["disposition"] == "completed"
    assert_consistent(initialized_repo, fake_openspec, ITEMS)


def test_archived_but_unrecorded_item_is_not_shown_as_complete(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-44: the session ends after the upstream archive, before completion is recorded."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(ITEMS))
    interrupt_after(agent, "001", "archive")
    assert len(archive_dirs(initialized_repo, "sv-demo-001-step")) == 1
    before = tree_snapshot(initialized_repo)

    listed = run_cli("list", "--json", cwd=initialized_repo)
    status = run_cli("status", "demo", "--json", cwd=initialized_repo)
    text = run_cli("list", cwd=initialized_repo)

    assert tree_snapshot(initialized_repo) == before
    lines = plan_file(initialized_repo).read_bytes().split(b"\n")
    assert lines.count(b"- [ ] Complete") == ITEMS
    assert b"- [x] Complete" not in lines
    (entry,) = listed.json()["plans"]
    assert (entry["completedItems"], entry["totalItems"], entry["completedAt"]) == (0, ITEMS, None)
    assert entry["diagnostic"]["code"] == "item.archived_unrecorded"
    assert "0/2 items" in text.stdout
    report = status.json()
    assert report["progress"] == {"completedItems": 0, "totalItems": ITEMS}
    first = report["items"][0]
    assert (first["itemId"], first["checked"], first["status"]) == ("001", False, "running")
    assert first["classification"] == "item.archived_unrecorded"
    assert report["completedAt"] is None

"""The agent session ends before or after a worker's upstream operation (AC-08, AC-09, AC-32)."""

from pathlib import Path

import pytest

from tests.fixtures.agent import prepare
from tests.fixtures.continuation import (
    assert_consistent,
    completed_attempts,
    continue_in_new_session,
)
from tests.fixtures.engine import git, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items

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

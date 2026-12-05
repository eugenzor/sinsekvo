"""A process killed between any two writes; the next session's `run start` continues (AC-18, AC-45).

Each case runs one command through the crash launcher, which ends the process
before its write returns or right after it, as ``SIGKILL`` would. Then the
agent session ends, a new one invokes Apply again and drives the plan to its
end, and :func:`assert_consistent` checks what every continuation must leave.
"""

from pathlib import Path

import pytest

from tests.fixtures.agent import SimulatedAgent, configure, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.continuation import (
    assert_consistent,
    completed_attempts,
    continue_in_new_session,
)
from tests.fixtures.crash import (
    CHECKBOX_WRITE,
    EVENT_APPEND,
    INTENT_WRITE,
    KILLED,
    LOCK_CREATE,
    METADATA_WRITE,
    PLAN_MOVE,
    STATE_WRITE,
    run_crashing,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.reconciling import complete_through, plan_file

ITEMS = 2


def _agent(repo: Path, fake: FakeOpenSpec, *, start: bool = True) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(ITEMS), start=start)
    if start:
        complete_through(agent, "001")
    return agent


def _killed(result_code: int | None) -> None:
    assert result_code == KILLED


@pytest.mark.parametrize("target", [LOCK_CREATE, STATE_WRITE, EVENT_APPEND])
def test_run_start(initialized_repo: Path, fake_openspec: FakeOpenSpec, target: str) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("start", target, "after")
    _killed(agent.start().returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize("stage", ["propose", "apply", "archive"])
@pytest.mark.parametrize("target", [INTENT_WRITE, STATE_WRITE, EVENT_APPEND])
def test_stage_started(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, stage: str, target: str
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    agent.advance_to("002", stage)
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("transition", target, "after")
    step = agent.step()
    _killed(None if step.started is None else step.started.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize("stage", ["explore", "propose", "apply", "verify"])
def test_stage_passed(initialized_repo: Path, fake_openspec: FakeOpenSpec, stage: str) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    agent.open("002", stage)
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("transition", STATE_WRITE, "after")
    step = agent.step()
    _killed(None if step.closed is None else step.closed.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize("target", [INTENT_WRITE, STATE_WRITE, EVENT_APPEND, CHECKBOX_WRITE])
def test_item_completion(initialized_repo: Path, fake_openspec: FakeOpenSpec, target: str) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    agent.open("002", "archive")
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("transition", target, "after")
    step = agent.step()
    _killed(None if step.closed is None else step.closed.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize(
    ("target", "policy"),
    [
        (INTENT_WRITE, False),
        (STATE_WRITE, False),
        (EVENT_APPEND, False),
        (METADATA_WRITE, False),
        (METADATA_WRITE, True),
        (PLAN_MOVE, True),
    ],
)
def test_final_acceptance(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, target: str, policy: bool
) -> None:
    if policy:
        configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = _agent(initialized_repo, fake_openspec)
    agent.open(None, "verify")
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("transition", target, "after")
    step = agent.step()
    _killed(None if step.closed is None else step.closed.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)
    if policy:
        assert not plan_file(initialized_repo).exists()


@pytest.mark.parametrize("command", ["pause", "release"])
@pytest.mark.parametrize("target", [STATE_WRITE, EVENT_APPEND])
def test_run_end(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, command: str, target: str
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    earlier = completed_attempts(initialized_repo)
    agent.crash_on(command, target, "after")
    _killed((agent.pause() if command == "pause" else agent.release()).returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize("target", [STATE_WRITE, EVENT_APPEND])
def test_approval_invalidation(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, target: str
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    offered = agent.next()
    path = plan_file(initialized_repo)
    path.write_bytes(path.read_bytes().replace(b"Implement step 2.", b"Implement step two."))
    earlier = completed_attempts(initialized_repo)
    agent.crash_on("transition", target, "after")
    killed = agent.transition(
        offered["itemId"], offered["stage"], "started", revision=offered["stateRevision"]
    )
    _killed(killed.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS, earlier)


@pytest.mark.parametrize("target", [INTENT_WRITE, STATE_WRITE, EVENT_APPEND, PLAN_MOVE])
def test_archive(initialized_repo: Path, fake_openspec: FakeOpenSpec, target: str) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    killed = run_crashing(target, "after", 1, "archive", "demo", cwd=initialized_repo)
    _killed(killed.returncode)

    continue_in_new_session(agent)

    assert_consistent(initialized_repo, fake_openspec, ITEMS)
    assert not plan_file(initialized_repo).exists()
    listed = run_cli("list", cwd=initialized_repo)
    assert listed.stdout == "No plans found.\n"

"""The simulated Apply driver takes one item through every stage."""

from pathlib import Path

from tests.fixtures.agent import GitLog, SimulatedAgent, configure_checks, plan_state
from tests.fixtures.engine import approve, commit_all, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items


def test_one_item_through_every_stage(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure_checks(initialized_repo)
    plan = write_demo_plan(initialized_repo, chained_items(1))
    commit_all(initialized_repo)
    approve(initialized_repo)
    git_log = GitLog(tmp_path)
    agent = SimulatedAgent(initialized_repo, fake_openspec, git_log=git_log)
    assert agent.start().returncode == 0

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    stages = [step.next["stage"] for step in agent.history if step.next["disposition"] == "stage"]
    assert stages == ["explore", "propose", "apply", "verify", "archive", "verify"]
    assert [step.next["target"] for step in agent.history][-2:] == ["final", None]
    assert b"- [x] Complete" in plan.read_bytes()
    state = plan_state(initialized_repo)
    assert state["status"] == "completed"
    assert state["items"]["001"]["status"] == "completed"
    assert fake_openspec.only_read_commands_were_used()
    assert [argv[0] for argv in fake_openspec.invocations_by("agent")] == ["new", "archive"]
    assert git_log.subcommands()
    assert set(git_log.subcommands()) <= {"rev-parse", "status", "ls-files"}

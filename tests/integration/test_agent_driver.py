"""The simulated Apply driver takes one item through every stage."""

import json
from pathlib import Path

from sinsekvo.verification.evidence import ImplementationEvidence, parse_evidence
from tests.fixtures.agent import (
    FLAKY_TEST,
    GitLog,
    SimulatedAgent,
    configure_checks,
    plan_state,
    prepare,
)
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


def _archived_tasks(repo: Path, change_id: str) -> str:
    archive = repo / "openspec" / "changes" / "archive"
    (directory,) = [entry for entry in archive.iterdir() if entry.name.endswith(change_id)]
    return (directory / "tasks.md").read_text()


def test_driver_repairs_the_file_an_outside_finding_names(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("001", "verify", 1)] = "fail-outside"
    agent.script[("001", "apply", 2)] = "repair"

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    item = plan_state(initialized_repo)["items"]["001"]
    verify = [attempt for attempt in item["attempts"] if attempt["stage"] == "verify"]
    failed = parse_evidence(
        (initialized_repo / verify[0]["evidence"]["path"]).read_bytes(), "verify 1"
    )
    assert failed.outside_files() == [FLAKY_TEST]
    apply = [attempt for attempt in item["attempts"] if attempt["stage"] == "apply"]
    assert [attempt["adaptiveRepair"] for attempt in apply] == [[], [FLAKY_TEST]]
    repaired = parse_evidence(
        (initialized_repo / apply[1]["evidence"]["path"]).read_bytes(), "apply 2"
    )
    assert isinstance(repaired, ImplementationEvidence)
    assert repaired.repaired_files() == [FLAKY_TEST]
    assert (initialized_repo / FLAKY_TEST).read_text() == "# repaired by item 001\n"
    assert f"- [x] Repair {FLAKY_TEST}" in _archived_tasks(initialized_repo, "sv-demo-001-step")
    report = (initialized_repo / "sinsekvo" / "plans" / "demo" / "report.md").read_text()
    assert f"- Item 001 repaired {FLAKY_TEST} in apply attempt 2\n" in report


def test_driver_writes_an_approved_amendment_and_its_propose_worker_adds_tasks(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.advance_to("001", "verify")
    assert agent.release().returncode == 0
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    before = plan.read_bytes()

    approved = agent.amend("001", "Also repair the test stub.", "The stub fails on its own")

    assert approved.returncode == 0, approved.stderr
    assert approved.json()["approval"]["amendedItems"] == ["001"]
    assert approved.json()["approval"]["note"] == "The stub fails on its own"
    metadata = json.loads((plan.parent / "metadata.json").read_text())
    last_revision = metadata["proposalRevisions"][-1]
    assert (last_revision["revision"], last_revision["digest"]) == (
        2,
        approved.json()["approval"]["digest"],
    )
    after = plan.read_bytes()
    assert (
        after.replace(b"\nAlso repair the test stub.", b"").replace(
            b"- Revision: 2", b"- Revision: 1"
        )
        == before
    )
    assert agent.start().returncode == 0
    offered = agent.next()
    assert (offered["itemId"], offered["stage"]) == ("001", "propose")
    assert agent.context("001")["amended"] is True

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    tasks = _archived_tasks(initialized_repo, "sv-demo-001-step")
    assert "- [x] 9.1 Amended work 1\n- [x] 9.2 Amended work 2\n" in tasks
    assert "- [ ]" not in tasks
    report = (initialized_repo / "sinsekvo" / "plans" / "demo" / "report.md").read_text()
    assert "- Revision 2 amended 001: The stub fails on its own\n" in report


def test_driver_commits_what_run_start_names(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2), start=False)
    assert agent.amend("002", "Name the output file.", "Clearer output").returncode == 0

    started = agent.start()

    assert started.returncode == 0, started.stderr
    assert started.json()["commit"] == {"message": "Plan demo revision 2"}
    assert agent.commits == ["Plan demo revision 2"]
    assert agent.git("status", "--porcelain") == ""

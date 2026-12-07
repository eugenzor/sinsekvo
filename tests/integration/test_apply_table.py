"""Specification section 6.3.1: one test per row of the Apply table, driving `run start`."""

import shutil
from pathlib import Path

from tests.fixtures.agent import configure, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import digest_of, lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.runtime import runtime_snapshot
from tests.fixtures.snapshots import tree_snapshot


def test_row_proposed_not_started(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime" / "demo")

    refused = agent.start()

    assert (refused.returncode, refused.json()["error"]["code"]) == (6, "approval.missing")
    assert digest_of(initialized_repo) in refused.json()["error"]["remediation"] or (
        "plan approve demo" in refused.json()["error"]["remediation"]
    )
    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0
    assert (agent.next()["itemId"], agent.next()["stage"]) == ("001", "explore")


def test_row_approved_paused_interrupted(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)
    approvals = len(state_of(initialized_repo)["approvals"])
    assert agent.start().returncode == 0
    agent.advance_to("001", "propose")
    assert agent.pause().returncode == 0
    assert agent.start().returncode == 0
    agent.open("001", "propose")
    agent.end_session()
    successor = agent.new_session()

    result = successor.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["interruptedRun"] == agent.run_id
    assert len(state_of(initialized_repo)["approvals"]) == approvals
    offered = successor.next()
    assert (offered["itemId"], offered["stage"], offered["attemptOpen"]) == ("001", "propose", True)


def test_row_partially_implemented(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    (initialized_repo / "src").mkdir(exist_ok=True)
    (initialized_repo / "src" / "item_001.txt").write_text("half of the implementation\n")
    agent.end_session()
    successor = agent.new_session()

    result = successor.start()

    assert result.returncode == 0, result.stderr
    offered = successor.next()
    assert (offered["changeId"], offered["stage"], offered["attempt"], offered["attemptOpen"]) == (
        "sv-demo-001-step",
        "apply",
        1,
        True,
    )
    assert successor.drive().next["disposition"] == "completed"


def test_row_blocked(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "block"
    agent.drive()
    assert agent.release().returncode == 0

    resumed = agent.start()

    assert resumed.returncode == 0, resumed.stderr
    assert resumed.json()["resumedTargets"] == ["001"]
    agent.script[("001", "apply", 2)] = "block"
    agent.drive()
    assert agent.release().returncode == 0
    refused = agent.start()
    assert (refused.returncode, refused.json()["error"]["code"]) == (3, "run.blocked")
    assert not lock_path(initialized_repo).exists()


def test_row_running_with_a_live_owner(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    before = runtime_snapshot(initialized_repo)

    result = agent.new_session().start()

    assert (result.returncode, result.json()["error"]["code"]) == (5, "lock.held")
    assert runtime_snapshot(initialized_repo) == before


def test_row_all_items_completed_final_pending(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.advance_to(None, "verify")
    item_attempts = len(state_of(initialized_repo)["items"]["001"]["attempts"])
    assert agent.pause().returncode == 0

    assert agent.start().returncode == 0

    offered = agent.next()
    assert (offered["target"], offered["stage"]) == ("final", "verify")
    assert agent.drive().next["disposition"] == "completed"
    assert len(state_of(initialized_repo)["items"]["001"]["attempts"]) == item_attempts


def test_row_completed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    assert agent.release().returncode == 0
    before = runtime_snapshot(initialized_repo)

    result = agent.start()

    assert result.returncode == 0
    assert (result.json()["status"], result.json()["runId"]) == ("completed", None)
    assert runtime_snapshot(initialized_repo) == before


def test_row_archived(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    assert agent.release().returncode == 0
    before = runtime_snapshot(initialized_repo)

    result = run_cli("run", "start", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["status"], document["runId"]) == ("archived", None)
    assert document["archivePath"].startswith("sinsekvo/archive/")
    assert runtime_snapshot(initialized_repo) == before


def test_start_of_finished_plans_changes_no_file_or_time(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-34: Apply of a completed, then of an archived plan: no execution, no mutation."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    invocations = len(fake_openspec.invocations())
    before = tree_snapshot(initialized_repo)

    completed = [agent.start() for _ in range(2)]

    assert [result.returncode for result in completed] == [0, 0]
    assert completed[0].stdout == completed[1].stdout
    document = completed[0].json()
    assert (document["status"], document["runId"], document["runToken"]) == (
        "completed",
        None,
        None,
    )
    assert tree_snapshot(initialized_repo) == before
    assert len(fake_openspec.invocations()) == invocations

    assert run_cli("archive", "demo", cwd=initialized_repo).returncode == 0
    archived_before = tree_snapshot(initialized_repo)
    assert any(key.startswith("sinsekvo/archive/") for key in archived_before)
    invocations = len(fake_openspec.invocations())

    archived = [agent.start() for _ in range(2)]

    assert [result.returncode for result in archived] == [0, 0]
    assert archived[0].stdout == archived[1].stdout
    document = archived[0].json()
    assert (document["status"], document["runId"], document["runToken"]) == ("archived", None, None)
    assert document["archivePath"].startswith("sinsekvo/archive/")
    assert tree_snapshot(initialized_repo) == archived_before
    assert len(fake_openspec.invocations()) == invocations

"""Specification section 9.4: one test per row of the recovery table, driving `run start`."""

import json
import shutil
from pathlib import Path

from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.engine import lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.processes import dead_pid
from tests.fixtures.reconciling import (
    archive_dirs,
    change_dir,
    complete_through,
    copy_archive,
    interrupt_after,
    plan_file,
    set_checkbox,
)

CHANGE_1 = "sv-demo-001-step"


def _restart(agent: SimulatedAgent) -> tuple[SimulatedAgent, int, dict[str, object]]:
    """End the session and invoke Apply again as a new one."""
    agent.end_session()
    successor = agent.new_session()
    result = successor.start()
    return successor, result.returncode, result.json()


def _refused(code: int, document: dict[str, object], expected: str) -> None:
    error = document["error"]
    assert isinstance(error, dict)
    assert (code, error["code"]) == (3, expected)


def test_row_no_change_proposal_not_started(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "propose")

    successor, code, _ = _restart(agent)

    assert code == 0
    offered = successor.next()
    assert (offered["stage"], offered["attemptOpen"]) == ("propose", True)
    assert not change_dir(initialized_repo, CHANGE_1).exists()


def test_row_plan_owned_active_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "propose")

    successor, code, _ = _restart(agent)

    assert code == 0
    offered = successor.next()
    assert (offered["changeId"], offered["stage"]) == (CHANGE_1, "propose")
    assert successor.drive().next["disposition"] == "completed"
    assert [argv[:2] for argv in fake_openspec.invocations_by("agent")].count(
        ["new", "change"]
    ) == 3


def test_row_implementation_partially_applied(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "apply")

    successor, code, _ = _restart(agent)

    assert code == 0
    offered = successor.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"]) == ("apply", 1, True)


def test_row_verified_archive_exists_active_absent(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")

    successor, code, document = _restart(agent)

    assert code == 0
    repairs = document["repairs"]
    assert isinstance(repairs, list)
    assert "item.archived_unrecorded" in [repair["code"] for repair in repairs]
    assert state_of(initialized_repo)["items"]["001"]["status"] == "completed"
    assert successor.next()["itemId"] == "002"


def test_row_both_active_and_archived(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    shutil.copytree(
        change_dir(initialized_repo, CHANGE_1),
        initialized_repo / "openspec" / "changes" / "archive" / f"2026-12-01-{CHANGE_1}",
    )

    _, code, document = _restart(agent)

    _refused(code, document, "item.active_and_archived")
    assert not lock_path(initialized_repo).exists()


def test_row_expected_change_missing(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    shutil.rmtree(change_dir(initialized_repo, CHANGE_1))

    _, code, document = _restart(agent)

    _refused(code, document, "item.change_missing")
    assert not change_dir(initialized_repo, CHANGE_1).exists()


def test_row_unknown_or_duplicate_archive_matches(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    copy_archive(initialized_repo, CHANGE_1, f"2026-11-30-{CHANGE_1}")

    successor, code, document = _restart(agent)

    _refused(code, document, "item.archive_ambiguous")
    shutil.rmtree(archive_dirs(initialized_repo, CHANGE_1)[0])
    (archive_dirs(initialized_repo, CHANGE_1)[0] / "design.md").write_text("# Unknown\n")
    unknown = successor.start()
    _refused(unknown.returncode, unknown.json(), "item.archive_unverified")
    assert state_of(initialized_repo)["items"]["001"]["status"] == "running"


def test_row_approved_content_changed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    path = plan_file(initialized_repo)
    path.write_bytes(path.read_bytes().replace(b"Implement step 2.", b"Implement step two."))

    _, code, document = _restart(agent)

    error = document["error"]
    assert isinstance(error, dict)
    assert (code, error["code"]) == (6, "approval.digest_mismatch")
    assert state_of(initialized_repo)["status"] == "proposed"


def test_row_completed_checkpoint_checkbox_unchecked(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    attempts = len(state_of(initialized_repo)["items"]["001"]["attempts"])

    successor, code, _ = _restart(agent)

    assert code == 0
    assert b"- [x] Complete" in plan_file(initialized_repo).read_bytes()
    assert len(state_of(initialized_repo)["items"]["001"]["attempts"]) == attempts
    assert successor.next()["itemId"] == "002"


def test_row_checkbox_checked_without_evidence(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=True)

    _, code, document = _restart(agent)

    _refused(code, document, "plan.checkbox_without_completion")
    assert state_of(initialized_repo)["items"]["001"]["status"] == "pending"


def _creator_exited(repo: Path) -> None:
    """In process, the lock's creator is the test process; a real `run start` has exited."""
    lock = json.loads(lock_path(repo).read_text())
    lock["createdByPid"] = dead_pid()
    lock_path(repo).write_text(json.dumps(lock))


def test_row_runtime_state_missing(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    runtime = initialized_repo / "sinsekvo" / ".runtime" / "demo"
    (runtime / "state.json").unlink()
    _creator_exited(initialized_repo)

    successor, code, document = _restart(agent)

    assert code == 0
    repairs = document["repairs"]
    assert isinstance(repairs, list)
    assert repairs[0]["code"] == "state.missing"
    assert successor.next()["itemId"] == "002"
    (runtime / "state.json").unlink()
    (runtime / "events.jsonl").unlink()
    _creator_exited(initialized_repo)
    successor.end_session()
    refused = successor.new_session().start()
    _refused(refused.returncode, refused.json(), "state.missing")


def test_row_verification_failed_or_stale(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "archive")
    (initialized_repo / "src" / "item_001.txt").write_text("edited after verification\n")

    successor, code, document = _restart(agent)

    assert code == 0
    repairs = document["repairs"]
    assert isinstance(repairs, list)
    assert [repair["code"] for repair in repairs][-1] == "verification.stale"
    offered = successor.next()
    assert (offered["stage"], offered["attemptOpen"]) == ("verify", False)

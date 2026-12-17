"""``sinsekvo run recover``: the safe repairs, the blocking findings and the lock."""

import json
import shutil
import socket
from pathlib import Path
from typing import Any

from tests.fixtures.agent import SimulatedAgent, plan_state, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.crash import CHECKBOX_WRITE, KILLED, METADATA_WRITE, STATE_WRITE
from tests.fixtures.engine import commit_all, events_of, lock_path, state_of, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items, stages_of, strip_stages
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
from tests.fixtures.snapshots import content_snapshot

CHANGE_1 = "sv-demo-001-step"
CHANGE_2 = "sv-demo-002-step"


def _recover(agent: SimulatedAgent, *flags: str) -> CliResult:
    return agent.cli("run", "recover", "demo", "--json", *flags)


def _report(result: CliResult) -> dict[str, Any]:
    return result.json()


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def _paused_after_first_item(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    return agent


# The command


def test_structured_report_of_a_repaired_checkmark(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _paused_after_first_item(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=False)

    result = run_cli("run", "recover", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert set(document) == {
        "schemaVersion",
        "planId",
        "status",
        "stateRevision",
        "repairs",
        "findings",
        "blocked",
    }
    assert [(r["code"], r["itemId"]) for r in document["repairs"]] == [
        ("plan.checkbox_missing", "001")
    ]
    assert (document["findings"], document["blocked"]) == ([], False)
    assert b"- [x] Complete" in plan_file(initialized_repo).read_bytes()
    assert not lock_path(initialized_repo).exists()
    assert agent.run_id


def test_nothing_to_repair(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _paused_after_first_item(initialized_repo, fake_openspec)
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = run_cli("run", "recover", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    assert result.json()["repairs"] == []
    assert content_snapshot(initialized_repo / "sinsekvo") == before
    assert not lock_path(initialized_repo).exists()


def test_repeated_recovery(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    first = _recover(agent)
    assert first.returncode == 0, first.stderr
    before = content_snapshot(initialized_repo / "sinsekvo")

    second = _recover(agent)

    assert second.returncode == 0, second.stderr
    assert second.json()["repairs"] == []
    assert content_snapshot(initialized_repo / "sinsekvo") == before


def test_unknown_plan(initialized_repo: Path) -> None:
    result = run_cli("run", "recover", "nothing", "--json", cwd=initialized_repo)

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.not_found"


# The lock


def test_another_live_run_holds_the_lock(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=True)
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = run_cli("run", "recover", "demo", "--json", cwd=initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (5, "lock.held")
    assert content_snapshot(initialized_repo / "sinsekvo") == before


def test_recovery_by_the_active_run(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    lock_before = lock_path(initialized_repo).read_bytes()
    assert agent.next()["code"] == "plan.checkbox_missing"

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["plan.checkbox_missing"]
    assert b"- [x] Complete" in plan_file(initialized_repo).read_bytes()
    assert lock_path(initialized_repo).read_bytes() == lock_before
    assert state_of(initialized_repo)["run"]["runId"] == agent.run_id
    offered = agent.next()
    assert (offered["disposition"], offered["itemId"]) == ("stage", "002")


def test_wrong_token(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token[::-1])

    assert (result.returncode, result.json()["error"]["code"]) == (5, "lock.not_owner")
    assert content_snapshot(initialized_repo / "sinsekvo") == before


def test_command_lock_of_a_dead_approval_is_cleared(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    commit_all(initialized_repo)
    pid = dead_pid()
    lock_path(initialized_repo).write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "lockId": "dead-approval",
                "kind": "command",
                "planId": "demo",
                "command": "plan approve",
                "runId": None,
                "tokenDigest": None,
                "createdByPid": pid,
                "owner": {"host": socket.gethostname(), "user": "someone", "pid": pid},
                "acquiredAt": "2026-12-01T10:00:00Z",
                "heartbeatAt": "2026-12-01T10:00:00Z",
            }
        )
    )

    result = run_cli("run", "recover", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    assert result.json()["status"] == "proposed"
    assert not lock_path(initialized_repo).exists()
    assert not _runtime(initialized_repo).exists()


# Blocking findings


def test_checkmark_without_evidence(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _paused_after_first_item(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "002", checked=True)
    plan_before = plan_file(initialized_repo).read_bytes()

    result = _recover(agent)

    assert result.returncode == 3
    assert [f["code"] for f in result.json()["findings"]] == ["plan.checkbox_without_completion"]
    assert result.json()["blocked"] is True
    assert plan_file(initialized_repo).read_bytes() == plan_before
    assert state_of(initialized_repo)["items"]["002"]["status"] == "pending"


def test_active_and_archived_copies(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    assert agent.pause().returncode == 0
    archive = initialized_repo / "openspec" / "changes" / "archive" / f"2026-12-01-{CHANGE_1}"
    shutil.copytree(change_dir(initialized_repo, CHANGE_1), archive)
    before = content_snapshot(initialized_repo / "openspec")

    result = _recover(agent)

    assert result.returncode == 3
    assert [f["code"] for f in result.json()["findings"]] == ["item.active_and_archived"]
    assert content_snapshot(initialized_repo / "openspec") == before


def test_missing_expected_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    assert agent.pause().returncode == 0
    shutil.rmtree(change_dir(initialized_repo, CHANGE_1))

    result = _recover(agent)

    assert result.returncode == 3
    assert [f["code"] for f in result.json()["findings"]] == ["item.change_missing"]
    assert not change_dir(initialized_repo, CHANGE_1).exists()


def test_duplicate_archive_matches(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    copy_archive(initialized_repo, CHANGE_1, f"2026-11-30-{CHANGE_1}")

    result = _recover(agent)

    assert result.returncode == 3
    assert "item.archive_ambiguous" in [f["code"] for f in result.json()["findings"]]
    assert state_of(initialized_repo)["items"]["001"]["status"] == "running"


def test_safe_repair_next_to_a_blocking_finding(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.open("002", "apply")
    assert agent.pause().returncode == 0
    set_checkbox(initialized_repo, "001", checked=False)
    shutil.copytree(
        change_dir(initialized_repo, CHANGE_2),
        initialized_repo / "openspec" / "changes" / "archive" / f"2026-12-01-{CHANGE_2}",
    )

    result = _recover(agent)

    assert result.returncode == 3
    document = result.json()
    assert [(r["code"], r["itemId"]) for r in document["repairs"]] == [
        ("plan.checkbox_missing", "001")
    ]
    assert [(f["code"], f["itemId"]) for f in document["findings"]] == [
        ("item.active_and_archived", "002")
    ]
    assert b"### 001" in plan_file(initialized_repo).read_bytes()
    assert state_of(initialized_repo)["items"]["001"]["status"] == "completed"


# Bookkeeping after an archive and after final acceptance


def test_archive_before_the_checkpoint_is_recorded(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    verification = state_of(initialized_repo)["items"]["001"]["verification"]
    invocations = list(fake_openspec.invocations_by("agent"))

    result = _recover(agent)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == [
        "run.interrupted",
        "item.archived_unrecorded",
    ]
    item = state_of(initialized_repo)["items"]["001"]
    archives = archive_dirs(initialized_repo, CHANGE_1)
    assert len(archives) == 1
    assert item["status"] == "completed"
    assert item["archivePath"] == archives[0].relative_to(initialized_repo).as_posix()
    assert item["verification"] == verification
    assert item["attempts"][-1]["result"] == "passed"
    assert events_of(initialized_repo)[-1]["data"]["recovered"] is True
    assert b"- [x] Complete" in plan_file(initialized_repo).read_bytes().split(b"### 002")[0]
    assert fake_openspec.invocations_by("agent") == invocations


def test_archived_change_edited_after_the_interruption(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    (archive_dirs(initialized_repo, CHANGE_1)[0] / "design.md").write_text("# Edited\n")

    result = _recover(agent)

    assert result.returncode == 3
    assert "item.archive_unverified" in [f["code"] for f in result.json()["findings"]]
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "archive")


def _crash_final_acceptance(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(1))
    agent.open(None, "verify")
    agent.crash_on("transition", STATE_WRITE, "before")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == KILLED, step.closed
    assert (_runtime(repo) / "intents" / "final-complete.json").exists()
    return agent


def test_final_acceptance_after_its_intent(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _crash_final_acceptance(initialized_repo, fake_openspec)

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["plan.acceptance_unrecorded"]
    state = state_of(initialized_repo)
    assert state["status"] == "completed"
    assert len(state["final"]["attempts"]) == 1
    metadata = json.loads((plan_file(initialized_repo).parent / "metadata.json").read_text())
    assert metadata["completion"]["completedAt"] == state["completedAt"]


def test_report_changed_after_the_interruption(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _crash_final_acceptance(initialized_repo, fake_openspec)
    report = plan_file(initialized_repo).parent / "report.md"
    report.write_text(report.read_text() + "Edited.\n")

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token)

    assert result.returncode == 0, result.stderr
    assert result.json()["repairs"] == []
    offered = agent.next()
    assert (offered["target"], offered["stage"], offered["attemptOpen"]) == (
        "final",
        "verify",
        True,
    )


# Checkmarks, interrupted runs, stale verification and the completion record


def test_killed_before_the_checkbox_write(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "archive")
    agent.crash_on("transition", CHECKBOX_WRITE, "before")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == KILLED
    plan_before = plan_file(initialized_repo).read_bytes()
    attempts = len(state_of(initialized_repo)["items"]["001"]["attempts"])
    found = run_cli("run", "reconcile", "demo", "--json", cwd=initialized_repo).json()
    assert [(f["code"], f["itemId"]) for f in found["findings"]] == [
        ("plan.checkbox_missing", "001")
    ]
    assert b"#### Stages" not in plan_before

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["plan.checkbox_missing"]
    plan_after = plan_file(initialized_repo).read_bytes()
    section = stages_of(plan_after, "001")
    assert section is not None
    assert section.startswith(b"\n#### Stages\n")
    unchanged = strip_stages(plan_after)
    assert len(unchanged) == len(plan_before)
    assert sum(1 for a, b in zip(plan_before, unchanged, strict=True) if a != b) == 1
    approval = state_of(initialized_repo)["approval"]["digest"]
    assert (
        run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo).json()["digest"][
            "value"
        ]
        == approval
    )
    assert len(state_of(initialized_repo)["items"]["001"]["attempts"]) == attempts
    assert len(archive_dirs(initialized_repo, CHANGE_1)) == 1


def test_manually_unchecked_completed_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _paused_after_first_item(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=False)
    state_before = (_runtime(initialized_repo) / "state.json").read_bytes()

    result = _recover(agent)

    assert result.returncode == 0, result.stderr
    assert (_runtime(initialized_repo) / "state.json").read_bytes() == state_before
    successor = agent.new_session()
    assert successor.start().returncode == 0
    assert successor.next()["itemId"] == "002"


def test_session_died_mid_item(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.open("002", "apply")
    agent.end_session()

    result = _recover(agent)

    assert result.returncode == 0, result.stderr
    state = state_of(initialized_repo)
    assert state["run"] is None
    assert state["runs"][-1]["endReason"] == "interrupted"
    assert state["status"] == "paused"
    item = state["items"]["002"]
    assert (item["status"], item["stage"], item["attempts"][-1]["result"]) == (
        "running",
        "apply",
        "open",
    )
    assert not lock_path(initialized_repo).exists()


def test_stale_verification_returns_to_verify(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "archive")
    assert agent.pause().returncode == 0
    (initialized_repo / "src" / "item_001.txt").write_text("edited after verification\n")

    result = _recover(agent)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["verification.stale"]
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"], item["verification"]) == ("running", "verify", None)
    assert not any(attempt["stage"] == "archive" for attempt in item["attempts"])


def test_killed_before_the_completion_record(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.open(None, "verify")
    agent.crash_on("transition", METADATA_WRITE, "before")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == KILLED, step.closed
    state_before = state_of(initialized_repo)

    result = _recover(agent, "--run-id", agent.run_id, "--run-token", agent.token)

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["metadata.completion_missing"]
    metadata = json.loads((plan_file(initialized_repo).parent / "metadata.json").read_text())
    state = state_of(initialized_repo)
    assert metadata["completion"]["completedAt"] == state["completedAt"]
    assert (state["completedAt"], state["updatedAt"]) == (
        state_before["completedAt"],
        state_before["updatedAt"],
    )


def test_changed_approved_content_stops_recovery(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _paused_after_first_item(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=False)
    path = plan_file(initialized_repo)
    path.write_bytes(path.read_bytes().replace(b"Implement step 3.", b"Implement step three."))
    plan_before = path.read_bytes()

    result = _recover(agent)

    assert result.returncode == 6
    assert result.json()["error"]["code"] == "approval.digest_mismatch"
    assert plan_state(initialized_repo)["status"] == "proposed"
    assert path.read_bytes() == plan_before
    assert not lock_path(initialized_repo).exists()

"""``run start``, ``run heartbeat``, ``run pause`` and ``run release``, and invalidation."""

import json
import re
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from sinsekvo.core.clock import utc_now
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.persistence.lock import acquire, new_run_credentials
from tests.fixtures.agent import SimulatedAgent, configure, plan_state, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import (
    approve,
    commit_all,
    digest_of,
    events_of,
    lock_path,
    start,
    start_competing,
    state_of,
    write_demo_plan,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plan_edits import APPROVED_CONTENT_EDITS, edit_approved_content
from tests.fixtures.plans import chained_items, write_plan
from tests.fixtures.processes import living_process
from tests.fixtures.release import SKILL_VERSIONS
from tests.fixtures.runtime import runtime_snapshot

DEFAULT_ROUTING = {
    "explore": {"worker": "sinsekvo-openspec-explore", "model": "fable", "effort": "high"},
    "propose": {"worker": "sinsekvo-openspec-propose", "model": "fable", "effort": "high"},
    "apply": {"worker": "sinsekvo-openspec-apply", "model": "opus", "effort": "medium"},
    "verify": {"worker": "sinsekvo-verify", "model": "fable", "effort": "high"},
    "archive": {"worker": "sinsekvo-openspec-archive", "model": "sonnet", "effort": "medium"},
}


def _ready(repo: Path) -> None:
    write_demo_plan(repo)
    commit_all(repo)
    approve(repo)


def test_first_start(initialized_repo: Path) -> None:
    _ready(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert set(document) == {
        "schemaVersion",
        "planId",
        "runId",
        "runToken",
        "stateRevision",
        "status",
        "configDigest",
        "provenanceDigest",
        "acknowledgedProvenance",
        "routing",
        "skillVersions",
        "baseline",
        "autoCommit",
        "commit",
        "resumed",
        "resumedTargets",
        "returnedToApply",
        "repairs",
        "interruptedRun",
        "lockTakenOver",
        "completedAt",
        "archivePath",
    }
    assert (document["repairs"], document["interruptedRun"], document["lockTakenOver"]) == (
        [],
        None,
        None,
    )
    assert document["skillVersions"] == SKILL_VERSIONS
    assert document["provenanceDigest"].startswith("sha256:")
    assert (document["status"], document["resumed"], document["stateRevision"]) == (
        "running",
        False,
        2,
    )
    assert document["routing"] == DEFAULT_ROUTING
    assert document["baseline"]["clean"] is True
    assert document["autoCommit"] is True
    lock = json.loads(lock_path(initialized_repo).read_text())
    assert (lock["kind"], lock["runId"], lock["planId"]) == ("run", document["runId"], "demo")
    assert document["runToken"] not in lock_path(initialized_repo).read_text()
    state = state_of(initialized_repo)
    assert state["run"]["runId"] == document["runId"]
    assert state["runs"] == [state["run"]]
    assert state["run"]["routing"] == DEFAULT_ROUTING
    assert events_of(initialized_repo)[-1]["type"] == "run.started"


def test_text_output(initialized_repo: Path) -> None:
    _ready(initialized_repo)

    result = run_cli("run", "start", "demo", cwd=initialized_repo)

    lines = result.stdout.splitlines()
    assert lines[0].startswith("Started run ")
    assert lines[1].startswith("Run token: ")
    assert lines[-1] == "Automatic commits: on"


def test_snapshot_digest_equals_the_doctor_digest(initialized_repo: Path) -> None:
    _ready(initialized_repo)

    document = start(initialized_repo).json()

    doctor = run_cli("doctor", "--json", cwd=initialized_repo).json()
    assert document["configDigest"] == doctor["configuration"]["digest"]


def test_competing_runner_changes_nothing(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    first = start(initialized_repo).json()
    before = runtime_snapshot(initialized_repo)

    with living_process() as other_session:
        second = start_competing(initialized_repo, other_session)

    assert second.returncode == 5
    assert second.json()["error"]["code"] == "lock.held"
    assert first["runId"] in second.stderr
    assert "`demo`" in second.stderr
    assert runtime_snapshot(initialized_repo) == before


def test_runner_for_another_plan(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    write_demo_plan(initialized_repo, chained_items(1, "other"), plan_id="other")
    commit_all(initialized_repo)
    approve(initialized_repo, "other")
    start(initialized_repo)
    before = runtime_snapshot(initialized_repo)

    result = start(initialized_repo, "other")

    assert result.returncode == 5
    assert runtime_snapshot(initialized_repo) == before


def test_day_old_heartbeat_is_not_taken_over(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    credentials = new_run_credentials()
    acquire(
        ProjectLayout(initialized_repo),
        kind="run",
        plan_id="demo",
        command="run start",
        at=utc_now() - timedelta(days=1),
        run_id=credentials.run_id,
        token=credentials.token,
    )
    before = lock_path(initialized_repo).read_bytes()

    result = start(initialized_repo)

    assert result.returncode == 5
    assert lock_path(initialized_repo).read_bytes() == before


def test_unsupported_openspec_fails_preflight(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _ready(initialized_repo)
    fake_openspec.set_version("1.9.0")
    before = runtime_snapshot(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "preflight.failed"
    assert "error: [openspec.version] OpenSpec 1.9.0 is not supported" in result.stderr
    assert "fix: install a supported OpenSpec release" in result.stderr
    assert runtime_snapshot(initialized_repo) == before
    assert not lock_path(initialized_repo).exists()


def test_missing_workflow_skill_fails_preflight(initialized_repo: Path, home_dir: Path) -> None:
    _ready(initialized_repo)
    shutil.rmtree(home_dir / ".claude" / "skills" / "openspec-apply-change")

    result = start(initialized_repo)

    assert result.returncode == 4
    assert "[openspec.workflows]" in result.stderr


def test_preflight_outside_git(initialized_repo: Path, tmp_path: Path) -> None:
    _ready(initialized_repo)
    shutil.rmtree(initialized_repo / ".git")

    result = run_cli(
        "run",
        "start",
        "demo",
        "--json",
        cwd=initialized_repo,
        env={"GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert result.returncode == 4
    assert "[repository.git]" in result.stderr


def test_never_approved(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    commit_all(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 6
    assert result.json()["error"]["code"] == "approval.missing"
    assert list((initialized_repo / "sinsekvo" / ".runtime").iterdir()) == []


def test_invalid_plan_releases_the_lock(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    write_plan(initialized_repo, "demo", invalid_plan("completion-after-paragraph.md"))

    result = start(initialized_repo)

    assert result.returncode == 2
    assert "error: [plan.content.unexpected]" in result.stderr
    assert not lock_path(initialized_repo).exists()
    assert state_of(initialized_repo)["status"] == "approved"


@pytest.mark.parametrize("edit", sorted(APPROVED_CONTENT_EDITS))
def test_edited_plan_is_invalidated_at_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, edit: str
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    agent.advance_to("001", "apply")
    assert agent.pause().returncode == 0
    before = plan_state(initialized_repo)
    edit_approved_content(initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md", edit)

    refused = agent.start()

    assert refused.returncode == 6
    assert refused.json()["error"]["code"] == "approval.digest_mismatch"
    state = plan_state(initialized_repo)
    assert (state["status"], state["approval"]) == ("proposed", None)
    assert state["approvals"] == before["approvals"]
    assert state["items"] == before["items"]
    assert events_of(initialized_repo)[-1]["type"] == "approval.invalidated"
    assert not lock_path(initialized_repo).exists()

    assert agent.start().returncode == 6
    assert agent.approve().returncode == 0
    resumed = agent.start()
    assert resumed.returncode == 0
    assert resumed.json()["resumed"] is True
    assert agent.next()["itemId"] == "001"
    assert agent.next()["stage"] == "apply"
    assert len(plan_state(initialized_repo)["approvals"]) == 2


def test_pause_and_continue_keep_progress(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    first_run = agent.run_id
    agent.open("002", "apply")
    paused = agent.pause()
    assert paused.returncode == 0
    before = plan_state(initialized_repo)
    assert before["status"] == "paused"
    assert (before["items"]["002"]["status"], before["items"]["002"]["stage"]) == (
        "running",
        "apply",
    )
    assert not lock_path(initialized_repo).exists()
    assert (
        b"- [ ] Complete\n- Change ID: sv-demo-002-step"
        in (initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md").read_bytes()
    )

    resumed = agent.start()

    document = resumed.json()
    assert document["resumed"] is True
    assert document["runId"] != first_run
    state = plan_state(initialized_repo)
    assert state["items"]["001"]["status"] == "completed"
    assert state["items"]["002"]["attempts"] == before["items"]["002"]["attempts"]
    assert state["items"]["002"]["stage"] == "apply"
    assert [run["runId"] for run in state["runs"]] == [first_run, document["runId"]]
    assert state["runs"][0]["endReason"] == "paused"
    assert state["approvals"] == before["approvals"]
    assert state["baseline"] == before["baseline"]
    offered = agent.next()
    assert (offered["itemId"], offered["stage"], offered["attemptOpen"]) == ("002", "apply", True)


def test_dirty_worktree_is_blocked_by_default(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    (initialized_repo / "README.md").write_text("changed\n")
    (initialized_repo / "notes.txt").write_text("untracked\n")
    before = runtime_snapshot(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "worktree.dirty"
    assert "notes.txt" in result.stderr
    assert "--approve-baseline" in result.stderr
    assert runtime_snapshot(initialized_repo) == before
    assert not lock_path(initialized_repo).exists()


def test_dirty_worktree_with_explicit_baseline(initialized_repo: Path) -> None:
    (initialized_repo / "README.md").write_text("original\n")
    _ready(initialized_repo)
    (initialized_repo / "README.md").write_text("changed\n")
    (initialized_repo / "notes.txt").write_text("untracked\n")

    result = start(initialized_repo, "demo", "--approve-baseline")

    assert result.returncode == 0, result.stderr
    baseline = state_of(initialized_repo)["baseline"]
    assert (baseline["clean"], baseline["approvedBy"]) == (False, "flag")
    assert baseline["recordedAt"].endswith("Z")
    assert baseline["entries"] == [
        {"status": " M", "path": "README.md"},
        {"status": "??", "path": "notes.txt"},
    ]
    assert result.json()["baseline"] == baseline


def test_dirty_worktree_with_configured_permission(initialized_repo: Path) -> None:
    configure(initialized_repo, execution={"allow_dirty_worktree": True})
    _ready(initialized_repo)
    (initialized_repo / "notes.txt").write_text("untracked\n")

    result = start(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert state_of(initialized_repo)["baseline"]["approvedBy"] == "config"


def test_plan_directory_changes_do_not_make_the_tree_dirty(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    commit_all(initialized_repo)
    (initialized_repo / "sinsekvo" / "plans" / "demo" / "exploration.md").write_text("Notes\n")
    approve(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert state_of(initialized_repo)["baseline"] == {
        "recordedAt": state_of(initialized_repo)["baseline"]["recordedAt"],
        "clean": True,
        "approvedBy": None,
        "entries": [],
    }


def test_continuation_with_owned_changes_skips_the_rule(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "verify")
    assert agent.release().returncode == 0
    assert (initialized_repo / "src" / "item_001.txt").exists()

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert state_of(initialized_repo)["baseline"]["clean"] is True


def test_completed_plan_is_reported_unchanged(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    before = runtime_snapshot(initialized_repo)

    result = start(initialized_repo)

    assert result.returncode == 0
    document = result.json()
    assert document["status"] == "completed"
    assert document["completedAt"] == state_of(initialized_repo)["completedAt"]
    assert document["runId"] is None
    assert runtime_snapshot(initialized_repo) == before


def test_blocked_with_budget_left_resumes(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "block"
    blocked = agent.drive()
    assert blocked.next["disposition"] == "blocked"
    assert plan_state(initialized_repo)["status"] == "blocked"
    assert agent.release().returncode == 0
    assert plan_state(initialized_repo)["status"] == "blocked"

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["resumedTargets"] == ["001"]
    state = plan_state(initialized_repo)
    assert state["status"] == "running"
    item = state["items"]["001"]
    assert (item["status"], item["stage"], item["blocker"]) == ("running", "apply", None)


def test_blocked_with_budget_exhausted_refuses(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "fail"
    agent.script[("001", "apply", 2)] = "fail"
    assert agent.drive().next["code"] == "attempts.exhausted"
    assert agent.release().returncode == 0
    before = runtime_snapshot(initialized_repo)

    result = agent.start()

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "run.blocked"
    assert "001 at apply: [attempts.exhausted]" in result.stderr
    assert not lock_path(initialized_repo).exists()
    assert runtime_snapshot(initialized_repo) == before


def test_lock_removed_by_hand_continues_the_plan(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "propose")
    former = agent.run_id
    lock_path(initialized_repo).unlink()

    result = start(initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["interruptedRun"], document["resumed"]) == (former, True)
    state = state_of(initialized_repo)
    assert [run["runId"] for run in state["runs"]] == [former, document["runId"]]
    assert state["runs"][0]["endReason"] == "interrupted"
    item = state["items"]["001"]
    assert (item["stage"], item["attempts"][-1]["result"]) == ("propose", "open")
    assert [event["type"] for event in events_of(initialized_repo)[-2:]] == [
        "run.interrupted",
        "run.started",
    ]


def test_heartbeat_changes_only_the_lock(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)
    before = runtime_snapshot(initialized_repo)
    lock_before = json.loads(lock_path(initialized_repo).read_text())

    result = run_cli(
        "run",
        "heartbeat",
        "demo",
        "--run-id",
        agent.run_id,
        "--json",
        cwd=initialized_repo,
        env={"SINSEKVO_RUN_TOKEN": agent.token},
    )

    assert result.returncode == 0, result.stderr
    lock_after = json.loads(lock_path(initialized_repo).read_text())
    assert result.json()["heartbeatAt"] == lock_after["heartbeatAt"]
    lock_before.pop("heartbeatAt")
    lock_after.pop("heartbeatAt")
    assert lock_after == lock_before
    after = runtime_snapshot(initialized_repo)
    for key in ("demo/state.json", "demo/events.jsonl"):
        assert after[key] == before[key]


@pytest.mark.parametrize("command", ["heartbeat", "pause", "release"])
def test_wrong_token_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, command: str
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    before = runtime_snapshot(initialized_repo)
    lock_before = lock_path(initialized_repo).read_bytes()

    result = run_cli(
        "run",
        command,
        "demo",
        "--run-id",
        agent.run_id,
        "--run-token",
        agent.token[::-1],
        "--json",
        cwd=initialized_repo,
    )

    assert result.returncode == 5
    assert result.json()["error"]["code"] == "lock.not_owner"
    assert runtime_snapshot(initialized_repo) == before
    assert lock_path(initialized_repo).read_bytes() == lock_before


def test_release_after_a_blocker_keeps_blocked(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "explore", 1)] = "block"
    agent.drive()

    result = agent.cli(
        "run", "release", "demo", "--run-id", agent.run_id, "--run-token", agent.token, "--json"
    )

    assert result.returncode == 0
    assert result.json()["status"] == "blocked"
    assert plan_state(initialized_repo)["status"] == "blocked"
    assert plan_state(initialized_repo)["runs"][-1]["endReason"] == "released"
    assert events_of(initialized_repo)[-1]["type"] == "run.released"
    assert not lock_path(initialized_repo).exists()


def test_continue_after_release(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "propose")
    assert agent.release().returncode == 0

    result = agent.start()

    assert result.returncode == 0
    assert agent.next()["stage"] == "propose"
    assert len(plan_state(initialized_repo)["runs"]) == 2


def test_approval_with_an_interrupted_run_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec)
    lock_path(initialized_repo).unlink()

    result = run_cli(
        "plan",
        "approve",
        "demo",
        "--digest",
        digest_of(initialized_repo),
        "--json",
        cwd=initialized_repo,
    )

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "run.interrupted"


def test_resumption_needs_both_budgets_for_exhausted_repairs(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent: SimulatedAgent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"
    final = agent.drive()
    assert (final.next["stage"], final.next["code"]) == ("verify", "attempts.exhausted")
    assert agent.release().returncode == 0

    assert agent.start().json()["error"]["code"] == "run.blocked"


def test_provenance_mismatch_needs_a_new_approval(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "mismatch"
    agent.drive()
    assert agent.next()["code"] == "provenance.mismatch"
    assert agent.release().returncode == 0
    before = runtime_snapshot(initialized_repo)

    refused = agent.start()

    assert refused.returncode == 3
    assert refused.json()["error"]["code"] == "run.blocked"
    assert "[provenance.mismatch]" in refused.stderr
    assert runtime_snapshot(initialized_repo) == before
    write_demo_plan(initialized_repo, revision=2)
    commit_all(initialized_repo)
    assert agent.approve().returncode == 0
    resumed = agent.start()
    assert resumed.returncode == 0, resumed.stderr
    assert resumed.json()["resumedTargets"] == ["001"]


def _timestamps(value: object) -> list[str]:
    if isinstance(value, dict):
        return [
            stamp
            for key, member in value.items()
            for stamp in (
                [member] if key.endswith("At") and isinstance(member, str) else _timestamps(member)
            )
        ]
    if isinstance(value, list):
        return [stamp for member in value for stamp in _timestamps(member)]
    return []


def test_timestamps_and_completed_at(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.advance_to(None, "verify")

    state = plan_state(initialized_repo)
    stamps = _timestamps(state)
    assert len(stamps) >= 15
    assert all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp) for stamp in stamps)
    assert state["completedAt"] is None


def test_unsupported_state_version_through_commands(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    path = initialized_repo / "sinsekvo" / ".runtime" / "demo" / "state.json"
    document = json.loads(path.read_text())
    document["schemaVersion"] = 4
    path.write_text(json.dumps(document))
    before = path.read_bytes()

    for arguments in (
        ("run", "next", "demo", "--run-id", agent.run_id, "--json"),
        ("plan", "validate", "demo", "--json"),
    ):
        result = run_cli(*arguments, cwd=initialized_repo)
        assert result.returncode == 2
        assert result.json()["error"]["code"] == "state.unsupported_schema_version"
    assert path.read_bytes() == before


def test_status_tells_a_withdrawn_approval_from_a_plan_never_approved(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """The approval rule of the apply skill rests on this: `persisted` is null only before."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    approved = run_cli("status", "demo", "--json", cwd=initialized_repo).json()
    agent.advance_to("001", "apply")
    assert agent.pause().returncode == 0
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"Implement step 2.", b"Implement step two."))
    assert agent.start().returncode == 6

    withdrawn = run_cli("status", "demo", "--json", cwd=initialized_repo).json()

    assert approved["approvedDigest"] == approved["currentDigest"]
    assert approved["persisted"] is not None
    assert (withdrawn["status"], withdrawn["approvedDigest"]) == ("proposed", None)
    assert withdrawn["persisted"] is not None
    assert withdrawn["persisted"]["items"][0]["attempts"]
    assert withdrawn["currentDigest"] != approved["currentDigest"]


def test_status_of_a_plan_never_approved_has_no_persisted_state(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo, chained_items(2))

    status = run_cli("status", "demo", "--json", cwd=initialized_repo).json()

    assert (status["status"], status["approvedDigest"], status["persisted"]) == (
        "proposed",
        None,
        None,
    )
    assert status["currentDigest"].startswith("sha256:")


# Resuming blocked items


def _exhaust_verify(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"
    final = agent.drive()
    assert (final.next["stage"], final.next["code"]) == ("verify", "attempts.exhausted")
    assert agent.release().returncode == 0


def test_reapproved_plan_resumes_a_failed_verification_at_apply(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """Issue 3: a re-approved plan must not verify unrepaired work."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    _exhaust_verify(agent)
    write_demo_plan(initialized_repo, chained_items(2), revision=2)
    commit_all(initialized_repo)
    approved = agent.approve()
    assert approved.json()["approval"]["amendedItems"] == []
    revision = state_of(initialized_repo)["stateRevision"]
    events = len(events_of(initialized_repo))

    result = agent.start()

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["resumedTargets"], document["returnedToApply"]) == (["001"], ["001"])
    assert state_of(initialized_repo)["stateRevision"] == revision + 1
    assert len(events_of(initialized_repo)) == events + 1
    started = events_of(initialized_repo)[-1]
    assert (started["type"], started["data"]["returnedToApply"]) == ("run.started", ["001"])
    offered = agent.next()
    assert (offered["stage"], offered["attempt"]) == ("apply", 3)
    assert agent.context("001")["failedVerification"].endswith("item-001-verify-2.json")
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["applyRoundStart"], item["verification"]) == (3, None)


def test_blocked_verdict_resumes_at_verify(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "verify", 1)] = "block"
    assert agent.drive().next["code"] == "stage.blocked"
    assert agent.release().returncode == 0

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["returnedToApply"] == []
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "verify")


def test_failed_verify_gate_resumes_at_verify(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "verify", 1)] = "omit-criterion"
    agent.script[("001", "verify", 2)] = "omit-criterion"
    agent.drive()
    agent.drive()
    assert agent.next()["code"] == "attempts.exhausted"
    assert agent.release().returncode == 0
    write_demo_plan(initialized_repo, revision=2)
    commit_all(initialized_repo)
    assert agent.approve().returncode == 0

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["returnedToApply"] == []
    assert agent.next()["stage"] == "verify"


def test_raised_attempt_limit_resumes_an_exhausted_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    _exhaust_verify(agent)
    assert agent.start().json()["error"]["code"] == "run.blocked"
    configure(initialized_repo, execution={"max_attempts_per_stage": 4})
    refused = agent.start()
    assert refused.json()["error"]["code"] == "provenance.changed"
    digest = refused.json()["error"]["remediation"].split("--acknowledge-provenance ")[1]
    digest = digest.split("`")[0]

    result = agent.start("--acknowledge-provenance", digest)

    assert result.returncode == 0, result.stderr
    assert result.json()["returnedToApply"] == ["001"]
    # The item's unfinished work is uncommitted too; it is committed with the item.
    assert result.json()["commit"] is None
    assert agent.next()["stage"] == "apply"


def test_refusal_names_both_remedies_of_an_exhausted_budget(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    _exhaust_verify(agent)

    refused = agent.start()

    assert refused.returncode == 3
    error = refused.json()["error"]
    assert error["code"] == "run.blocked"
    assert "001 at verify: [attempts.exhausted] `verify` used 2 of 2 attempts" in error["message"]
    assert "revise the plan and approve it again" in error["remediation"]
    assert "execution.max_attempts_per_stage" in error["remediation"]
    assert not lock_path(initialized_repo).exists()


def test_refusal_of_a_provenance_mismatch_names_no_attempt_limit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "mismatch"
    agent.drive()
    assert agent.release().returncode == 0

    error = agent.start().json()["error"]

    assert error["code"] == "run.blocked"
    assert "revise the plan" in error["remediation"]
    assert "max_attempts_per_stage" not in error["remediation"]


# Repair blockers


def _blocked_outside_policy(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake, start=False)
    configure(repo, execution={"adaptive_repair": {"paths": ["tests/**"]}})
    commit_all(repo)
    assert agent.start().returncode == 0
    agent.outside_file = "src/app/signals.py"
    agent.script[("001", "verify", 1)] = "fail-outside"
    assert agent.drive().next["code"] == "repair.outside_policy"
    assert agent.release().returncode == 0
    return agent


def test_repair_blocker_without_a_change_refuses(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_outside_policy(initialized_repo, fake_openspec)
    before = runtime_snapshot(initialized_repo)

    refused = agent.start()

    assert refused.returncode == 3
    error = refused.json()["error"]
    assert error["code"] == "run.blocked"
    assert "[repair.outside_policy]" in error["message"]
    assert "src/app/signals.py" in error["message"]
    assert "execution.adaptive_repair.paths" in error["remediation"]
    assert not lock_path(initialized_repo).exists()
    assert runtime_snapshot(initialized_repo) == before


def test_widened_patterns_resume_a_repair_blocker(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_outside_policy(initialized_repo, fake_openspec)
    configure(
        initialized_repo, execution={"adaptive_repair": {"paths": ["tests/**", "src/app/**"]}}
    )
    refused = agent.start()
    digest = refused.json()["error"]["remediation"].split("--acknowledge-provenance ")[1]

    result = agent.start("--acknowledge-provenance", digest.split("`")[0])

    assert result.returncode == 0, result.stderr
    assert (result.json()["resumedTargets"], result.json()["returnedToApply"]) == (
        ["001"],
        ["001"],
    )
    assert agent.next()["stage"] == "apply"


def test_approved_amendment_resumes_a_repair_blocker(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_outside_policy(initialized_repo, fake_openspec)
    assert agent.amend("001", "Also repair src/app/signals.py.", "Widen item 001").returncode == 0

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert agent.next()["stage"] == "propose"

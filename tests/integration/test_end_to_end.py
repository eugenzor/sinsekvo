"""Whole runs driven by the simulated Apply skill through the real command line.

Every Sinsekvo command here runs in its own process, Git goes through a
logging wrapper, and the fake OpenSpec logs who called it, so the tests also
prove that Sinsekvo itself only reads Git and OpenSpec.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.agent import GitLog, SimulatedAgent, plan_state, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import commit_all, events_of, lock_path, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import ItemSpec, chained_items
from tests.fixtures.repos import add_change, snapshot_tree

READ_ONLY_GIT = {"rev-parse", "status", "ls-files"}
EXPECTED_ROUTES = {
    "explore": ("sinsekvo-openspec-explore", "fable", "high"),
    "propose": ("sinsekvo-openspec-propose", "fable", "high"),
    "apply": ("sinsekvo-openspec-apply", "opus", "medium"),
    "verify": ("sinsekvo-verify", "fable", "high"),
    "archive": ("sinsekvo-openspec-archive", "opus", "medium"),
}
PLAN = "sinsekvo/plans/demo/plan.md"


def _agent(repo: Path, fake: FakeOpenSpec, tmp_path: Path, items: list[ItemSpec]) -> SimulatedAgent:
    agent = prepare(repo, fake, items, in_process=False, start=False)
    agent.git_log = GitLog(tmp_path)
    return agent


def _owned_active(repo: Path) -> list[str]:
    changes = repo / "openspec" / "changes"
    return sorted(entry.name for entry in changes.iterdir() if entry.name.startswith("sv-demo-"))


def _checked(repo: Path) -> int:
    return (repo / PLAN).read_bytes().count(b"- [x] Complete")


def _only_reads(agent: SimulatedAgent, fake: FakeOpenSpec) -> None:
    assert fake.only_read_commands_were_used()
    assert agent.git_log is not None
    assert agent.git_log.subcommands()
    assert set(agent.git_log.subcommands()) <= READ_ONLY_GIT


def test_three_item_plan_to_completion(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(3))
    assert agent.start().returncode == 0
    completed: list[str] = []

    while True:
        step = agent.step()
        assert step.failed is None, step.failed
        assert len(_owned_active(initialized_repo)) <= 1
        state = plan_state(initialized_repo)
        now_completed = [i for i, item in state["items"].items() if item["status"] == "completed"]
        if now_completed != completed:
            assert now_completed == [*completed, now_completed[-1]]
            completed = now_completed
        assert _checked(initialized_repo) == len(completed)
        if step.next["disposition"] != "stage":
            break

    assert step.next["disposition"] == "completed"
    assert completed == ["001", "002", "003"]
    item_events = [
        event["itemId"]
        for event in events_of(initialized_repo)
        if event["type"] == "item.completed"
    ]
    assert item_events == ["001", "002", "003"]
    state = plan_state(initialized_repo)
    assert state["status"] == "completed"
    assert state["completedAt"] is not None
    metadata = json.loads((initialized_repo / "sinsekvo/plans/demo/metadata.json").read_text())
    assert metadata["completion"]["completedAt"] == state["completedAt"]
    assert metadata["completion"]["report"] == "report.md"
    for item_id in ("001", "002", "003"):
        for attempt in state["items"][item_id]["attempts"]:
            provenance = attempt["provenance"]
            assert (
                provenance["worker"],
                provenance["requestedModel"],
                provenance["requestedEffort"],
            ) == EXPECTED_ROUTES[attempt["stage"]]
            assert (provenance["observedModel"], provenance["observedEffort"]) == EXPECTED_ROUTES[
                attempt["stage"]
            ][1:]
            assert provenance["configDigest"] == state["run"]["configDigest"]
    final = state["final"]["attempts"][0]["provenance"]
    assert (final["worker"], final["requestedModel"]) == ("sinsekvo-verify", "fable")
    assert _owned_active(initialized_repo) == []
    _only_reads(agent, fake_openspec)


def test_verify_repair_and_exhaustion(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("002", "verify", 1)] = "failing-check"
    agent.script[("002", "verify", 2)] = "fail"
    assert agent.start().returncode == 0

    stop = agent.drive()

    while stop.failed is not None and stop.failed.json()["error"]["code"] == "gate.checks_failed":
        stop = agent.drive()
    assert stop.next["disposition"] == "blocked"
    state = plan_state(initialized_repo)
    first = state["items"]["001"]
    assert first["status"] == "completed"
    assert first["verification"]["attempt"] == 2
    assert [a["stage"] for a in first["attempts"]].count("apply") == 2
    second = state["items"]["002"]
    assert (second["status"], second["stage"]) == ("blocked", "verify")
    assert second["blocker"]["code"] == "attempts.exhausted"
    assert [a["result"] for a in second["attempts"] if a["stage"] == "verify"] == [
        "failed",
        "failed",
    ]
    assert _checked(initialized_repo) == 1
    assert not any(a["stage"] == "archive" for a in second["attempts"])
    assert _owned_active(initialized_repo) == ["sv-demo-002-step"]
    _only_reads(agent, fake_openspec)


def test_prompt_edit_requires_reapproval_but_a_checkbox_does_not(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    items = chained_items(2)
    items[1] = ItemSpec("002", "sv-demo-002-step", ("001",), prompt="Do it.\n- [ ] Complete\n")
    agent = _agent(initialized_repo, fake_openspec, tmp_path, items)
    assert agent.start().returncode == 0
    agent.advance_to("002", "explore")
    plan = initialized_repo / PLAN
    data = plan.read_bytes()
    marker = b"- [ ] Complete\n- Change ID: sv-demo-002-step"

    plan.write_bytes(data.replace(marker, marker.replace(b"[ ]", b"[x]")))
    offered = agent.next()
    assert offered["drift"] == [{"itemId": "002", "code": "plan.checkbox_without_completion"}]
    checkbox = agent.transition("002", "explore", "started", revision=offered["stateRevision"])
    assert checkbox.returncode == 0, checkbox.stderr
    plan.write_bytes(data)

    plan.write_bytes(data.replace(b"Do it.\n- [ ] Complete", b"Do it.\n- [x] Complete"))
    refused_next = agent.cli("run", "next", "demo", "--run-id", agent.run_id, "--json")
    assert refused_next.returncode == 6
    refused = agent.transition("002", "explore", "failed", revision=agent_revision(agent))
    assert (refused.returncode, refused.json()["error"]["code"]) == (6, "approval.digest_mismatch")
    assert plan_state(initialized_repo)["status"] == "proposed"
    assert not lock_path(initialized_repo).exists()
    assert agent.start().returncode == 6

    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0
    resumed = agent.next()
    assert (resumed["itemId"], resumed["stage"], resumed["attemptOpen"]) == ("002", "explore", True)
    assert agent.drive().next["disposition"] == "completed"
    assert len(plan_state(initialized_repo)["approvals"]) == 2


def agent_revision(agent: SimulatedAgent) -> int:
    state = plan_state(agent.repo)
    revision = state["stateRevision"]
    assert isinstance(revision, int)
    return revision


def test_competing_runner_stale_revision_and_wrong_token(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(1))
    assert agent.start().returncode == 0
    revision = agent.next()["stateRevision"]

    second = run_cli("run", "start", "demo", "--json", cwd=initialized_repo)
    stale = agent.transition("001", "explore", "started", revision=revision - 1)
    token = agent.token
    agent.token = token[::-1]
    wrong = agent.transition("001", "explore", "started", revision=revision)
    agent.token = token

    assert (second.returncode, second.json()["error"]["code"]) == (5, "lock.held")
    assert (stale.returncode, stale.json()["error"]["code"]) == (5, "state.stale_revision")
    assert (wrong.returncode, wrong.json()["error"]["code"]) == (5, "lock.not_owner")
    assert agent_revision(agent) == revision
    assert agent.drive().next["disposition"] == "completed"


def test_unrelated_active_change_is_left_untouched(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    unrelated = add_change(initialized_repo, "sv-unrelated-change")
    content = snapshot_tree(unrelated)
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    assert agent.start().returncode == 0

    assert agent.drive().next["disposition"] == "completed"

    assert snapshot_tree(unrelated) == content
    archive = initialized_repo / "openspec" / "changes" / "archive"
    assert not any("unrelated" in entry.name for entry in archive.iterdir())
    state = plan_state(initialized_repo)
    assert all(item["changeId"] != "sv-unrelated-change" for item in state["items"].values())
    _only_reads(agent, fake_openspec)


def test_dirty_worktree_with_baseline_approval(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(1))
    (initialized_repo / "work-in-progress.txt").write_text("unfinished\n")

    refused = agent.start()
    assert (refused.returncode, refused.json()["error"]["code"]) == (3, "worktree.dirty")
    assert not lock_path(initialized_repo).exists()
    accepted = agent.start("--approve-baseline")

    assert accepted.returncode == 0
    baseline = plan_state(initialized_repo)["baseline"]
    assert baseline["approvedBy"] == "flag"
    assert {"status": "??", "path": "work-in-progress.txt"} in baseline["entries"]
    assert agent.drive().next["disposition"] == "completed"
    assert (initialized_repo / "work-in-progress.txt").read_text() == "unfinished\n"


def test_reported_model_mismatch_blocks(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.script[("001", "archive", 1)] = "mismatch"
    assert agent.start().returncode == 0

    stop = agent.drive()

    assert stop.failed is not None
    assert stop.failed.json()["error"]["code"] == "provenance.mismatch"
    blocked = agent.next()
    assert (blocked["disposition"], blocked["code"], blocked["stage"]) == (
        "blocked",
        "provenance.mismatch",
        "archive",
    )
    assert _checked(initialized_repo) == 0
    assert plan_state(initialized_repo)["items"]["002"]["attempts"] == []


def test_failed_final_verification_then_corrective_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure_verification = {"model": "sonnet", "effort": "low"}
    from tests.fixtures.agent import configure

    configure(initialized_repo, verification=configure_verification)
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.script[("final", "verify", 1)] = "fail"
    assert agent.start().returncode == 0

    blocked = agent.drive()

    assert (blocked.next["disposition"], blocked.next["target"]) == ("blocked", "final")
    state = plan_state(initialized_repo)
    assert (state["status"], state["completedAt"]) == ("blocked", None)
    assert _checked(initialized_repo) == 2
    final_attempt = state["final"]["attempts"][0]["provenance"]
    assert (final_attempt["requestedModel"], final_attempt["requestedEffort"]) == ("sonnet", "low")
    assert not (initialized_repo / "sinsekvo/plans/demo/metadata.json").exists()

    assert agent.release().returncode == 0
    items = [*chained_items(2), ItemSpec("003", "sv-demo-003-fix", ("002",), title="Fix")]
    write_demo_plan(initialized_repo, [*items[:2], items[2]], revision=2)
    plan = initialized_repo / PLAN
    plan.write_bytes(plan.read_bytes().replace(b"- [ ] Complete", b"- [x] Complete", 2))
    commit_all(initialized_repo)
    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0

    offered = agent.next()
    assert (offered["itemId"], offered["stage"]) == ("003", "explore")
    assert plan.read_bytes().count(b"- [ ] Complete") == 1
    assert agent.drive().next["disposition"] == "completed"
    assert _checked(initialized_repo) == 3
    _only_reads(agent, fake_openspec)


@pytest.mark.parametrize("stage", ["apply", "archive"])
def test_failed_stage_starts_nothing_later(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path, stage: str
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.script[("001", stage, 1)] = "fail"
    agent.script[("001", stage, 2)] = "fail"
    assert agent.start().returncode == 0

    stop = agent.drive()

    assert (stop.next["disposition"], stop.next["stage"]) == ("blocked", stage)
    state = plan_state(initialized_repo)
    assert [a["result"] for a in state["items"]["001"]["attempts"] if a["stage"] == stage] == [
        "failed",
        "failed",
    ]
    assert state["items"]["002"]["attempts"] == []
    assert _checked(initialized_repo) == 0
    archive = initialized_repo / "openspec" / "changes" / "archive"
    assert list(archive.iterdir()) == []


# Recovery and reporting (item 004)


def _start_json(agent: SimulatedAgent, *flags: str) -> dict[str, Any]:
    result = agent.start(*flags)
    assert result.returncode == 0, result.stderr
    return result.json()


def test_concurrent_runs_by_owner_liveness(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    first = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(1))
    _start_json(first)
    second = first.new_session()
    lock_before = lock_path(initialized_repo).read_bytes()

    live = second.start()
    assert (live.returncode, live.json()["error"]["code"]) == (5, "lock.held")
    assert lock_path(initialized_repo).read_bytes() == lock_before

    first.end_session()
    taken = _start_json(second)
    assert taken["interruptedRun"] == first.run_id
    lock = json.loads(lock_path(initialized_repo).read_text())
    lock["owner"]["pid"] = None
    lock_path(initialized_repo).write_text(json.dumps(lock))
    third = second.new_session()
    ambiguous = third.start()
    assert (ambiguous.returncode, ambiguous.json()["error"]["code"]) == (
        5,
        "lock.ownership_ambiguous",
    )
    confirmed = _start_json(third, "--take-over-lock", lock["lockId"])
    assert confirmed["interruptedRun"] == second.run_id
    assert third.drive().next["disposition"] == "completed"
    _only_reads(third, fake_openspec)


def test_interrupted_continued_completed_listed_archived(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    _start_json(agent)
    agent.script[("001", "archive", 1)] = "interrupt-after"
    assert agent.drive().interrupted
    status = agent.cli("status", "demo", "--json")
    assert status.json()["status"] == "interrupted"

    successor = agent.new_session()
    continued = _start_json(successor)
    assert "item.archived_unrecorded" in [r["code"] for r in continued["repairs"]]
    assert successor.drive().next["disposition"] == "completed"
    assert successor.release().returncode == 0
    listed = successor.cli("list")
    assert listed.stdout.splitlines()[1].split()[1:3] == ["\N{CHECK MARK}", "Complete"]
    openspec_before = snapshot_tree(initialized_repo / "openspec")

    archived = successor.cli("archive", "demo", "--json")

    assert archived.returncode == 0, archived.stderr
    assert snapshot_tree(initialized_repo / "openspec") == openspec_before
    assert successor.cli("list").stdout == "No plans found.\n"
    assert [argv[0] for argv in fake_openspec.invocations_by("agent")].count("archive") == 2
    _only_reads(successor, fake_openspec)


def test_final_stage_pending_after_the_last_archive(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(1))
    _start_json(agent)
    agent.advance_to(None, "verify")
    assert agent.pause().returncode == 0
    attempts = len(plan_state(initialized_repo)["items"]["001"]["attempts"])

    _start_json(agent)
    last = agent.drive()

    assert last.next["disposition"] == "completed"
    stages = [
        step.next.get("target") for step in agent.history if step.next["disposition"] == "stage"
    ]
    assert set(stages[-1:]) == {"final"}
    assert len(plan_state(initialized_repo)["items"]["001"]["attempts"]) == attempts


def test_repeated_start_of_completed_and_archived_plans(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(1))
    _start_json(agent)
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    before = snapshot_tree(initialized_repo / "sinsekvo")

    completed = [_start_json(agent) for _ in range(2)]

    assert completed[0] == completed[1]
    assert completed[0]["status"] == "completed"
    assert snapshot_tree(initialized_repo / "sinsekvo") == before
    assert agent.cli("archive", "demo").returncode == 0
    archived_before = snapshot_tree(initialized_repo / "sinsekvo")
    archived = [_start_json(agent) for _ in range(2)]
    assert archived[0] == archived[1]
    assert (archived[0]["status"], archived[0]["runId"]) == ("archived", None)
    assert snapshot_tree(initialized_repo / "sinsekvo") == archived_before
    _only_reads(agent, fake_openspec)


def test_manual_checkmarks_are_reported_then_resolved(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(3))
    _start_json(agent)
    agent.advance_to("002", "explore")
    assert agent.pause().returncode == 0
    plan = initialized_repo / PLAN
    original = plan.read_bytes()
    edited = original.replace(b"- [x] Complete", b"- [ ] Complete", 1)
    third = edited.index(b"### 003")
    edited = edited[:third] + edited[third:].replace(b"- [ ] Complete", b"- [x] Complete", 1)
    plan.write_bytes(edited)
    before = snapshot_tree(initialized_repo / "sinsekvo")

    status = agent.cli("status", "demo", "--json").json()
    listed = agent.cli("list", "--json").json()["plans"][0]

    assert [(f["code"], f["itemId"]) for f in status["drift"]] == [
        ("plan.checkbox_missing", "001"),
        ("plan.checkbox_without_completion", "003"),
    ]
    assert (listed["completedItems"], listed["diagnostic"]["code"]) == (
        0,
        "plan.checkbox_missing",
    )
    assert snapshot_tree(initialized_repo / "sinsekvo") == before

    refused = agent.start()
    assert (refused.returncode, refused.json()["error"]["code"]) == (
        3,
        "plan.checkbox_without_completion",
    )
    assert plan.read_bytes().count(b"- [x] Complete") == 2
    plan.write_bytes(
        plan.read_bytes()[:third] + plan.read_bytes()[third:].replace(b"- [x]", b"- [ ]", 1)
    )
    resumed = _start_json(agent)
    assert resumed["repairs"] == []
    assert agent.drive().next["disposition"] == "completed"
    assert _checked(initialized_repo) == 3
    _only_reads(agent, fake_openspec)


# A later item builds on the results of earlier items (AC-04)


def test_second_item_modifies_the_capability_of_the_first(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.capabilities = {"001": "greeting", "002": "greeting"}
    base = initialized_repo / "openspec" / "specs" / "greeting" / "spec.md"
    assert not base.exists()
    _start_json(agent)

    agent.advance_to("002", "explore")

    assert "The system SHALL provide the behavior of item 001." in base.read_text()
    (first_archive,) = (initialized_repo / "openspec/changes/archive").glob("*-sv-demo-001-step")
    context = agent.context("002")
    assert [(prior["itemId"], prior["archivePath"]) for prior in context["priorOutcomes"]] == [
        ("001", first_archive.relative_to(initialized_repo).as_posix())
    ]
    assert not (initialized_repo / "openspec/changes/sv-demo-002-step").exists()

    assert agent.drive().next["disposition"] == "completed"

    (second_archive,) = (initialized_repo / "openspec/changes/archive").glob("*-sv-demo-002-step")
    delta = (second_archive / "specs" / "greeting" / "spec.md").read_text()
    assert delta.startswith("## MODIFIED Requirements\n")
    merged = base.read_text()
    assert merged.count("### Requirement: greeting behavior\n") == 1
    assert "The system SHALL provide the behavior of item 002." in merged
    assert "item 001." not in merged
    assert plan_state(initialized_repo)["status"] == "completed"
    _only_reads(agent, fake_openspec)


# Failed work is never shown as complete (AC-44)


def test_item_blocked_by_exhausted_verification_is_not_counted(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"
    _start_json(agent)

    stop = agent.drive()

    assert (stop.next["disposition"], stop.next["itemId"], stop.next["stage"]) == (
        "blocked",
        "001",
        "verify",
    )
    first = plan_state(initialized_repo)["items"]["001"]
    assert (first["status"], first["blocker"]["code"]) == ("blocked", "attempts.exhausted")
    assert _checked(initialized_repo) == 0
    assert (initialized_repo / "openspec/changes/sv-demo-001-step").is_dir()
    (entry,) = run_cli("list", "--json", cwd=initialized_repo).json()["plans"]
    assert (entry["completedItems"], entry["totalItems"], entry["completedAt"]) == (0, 2, None)
    assert "0/2 items" in run_cli("list", cwd=initialized_repo).stdout
    status = run_cli("status", "demo", "--json", cwd=initialized_repo).json()
    assert status["progress"] == {"completedItems": 0, "totalItems": 2}
    assert [(item["itemId"], item["checked"]) for item in status["items"]] == [
        ("001", False),
        ("002", False),
    ]
    _only_reads(agent, fake_openspec)

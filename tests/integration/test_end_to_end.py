"""Whole runs driven by the simulated Apply skill through the real command line.

Every Sinsekvo command here runs in its own process, Git goes through a
logging wrapper, and the fake OpenSpec logs who called it, so the tests also
prove that Sinsekvo itself only reads Git and OpenSpec.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.persistence.state import PlanState
from tests.fixtures.agent import (
    FLAKY_TEST,
    TRANSCRIPT_MODEL,
    GitLog,
    SimulatedAgent,
    configure,
    configure_checks,
    plan_state,
    prepare,
)
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import commit_all, events_of, git, lock_path, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import ItemSpec, chained_items, stages_of
from tests.fixtures.reconciling import complete_through, set_checkbox
from tests.fixtures.repos import add_change, snapshot_tree
from tests.fixtures.runtime import edit_state

# USD per million tokens; one delegation of the simulated agent costs $0.1925 at these rates.
TRANSCRIPT_RATES = {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1}
TRANSCRIPT_COST = 192_500
READ_ONLY_GIT = {"rev-parse", "status", "ls-files"}
EXPECTED_ROUTES = {
    "explore": ("sinsekvo-openspec-explore", "fable", "high"),
    "propose": ("sinsekvo-openspec-propose", "fable", "high"),
    "apply": ("sinsekvo-openspec-apply", "opus", "medium"),
    "verify": ("sinsekvo-verify", "fable", "high"),
    "archive": ("sinsekvo-openspec-archive", "sonnet", "medium"),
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
    set_checkbox(initialized_repo, "001", checked=False)
    set_checkbox(initialized_repo, "003", checked=True)
    third = plan.read_bytes().index(b"### 003")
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


# Progress commits: the agent commits what the command line announces


ITEM_MESSAGES = [f"Step {number} (sv-demo-{number:03d}-step)" for number in (1, 2, 3)]
FINAL_MESSAGE = "Final report (demo)"
ARCHIVE_MESSAGE = "Archive plan demo"


def _head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def _commits_since(repo: Path, base: str) -> list[str]:
    """The hashes of the commits after ``base``, oldest first."""
    return git(repo, "log", "--reverse", "--format=%H", f"{base}..HEAD").split()


def _messages_since(repo: Path, base: str) -> list[str]:
    """The complete recorded message of every commit after ``base``, oldest first."""
    return [
        git(repo, "show", "--no-patch", "--format=%B", commit).removesuffix("\n\n")
        for commit in _commits_since(repo, base)
    ]


def _files_of(repo: Path, commit: str) -> list[str]:
    return git(repo, "show", "--name-only", "--format=", commit).split()


def _uncommitted(repo: Path) -> list[str]:
    return git(repo, "status", "--porcelain", "--untracked-files=all").splitlines()


def _committing_agent(
    repo: Path, fake: FakeOpenSpec, tmp_path: Path, items: int = 3
) -> tuple[SimulatedAgent, str]:
    """An approved plan in a clean worktree, and the commit it starts from."""
    agent = _agent(repo, fake, tmp_path, chained_items(items))
    return agent, _head(repo)


def test_plan_applied_from_an_untracked_plan_directory(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure_checks(initialized_repo)
    commit_all(initialized_repo)
    base = _head(initialized_repo)
    directory = write_demo_plan(initialized_repo, chained_items(2)).parent
    (directory / "proposal.md").write_text("# Proposal\n\nThe demo initiative.\n")
    agent = SimulatedAgent(initialized_repo, fake_openspec, in_process=False)
    agent.git_log = GitLog(tmp_path)
    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    announced = ["Plan demo revision 1", *ITEM_MESSAGES[:2], FINAL_MESSAGE]
    assert agent.commits == announced
    # Every recorded message is exactly the announced line.
    assert _messages_since(initialized_repo, base) == announced
    assert _uncommitted(initialized_repo) == []
    first = _commits_since(initialized_repo, base)[0]
    assert {PLAN, "sinsekvo/plans/demo/proposal.md"} <= set(_files_of(initialized_repo, first))
    _only_reads(agent, fake_openspec)


def test_three_item_plan_leaves_one_commit_per_item_and_one_for_the_final_result(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path)
    assert _start_json(agent)["autoCommit"] is True

    after_each: list[list[str]] = []
    while True:
        before = len(agent.commits)
        step = agent.step()
        assert step.failed is None, step.failed
        if len(agent.commits) > before:
            after_each.append(_uncommitted(initialized_repo))
        if step.next["disposition"] != "stage":
            break

    assert step.next["disposition"] == "completed"
    announced = [*ITEM_MESSAGES, FINAL_MESSAGE]
    assert agent.commits == announced
    # Every message is exactly the announced line: no second line, no trailer.
    assert _messages_since(initialized_repo, base) == announced
    assert after_each == [[], [], [], []]
    assert _uncommitted(initialized_repo) == []
    first, second, _, final = _commits_since(initialized_repo, base)
    first_files = _files_of(initialized_repo, first)
    # The first item's commit: its source, its archived change, the merged specification, the
    # plan directory with the checked box. The active change directory is gone.
    assert "src/item_001.txt" in first_files
    assert "openspec/specs/cap-001/spec.md" in first_files
    assert any(
        path.startswith("openspec/changes/archive/") and path.endswith("-sv-demo-001-step/tasks.md")
        for path in first_files
    )
    assert PLAN in first_files
    plan_at_first = git(initialized_repo, "show", f"{first}:{PLAN}")
    assert plan_at_first.count("- [x] Complete") == 1
    assert not any("item_002" in path or "sv-demo-002-step" in path for path in first_files)
    assert "src/item_002.txt" in _files_of(initialized_repo, second)
    assert sorted(_files_of(initialized_repo, final)) == [
        "sinsekvo/plans/demo/metadata.json",
        "sinsekvo/plans/demo/report.md",
    ]
    # Sinsekvo itself still only read Git; the commits were the agent's own calls.
    _only_reads(agent, fake_openspec)
    assert not {"add", "commit", "log"} & set(agent.git_log.subcommands())  # type: ignore[union-attr]


def test_each_completed_item_gains_its_stages_section(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure(initialized_repo, sync=False, pricing={TRANSCRIPT_MODEL: TRANSCRIPT_RATES})
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path)
    agent.transcripts = True
    assert agent.start().returncode == 0

    while True:
        step = agent.step()
        assert step.failed is None, step.failed
        state = plan_state(initialized_repo)
        data = (initialized_repo / PLAN).read_bytes()
        completed = [i for i, item in state["items"].items() if item["status"] == "completed"]
        assert [i for i in ("001", "002", "003") if stages_of(data, i) is not None] == completed
        assert data.count(b"#### Stages") == len(completed)
        validation = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo).json()
        assert validation["valid"] is True
        assert validation["digest"]["value"] == state["approval"]["digest"]
        if step.next["disposition"] != "stage":
            break

    assert step.next["disposition"] == "completed"
    state = plan_state(initialized_repo)
    data = (initialized_repo / PLAN).read_bytes()
    for item_id in ("001", "002", "003"):
        section = stages_of(data, item_id)
        assert section is not None
        for attempt in state["items"][item_id]["attempts"]:
            assert attempt["usage"]["costMicroUsd"] == TRANSCRIPT_COST
        # Every stage of the item ran one delegation of 50,000 tokens at the configured rates.
        assert section.count(b"| 50k ") == 5
        assert section.count(b"| ~$0.19 ") == 5
    first = _commits_since(initialized_repo, base)[0]
    plan_at_first = git(initialized_repo, "show", f"{first}:{PLAN}")
    assert plan_at_first.count("#### Stages") == 1
    assert stages_of(plan_at_first.encode(), "001") == stages_of(data, "001")
    assert _uncommitted(initialized_repo) == []
    _only_reads(agent, fake_openspec)


def test_interrupted_and_continued_plan_has_one_commit_per_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=2)
    _start_json(agent)
    agent.script[("002", "apply", 1)] = "interrupt-after"

    assert agent.drive().interrupted

    # The first item is committed; the second item's partial work is in the worktree.
    assert _messages_since(initialized_repo, base) == ITEM_MESSAGES[:1]
    partial = _uncommitted(initialized_repo)
    assert "?? src/item_002.txt" in partial
    assert any("openspec/changes/sv-demo-002-step/" in line for line in partial)

    successor = agent.new_session()
    continued = _start_json(successor)
    assert (continued["resumed"], continued["autoCommit"]) == (True, True)
    assert successor.drive().next["disposition"] == "completed"

    assert _messages_since(initialized_repo, base) == [*ITEM_MESSAGES[:2], FINAL_MESSAGE]
    assert _uncommitted(initialized_repo) == []
    assert plan_state(initialized_repo)["items"]["001"]["attempts"][-1]["runId"] == agent.run_id
    _only_reads(successor, fake_openspec)


@pytest.mark.parametrize(
    ("stage", "behavior", "disposition"),
    [("apply", "fail", "blocked"), ("verify", "block", "blocked"), ("archive", "block", "blocked")],
)
def test_failed_or_blocked_stage_commits_nothing(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    tmp_path: Path,
    stage: str,
    behavior: str,
    disposition: str,
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=2)
    agent.script[("001", stage, 1)] = behavior  # type: ignore[assignment]
    agent.script[("001", stage, 2)] = behavior  # type: ignore[assignment]
    _start_json(agent)

    stop = agent.drive()

    assert (stop.next["disposition"], stop.next["stage"]) == (disposition, stage)
    assert agent.commits == []
    assert _head(initialized_repo) == base
    if stage != "apply" or behavior != "fail":
        assert "?? src/item_001.txt" in _uncommitted(initialized_repo)
    assert any("sv-demo-001-step" in line for line in _uncommitted(initialized_repo))


def test_run_without_commits_when_the_setting_is_off(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure(initialized_repo, execution={"auto_commit": False})
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=2)
    assert _start_json(agent)["autoCommit"] is False

    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    archived = agent.archive()

    assert archived.json()["commit"] is None
    assert agent.commits == []
    assert _head(initialized_repo) == base
    uncommitted = _uncommitted(initialized_repo)
    assert "?? src/item_001.txt" in uncommitted and "?? src/item_002.txt" in uncommitted
    assert plan_state(initialized_repo)["status"] == "archived"
    _only_reads(agent, fake_openspec)


def test_approved_dirty_baseline_is_never_committed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=2)
    (initialized_repo / "work-in-progress.txt").write_text("the developer's own work\n")
    assert _start_json(agent, "--approve-baseline")["autoCommit"] is False

    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    assert agent.archive().json()["commit"] is None

    assert agent.commits == []
    assert _head(initialized_repo) == base
    # The developer's file was never staged or committed, and neither was the plan's work.
    uncommitted = _uncommitted(initialized_repo)
    assert "?? work-in-progress.txt" in uncommitted
    assert "?? src/item_001.txt" in uncommitted
    assert (initialized_repo / "work-in-progress.txt").read_text() == "the developer's own work\n"
    assert git(initialized_repo, "ls-files", "work-in-progress.txt") == ""


def test_commit_that_is_left_out_is_carried_by_the_next_one(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path)
    agent.omit_commits.add("001")
    _start_json(agent)

    last = agent.drive()

    # The command line knows nothing of the missing commit: every later stage, the items'
    # completion and the final acceptance went on as they do otherwise.
    assert last.next["disposition"] == "completed"
    state = plan_state(initialized_repo)
    assert state["status"] == "completed"
    assert [item["status"] for item in state["items"].values()] == ["completed"] * 3
    assert all(
        attempt["result"] == "passed"
        for item in state["items"].values()
        for attempt in item["attempts"]
    )
    assert len([e for e in events_of(initialized_repo) if e["type"] == "item.completed"]) == 3
    assert _checked(initialized_repo) == 3
    # The work of the first item is in the second item's commit, under that item's message.
    assert _messages_since(initialized_repo, base) == [*ITEM_MESSAGES[1:], FINAL_MESSAGE]
    carried = _files_of(initialized_repo, _commits_since(initialized_repo, base)[0])
    assert "src/item_001.txt" in carried and "src/item_002.txt" in carried
    assert _uncommitted(initialized_repo) == []
    _only_reads(agent, fake_openspec)


def _completed_and_released(
    repo: Path, fake: FakeOpenSpec, tmp_path: Path
) -> tuple[SimulatedAgent, str]:
    agent, _ = _committing_agent(repo, fake, tmp_path, items=1)
    _start_json(agent)
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    assert _uncommitted(repo) == []
    return agent, _head(repo)


def test_plan_archive_is_committed_in_a_clean_worktree(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, completed = _completed_and_released(initialized_repo, fake_openspec, tmp_path)

    archived = agent.archive()

    document = archived.json()
    assert document["commit"] == {"message": ARCHIVE_MESSAGE}
    assert _messages_since(initialized_repo, completed) == [ARCHIVE_MESSAGE]
    assert _uncommitted(initialized_repo) == []
    (commit,) = _commits_since(initialized_repo, completed)
    moved = _files_of(initialized_repo, commit)
    assert f"{document['archivePath']}/plan.md" in moved
    assert all(path.startswith(("sinsekvo/plans/demo/", "sinsekvo/archive/")) for path in moved)
    # A repeated archive changes nothing and names no commit.
    again = agent.archive()
    assert (again.json()["changed"], again.json()["commit"]) == (False, None)
    assert _head(initialized_repo) == commit
    _only_reads(agent, fake_openspec)


def test_plan_archive_is_left_uncommitted_beside_other_work(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, completed = _completed_and_released(initialized_repo, fake_openspec, tmp_path)
    (initialized_repo / "later-work.txt").write_text("started after the plan completed\n")

    archived = agent.archive()

    # The command line names the commit; the agent does not make it, because the worktree
    # held work that is not the plan's.
    assert archived.json()["commit"] == {"message": ARCHIVE_MESSAGE}
    assert plan_state(initialized_repo)["status"] == "archived"
    assert (initialized_repo / archived.json()["archivePath"] / "plan.md").is_file()
    assert _head(initialized_repo) == completed
    assert ARCHIVE_MESSAGE not in agent.commits
    uncommitted = _uncommitted(initialized_repo)
    assert "?? later-work.txt" in uncommitted
    assert any(archived.json()["archivePath"] in line for line in uncommitted)


def test_plan_archived_by_the_policy_is_in_the_final_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=1)
    _start_json(agent)

    last = agent.drive()

    assert last.next["disposition"] == "completed"
    assert plan_state(initialized_repo)["status"] == "archived"
    assert _messages_since(initialized_repo, base) == [ITEM_MESSAGES[0], FINAL_MESSAGE]
    final = _files_of(initialized_repo, _commits_since(initialized_repo, base)[-1])
    assert f"{last.next['archivePath']}/report.md" in final
    assert _uncommitted(initialized_repo) == []


# Adaptive repair, amendment and the upgrade of a plan in progress


def _status(repo: Path) -> dict[str, Any]:
    result = run_cli("status", "demo", "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    document = result.json()
    assert isinstance(document, dict)
    return document


def _stages_of(agent: SimulatedAgent, item_id: str) -> list[str]:
    return [
        step.next["stage"]
        for step in agent.history
        if step.next["disposition"] == "stage" and step.next["itemId"] == item_id
    ]


def test_flaky_test_of_an_earlier_item_is_repaired_within_the_policy(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    stub = initialized_repo / FLAKY_TEST
    stub.parent.mkdir(parents=True)
    stub.write_text("def test_stub():\n    assert True\n")
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path)
    agent.script[("002", "verify", 1)] = "fail-outside"
    agent.script[("002", "apply", 2)] = "repair"
    assert agent.start().returncode == 0

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    stages = ["explore", "propose", "apply", "verify", "apply", "verify", "archive"]
    assert _stages_of(agent, "002") == stages
    announced = [*ITEM_MESSAGES, FINAL_MESSAGE]
    assert agent.commits == announced
    assert _messages_since(initialized_repo, base) == announced
    second = _commits_since(initialized_repo, base)[1]
    assert FLAKY_TEST in _files_of(initialized_repo, second)
    assert stub.read_text() == "def test_stub():\n    assert True\n# repaired by item 002\n"
    status = _status(initialized_repo)
    assert status["persisted"]["adaptiveRepairs"] == {
        "used": 1,
        "limit": 5,
        "repairs": [{"itemId": "002", "attempt": 2, "files": [FLAKY_TEST]}],
    }
    text = run_cli("status", "demo", cwd=initialized_repo).stdout
    assert f"Adaptive repairs (1 of 5):\n  002 apply #2: {FLAKY_TEST}\n" in text
    report = (initialized_repo / "sinsekvo" / "plans" / "demo" / "report.md").read_text()
    assert f"## Deviations\n\n- Item 002 repaired {FLAKY_TEST} in apply attempt 2\n" in report
    _only_reads(agent, fake_openspec)


def test_amendment_of_a_blocked_item_continues_it_to_completion(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent, base = _committing_agent(initialized_repo, fake_openspec, tmp_path, items=2)
    agent.outside_file = "src/app/signals.py"
    agent.script[("002", "verify", 1)] = "fail-outside"
    assert agent.start().returncode == 0

    blocked = agent.drive()

    assert blocked.next["disposition"] == "blocked", blocked
    assert blocked.next["code"] == "repair.outside_policy"
    assert agent.release().returncode == 0
    assert agent.commits == ITEM_MESSAGES[:1]
    plan = initialized_repo / PLAN
    before = plan.read_bytes()

    # The developer approved the proposed text; the agent writes exactly it and approves.
    amendment = "Also install the signal handler of src/app/signals.py before the slow imports."
    approved = agent.amend("002", amendment, "The repair lies outside the repair policy")

    assert approved.returncode == 0, approved.stderr
    assert approved.json()["approval"]["amendedItems"] == ["002"]
    metadata = json.loads((plan.parent / "metadata.json").read_text())
    last_revision = metadata["proposalRevisions"][-1]
    assert (last_revision["revision"], last_revision["digest"]) == (
        2,
        approved.json()["approval"]["digest"],
    )
    assert plan.read_bytes() == before.replace(b"- Revision: 1", b"- Revision: 2").replace(
        b"Implement step 2.\n```", f"Implement step 2.\n{amendment}\n```".encode()
    )
    agent = agent.new_session()
    result = agent.start()
    assert result.returncode == 0, result.stderr
    # The item's work is uncommitted beside the plan, so the start names no commit of its own:
    # the amended plan goes into the item's commit.
    assert result.json()["commit"] is None

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    assert _stages_of(agent, "002") == ["propose", "apply", "verify", "archive"]
    announced = [ITEM_MESSAGES[0], ITEM_MESSAGES[1], FINAL_MESSAGE]
    assert agent.commits == announced
    assert _messages_since(initialized_repo, base) == announced
    item_commit = _commits_since(initialized_repo, base)[1]
    assert PLAN in _files_of(initialized_repo, item_commit)
    assert "- Revision: 2" in git(initialized_repo, "show", f"{item_commit}:{PLAN}")
    approvals = plan_state(initialized_repo)["approvals"]
    assert [approval["amendedItems"] for approval in approvals] == [[], ["002"]]
    assert approvals[-1]["note"] == "The repair lies outside the repair policy"
    report = (initialized_repo / "sinsekvo" / "plans" / "demo" / "report.md").read_text()
    assert "- Revision 2 amended 002: The repair lies outside the repair policy\n" in report
    _only_reads(agent, fake_openspec)


def test_plan_upgraded_in_the_middle_continues_to_completion(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec, tmp_path, chained_items(2))
    agent.evidence_version = 1
    assert agent.start().returncode == 0
    complete_through(agent, "001")
    agent.open("002", "apply")
    agent.end_session()
    first = plan_state(initialized_repo)["items"]["001"]["attempts"]

    def to_version_1(state: PlanState) -> None:
        state.schema_version = 1

    edit_state(initialized_repo, "demo", to_version_1)
    stored = plan_state(initialized_repo)
    assert stored["schemaVersion"] == 1
    assert "applyRoundStart" not in stored["items"]["002"]

    upgraded = agent.new_session()
    upgraded.evidence_version = 2
    assert upgraded.start().returncode == 0
    last = upgraded.drive()

    assert last.next["disposition"] == "completed", last
    state = plan_state(initialized_repo)
    assert state["schemaVersion"] == 3
    assert state["items"]["001"]["attempts"] == first
    apply = [a for a in state["items"]["002"]["attempts"] if a["stage"] == "apply"]
    assert [(attempt["number"], attempt["result"]) for attempt in apply] == [(1, "passed")]
    # The new session continues the list of commits the earlier one began.
    assert upgraded.commits == [*ITEM_MESSAGES[:2], FINAL_MESSAGE]
    _only_reads(upgraded, fake_openspec)

"""The stage gates of Explore, Propose, Apply and Verify, and the stage intents."""

import json
import shutil
from pathlib import Path
from typing import Any

from tests.fixtures.agent import PASSING_CHECK, SimulatedAgent, plan_state, prepare
from tests.fixtures.cli import CliResult
from tests.fixtures.engine import events_of
from tests.fixtures.evidence import check_run, criteria_met, evidence_document, write_evidence
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_change, snapshot_tree
from tests.fixtures.runtime import runtime_snapshot

INTENTS = "sinsekvo/.runtime/demo/intents"


def _close(agent: SimulatedAgent, item_id: str, stage: str, **members: Any) -> CliResult:
    offered = agent.next()
    attempt = offered["attempt"]
    document = evidence_document(
        plan_id="demo", item_id=item_id, stage=stage, attempt=attempt, **members
    )
    evidence = write_evidence(
        agent.repo, "demo", f"item-{item_id}-{stage}-{attempt}.json", document
    )
    return agent.transition(
        item_id, stage, "passed", revision=offered["stateRevision"], evidence=evidence
    )


def _refused(result: CliResult, code: str) -> None:
    assert result.returncode == 3, result.stdout + result.stderr
    assert result.json()["error"]["code"] == code


def _last_attempt(agent: SimulatedAgent, item_id: str = "001") -> dict[str, Any]:
    attempt = plan_state(agent.repo)["items"][item_id]["attempts"][-1]
    assert isinstance(attempt, dict)
    return attempt


def test_scope_conflict(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "explore")

    result = _close(agent, "001", "explore", scopeConflicts=["Item 002 already covers this."])

    _refused(result, "gate.scope_conflict")
    attempt = _last_attempt(agent)
    assert (attempt["result"], attempt["reason"]) == ("failed", "gate.scope_conflict")
    item = plan_state(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "explore")


def test_unresolved_major_finding(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "explore")

    result = _close(
        agent, "001", "explore", findings=[{"severity": "major", "message": "Unclear scope."}]
    )

    _refused(result, "gate.blocking_findings")


def test_minor_findings_do_not_block(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "explore")

    result = _close(
        agent, "001", "explore", findings=[{"severity": "minor", "message": "A remark."}]
    )

    assert result.returncode == 0, result.stderr


def test_unrelated_change_with_the_items_id(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "propose")
    foreign = add_change(initialized_repo, "sv-demo-001-step")
    content = snapshot_tree(foreign)
    before = runtime_snapshot(initialized_repo)

    result = agent.transition("001", "propose", "started", revision=offered["stateRevision"])

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.invalid"
    assert "plan.change_id.openspec_collision" in result.stderr
    assert runtime_snapshot(initialized_repo) == before
    assert snapshot_tree(foreign) == content
    assert fake_openspec.only_read_commands_were_used()


def test_propose_records_ownership_and_its_intent(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    agent.open("001", "propose")

    item = plan_state(initialized_repo)["items"]["001"]
    assert item["changeOwned"] is True
    intent = json.loads((initialized_repo / INTENTS / "item-001-propose-1.json").read_text())
    assert intent["operation"] == "create-change"
    assert intent["preOperation"] == {"changeActive": False, "archives": []}
    assert (intent["itemId"], intent["changeId"], intent["attempt"]) == (
        "001",
        "sv-demo-001-step",
        1,
    )
    assert intent["planDigest"] == plan_state(initialized_repo)["approval"]["digest"]
    assert item["attempts"][-1]["intent"] == f"{INTENTS}/item-001-propose-1.json"
    agent.step()
    validation = agent.cli("plan", "validate", "demo", "--json")
    assert validation.returncode == 0, validation.stdout


def test_explore_and_verify_write_no_intent(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    agent.open("001", "verify")

    names = sorted(path.name for path in (initialized_repo / INTENTS).iterdir())
    assert names == ["item-001-apply-1.json", "item-001-propose-1.json"]
    apply = json.loads((initialized_repo / INTENTS / "item-001-apply-1.json").read_text())
    assert apply["operation"] == "implement-change"
    assert apply["preOperation"]["tasks"] == {"total": 1, "complete": 0, "remaining": 1}


def test_change_not_created(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "propose", 1)] = "claim"
    agent.advance_to("001", "propose")

    step = agent.step()

    assert step.closed is not None
    _refused(step.closed, "gate.change_missing")
    assert _last_attempt(agent)["reason"] == "gate.change_missing"


def test_strict_validation_fails(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "propose")
    assert agent.openspec("new", "change", "sv-demo-001-step").returncode == 0
    change = initialized_repo / "openspec" / "changes" / "sv-demo-001-step"
    (change / "proposal.md").write_text("## Why\n\nNo delta.\n")
    (change / "tasks.md").write_text("- [ ] 1.1 Task\n")

    result = _close(agent, "001", "propose")

    _refused(result, "gate.validation_failed")
    assert "No deltas found" in result.stderr


def test_artifacts_required_before_implementation(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "propose")
    assert agent.openspec("new", "change", "sv-demo-001-step").returncode == 0

    result = _close(agent, "001", "propose")

    _refused(result, "gate.artifacts_incomplete")
    assert "tasks" in result.stderr


def test_apply_needs_the_active_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "apply")
    shutil.rmtree(initialized_repo / "openspec" / "changes" / "sv-demo-001-step")

    result = agent.transition("001", "apply", "started", revision=offered["stateRevision"])

    _refused(result, "gate.change_missing")
    state = plan_state(initialized_repo)
    item = state["items"]["001"]
    assert (item["status"], item["stage"], item["blocker"]["code"]) == (
        "blocked",
        "apply",
        "gate.change_missing",
    )
    assert all(attempt["stage"] != "apply" for attempt in item["attempts"])
    assert state["status"] == "blocked"


def test_tasks_remaining(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "claim"
    agent.advance_to("001", "apply")

    step = agent.step()

    assert step.closed is not None
    _refused(step.closed, "gate.tasks_incomplete")
    item = plan_state(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "apply")
    plan = (initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md").read_bytes()
    assert b"- [x]" not in plan


def _verify_evidence(
    agent: SimulatedAgent, *, checks: list[dict[str, Any]], **members: Any
) -> tuple[str, int]:
    offered = agent.next()
    context = agent.context("001")
    document = evidence_document(
        plan_id="demo",
        item_id="001",
        stage="verify",
        attempt=offered["attempt"],
        checks=checks,
        criteria=members.pop("criteria", criteria_met(context["criteria"])),
        fingerprint=context["fingerprint"],
        **members,
    )
    path = write_evidence(agent.repo, "demo", "item-001-verify-1.json", document)
    return path, offered["stateRevision"]


def _verify(agent: SimulatedAgent, *, checks: list[dict[str, Any]], **members: Any) -> CliResult:
    evidence, revision = _verify_evidence(agent, checks=checks, **members)
    return agent.transition("001", "verify", "passed", revision=revision, evidence=evidence)


def test_configured_check_missing(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(
        initialized_repo, fake_openspec, item_checks=[PASSING_CHECK, ["uv", "run", "pytest"]]
    )
    agent.open("001", "verify")

    result = _verify(agent, checks=[check_run(PASSING_CHECK)])

    _refused(result, "gate.checks_missing")
    assert "['uv', 'run', 'pytest']" in result.stderr
    item = plan_state(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "verify")


def test_unmapped_criterion(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")

    result = _verify(agent, checks=[check_run(PASSING_CHECK)], criteria=[])

    _refused(result, "gate.criteria_unmapped")


def test_criterion_mapped_twice(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")

    result = _verify(
        agent,
        checks=[check_run(PASSING_CHECK)],
        criteria=criteria_met(["The item is done.", "The item is done."]),
    )

    _refused(result, "gate.criteria_unmapped")


def test_unmet_criterion(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")
    unmet = [{"criterion": "The item is done.", "result": "unmet", "evidence": ["Not yet."]}]

    result = _verify(agent, checks=[check_run(PASSING_CHECK)], criteria=unmet)

    _refused(result, "gate.criteria_unmet")


def test_empty_configured_checks(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, item_checks=[])
    agent.open("001", "verify")

    result = _verify(agent, checks=[])

    _refused(result, "gate.checks_missing")


def test_failed_check(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "verify", 1)] = "failing-check"
    agent.advance_to("001", "verify")

    step = agent.step()

    assert step.closed is not None
    _refused(step.closed, "gate.checks_failed")


def test_files_changed_during_verification(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")
    evidence, revision = _verify_evidence(agent, checks=[check_run(PASSING_CHECK)])
    (initialized_repo / "src" / "item_001.txt").write_text("changed while verifying\n")

    result = agent.transition("001", "verify", "passed", revision=revision, evidence=evidence)

    _refused(result, "gate.fingerprint_stale")
    assert "source" in result.stderr


def test_verify_needs_complete_tasks(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")
    tasks = initialized_repo / "openspec" / "changes" / "sv-demo-001-step" / "tasks.md"
    tasks.write_text(tasks.read_text() + "- [ ] 1.2 Forgotten\n")

    result = _verify(agent, checks=[check_run(PASSING_CHECK)])

    _refused(result, "gate.tasks_incomplete")


def test_passed_verification_is_recorded(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")

    result = _verify(agent, checks=[check_run(PASSING_CHECK)])

    assert result.returncode == 0, result.stderr
    item = plan_state(initialized_repo)["items"]["001"]
    assert item["stage"] == "archive"
    verification = item["verification"]
    assert verification["attempt"] == 1
    assert verification["evidence"]["path"].endswith("item-001-verify-1.json")
    recorded = json.loads((initialized_repo / verification["evidence"]["path"]).read_text())
    assert verification["fingerprint"] == recorded["fingerprint"]
    assert item["checkpoints"]["verify"]["evidence"] == verification["evidence"]


def test_archive_intent_precedes_the_attempt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    add_change(initialized_repo, "sv-unrelated-change")

    agent.open("001", "archive")

    intent = json.loads((initialized_repo / INTENTS / "item-001-archive-1.json").read_text())
    item = plan_state(initialized_repo)["items"]["001"]
    assert intent["operation"] == "archive-change"
    pre = intent["preOperation"]
    assert pre["activeChanges"] == ["sv-demo-001-step", "sv-unrelated-change"]
    assert pre["archives"] == []
    assert pre["verifiedFingerprint"] == item["verification"]["fingerprint"]
    assert pre["verificationEvidence"] == item["verification"]["evidence"]
    assert item["attempts"][-1]["intent"] == f"{INTENTS}/item-001-archive-1.json"


def test_verify_does_not_start_on_open_tasks(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "verify")
    agent.add_tasks("sv-demo-001-step", count=7)
    before = plan_state(initialized_repo)["items"]["001"]["attempts"]

    result = agent.transition("001", "verify", "started", revision=offered["stateRevision"])

    _refused(result, "verify.tasks_open")
    assert "7 open task(s)" in result.stderr
    item = plan_state(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"], item["verification"]) == ("running", "apply", None)
    assert item["attempts"] == before
    assert item["applyRoundStart"] == 2
    events = events_of(initialized_repo)
    assert events[-1]["type"] == "stage.returned"
    assert (events[-1]["data"]["from"], events[-1]["data"]["to"]) == ("verify", "apply")
    assert events[-1]["data"]["reason"] == "verify.tasks_open"
    offered = agent.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"]) == ("apply", 2, False)


def test_return_for_open_tasks_opens_a_new_apply_round(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "fail"
    offered = agent.advance_to("001", "verify")
    agent.add_tasks("sv-demo-001-step")
    _refused(
        agent.transition("001", "verify", "started", revision=offered["stateRevision"]),
        "verify.tasks_open",
    )

    step = agent.step()

    assert step.failed is None, step.failed
    assert plan_state(initialized_repo)["items"]["001"]["stage"] == "verify"


def test_complete_change_opens_verify(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "verify")

    result = agent.transition("001", "verify", "started", revision=offered["stateRevision"])

    assert result.returncode == 0, result.stderr
    assert plan_state(initialized_repo)["items"]["001"]["attempts"][-1]["stage"] == "verify"


def test_final_stage_reads_no_task_progress(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.advance_to(None, "verify")
    before = len(fake_openspec.invocations_by(None))

    result = agent.transition(None, "verify", "started", revision=offered["stateRevision"])

    assert result.returncode == 0, result.stderr
    assert all(
        argv[:2] != ["instructions", "apply"]
        for argv in fake_openspec.invocations_by(None)[before:]
    )

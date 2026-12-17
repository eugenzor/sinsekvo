"""``run transition``: edges, evidence, the failure policy, provenance and freshness."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.agent import SimulatedAgent, configure, plan_state, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import commit_all, events_of
from tests.fixtures.evidence import evidence_document, write_evidence
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_edits import APPROVED_CONTENT_EDITS, edit_approved_content
from tests.fixtures.runtime import runtime_snapshot


def _evidence(
    agent: SimulatedAgent, item_id: str | None, stage: str, attempt: int, **kw: Any
) -> str:
    document = evidence_document(
        plan_id="demo", item_id=item_id, stage=stage, attempt=attempt, **kw
    )
    name = f"{'final' if item_id is None else 'item-' + item_id}-{stage}-{attempt}.json"
    return write_evidence(agent.repo, "demo", name, document)


def _revision(agent: SimulatedAgent) -> int:
    revision = agent.next()["stateRevision"]
    assert isinstance(revision, int)
    return revision


@pytest.fixture
def agent(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> SimulatedAgent:
    return prepare(initialized_repo, fake_openspec)


def _unchanged(agent: SimulatedAgent, result: CliResult, code: str, exit_code: int) -> None:
    assert result.returncode == exit_code, result.stdout + result.stderr
    assert result.json()["error"]["code"] == code


def test_successful_transition_as_json(agent: SimulatedAgent) -> None:
    result = agent.transition("001", "explore", "started", revision=_revision(agent))

    document = result.json()
    assert {key: document[key] for key in document if key != "schemaVersion"} == {
        "planId": "demo",
        "target": "item",
        "itemId": "001",
        "stage": "explore",
        "outcome": "started",
        "attempt": 1,
        "status": "running",
        "currentStage": "explore",
        "planStatus": "running",
        "stateRevision": 3,
        "commit": None,
    }
    assert result.stderr == ""
    attempt = plan_state(agent.repo)["items"]["001"]["attempts"][0]
    assert (attempt["stage"], attempt["number"], attempt["result"]) == ("explore", 1, "open")


def test_stale_revision(agent: SimulatedAgent) -> None:
    before = runtime_snapshot(agent.repo)

    result = agent.transition("001", "explore", "started", revision=_revision(agent) - 1)

    _unchanged(agent, result, "state.stale_revision", 5)
    assert runtime_snapshot(agent.repo) == before


@pytest.mark.parametrize("presented", ["token", "run"])
def test_wrong_token_or_run(agent: SimulatedAgent, presented: str) -> None:
    before = runtime_snapshot(agent.repo)
    revision = _revision(agent)
    if presented == "token":
        agent.token = agent.token[::-1]
    else:
        agent.run_id = "another-run"

    result = agent.transition("001", "explore", "started", revision=revision)

    _unchanged(agent, result, "lock.not_owner", 5)
    assert runtime_snapshot(agent.repo) == before


def test_no_lock(agent: SimulatedAgent) -> None:
    revision = _revision(agent)
    assert agent.pause().returncode == 0
    before = runtime_snapshot(agent.repo)

    result = agent.transition("001", "explore", "started", revision=revision + 1)

    _unchanged(agent, result, "lock.not_owner", 5)
    assert runtime_snapshot(agent.repo) == before


@pytest.mark.parametrize("edit", sorted(APPROVED_CONTENT_EDITS))
def test_edited_approved_content_invalidates(agent: SimulatedAgent, edit: str) -> None:
    revision = _revision(agent)
    edit_approved_content(agent.repo / "sinsekvo" / "plans" / "demo" / "plan.md", edit)

    result = agent.transition("001", "explore", "started", revision=revision)

    _unchanged(agent, result, "approval.digest_mismatch", 6)
    state = plan_state(agent.repo)
    assert (state["status"], state["approval"], state["run"]) == ("proposed", None, None)
    assert state["items"]["001"]["attempts"] == []
    assert not (agent.repo / "sinsekvo" / ".runtime" / "repository.lock").exists()
    assert events_of(agent.repo)[-1]["type"] == "approval.invalidated"
    refused = agent.start()
    assert (refused.returncode, refused.json()["error"]["code"]) == (6, "approval.missing")
    assert plan_state(agent.repo)["items"]["001"]["attempts"] == []


def test_checkbox_change_does_not_invalidate(agent: SimulatedAgent) -> None:
    plan = agent.repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    data = plan.read_bytes()
    position = data.rindex(b"- [ ] Complete")
    plan.write_bytes(data[:position] + b"- [x] Complete" + data[position + 14 :])

    result = agent.transition("001", "explore", "started", revision=_revision(agent))

    assert result.returncode == 0, result.stderr


def test_skipping_ahead(agent: SimulatedAgent) -> None:
    agent.advance_to("001", "apply")
    before = runtime_snapshot(agent.repo)

    result = agent.transition("001", "archive", "started", revision=_revision(agent))

    _unchanged(agent, result, "transition.invalid", 2)
    assert runtime_snapshot(agent.repo) == before


def test_starting_twice(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")

    result = agent.transition("001", "explore", "started", revision=offered["stateRevision"])

    _unchanged(agent, result, "transition.invalid", 2)


def test_later_item_first(agent: SimulatedAgent) -> None:
    result = agent.transition("002", "explore", "started", revision=_revision(agent))

    _unchanged(agent, result, "transition.invalid", 2)


def test_closing_without_starting(agent: SimulatedAgent) -> None:
    evidence = _evidence(agent, "001", "explore", 1)

    result = agent.transition(
        "001", "explore", "passed", revision=_revision(agent), evidence=evidence
    )

    _unchanged(agent, result, "transition.invalid", 2)


def test_final_started_too_early(agent: SimulatedAgent) -> None:
    result = agent.transition(None, "verify", "started", revision=_revision(agent))

    _unchanged(agent, result, "transition.invalid", 2)


@pytest.mark.parametrize("target", [("001", "--final"), ()])
def test_item_and_final_together_or_neither(agent: SimulatedAgent, target: tuple[str, ...]) -> None:
    result = agent.cli(
        "run",
        "transition",
        "demo",
        *target,
        "--run-id",
        agent.run_id,
        "--run-token",
        agent.token,
        "--expected-revision",
        str(_revision(agent)),
        "--stage",
        "verify",
        "--outcome",
        "started",
        "--json",
    )

    assert result.returncode == 2


def test_explore_passed_moves_to_propose(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    evidence = _evidence(agent, "001", "explore", 1)

    result = agent.transition(
        "001", "explore", "passed", revision=offered["stateRevision"], evidence=evidence
    )

    assert result.returncode == 0, result.stderr
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "propose")
    checkpoint = item["checkpoints"]["explore"]
    assert checkpoint["attempt"] == 1
    assert checkpoint["evidence"]["path"] == evidence
    assert checkpoint["evidence"]["digest"].startswith("sha256:")
    assert item["attempts"][0]["evidence"] == checkpoint["evidence"]
    assert events_of(agent.repo)[-1]["type"] == "stage.passed"


def test_passed_without_evidence(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    before = runtime_snapshot(agent.repo)

    result = agent.transition("001", "explore", "passed", revision=offered["stateRevision"])

    _unchanged(agent, result, "evidence.invalid", 2)
    assert runtime_snapshot(agent.repo) == before


def test_evidence_outside_the_runtime_directory(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    notes = agent.repo / "notes.json"
    notes.write_text("{}")
    before = runtime_snapshot(agent.repo)

    result = agent.transition(
        "001", "explore", "passed", revision=offered["stateRevision"], evidence="notes.json"
    )

    _unchanged(agent, result, "evidence.outside_runtime", 2)
    assert runtime_snapshot(agent.repo) == before


def test_evidence_for_another_attempt(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    evidence = _evidence(agent, "001", "explore", 2)

    result = agent.transition(
        "001", "explore", "passed", revision=offered["stateRevision"], evidence=evidence
    )

    _unchanged(agent, result, "evidence.mismatch", 2)


def test_apply_failed_without_evidence_is_recorded(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "apply")

    result = agent.transition("001", "apply", "failed", revision=offered["stateRevision"])

    assert result.returncode == 0, result.stderr
    attempt = plan_state(agent.repo)["items"]["001"]["attempts"][-1]
    assert (attempt["result"], attempt["evidence"], attempt["reason"]) == (
        "failed",
        None,
        "stage.failed",
    )


def test_failed_verify_needs_evidence(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "verify")

    result = agent.transition("001", "verify", "failed", revision=offered["stateRevision"])

    _unchanged(agent, result, "evidence.invalid", 2)


def test_retry_within_the_budget_then_exhaustion(agent: SimulatedAgent) -> None:
    agent.script[("001", "apply", 1)] = "fail"
    agent.script[("001", "apply", 2)] = "fail"
    agent.advance_to("001", "apply")

    agent.step()

    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "apply")
    assert [attempt["result"] for attempt in item["attempts"]][-1] == "failed"
    offered = agent.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"]) == ("apply", 2, False)

    agent.step()

    state = plan_state(agent.repo)
    item = state["items"]["001"]
    assert (state["status"], item["status"], item["stage"]) == ("blocked", "blocked", "apply")
    assert item["blocker"]["code"] == "attempts.exhausted"
    assert item["blocker"]["message"].startswith("`apply` used 2 of 2 attempts")
    blocked = agent.next()
    assert (blocked["disposition"], blocked["code"]) == ("blocked", "attempts.exhausted")
    assert b"- [x]" not in (agent.repo / "sinsekvo" / "plans" / "demo" / "plan.md").read_bytes()
    for item_id, stage in (("001", "apply"), ("001", "archive"), ("002", "explore")):
        result = agent.transition(item_id, stage, "started", revision=blocked["stateRevision"])
        _unchanged(agent, result, "transition.invalid", 2)


def test_blocked_outcome_blocks_at_once(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "propose")
    evidence = _evidence(
        agent, "001", "propose", 1, outcome="blocked", summary="Credentials are missing."
    )

    result = agent.transition(
        "001", "propose", "blocked", revision=offered["stateRevision"], evidence=evidence
    )

    assert result.returncode == 0
    blocker = plan_state(agent.repo)["items"]["001"]["blocker"]
    assert (blocker["stage"], blocker["code"], blocker["message"]) == (
        "propose",
        "stage.blocked",
        "Credentials are missing.",
    )
    assert blocker["approvalDigest"] == plan_state(agent.repo)["approval"]["digest"]


def test_observed_values_are_recorded(agent: SimulatedAgent) -> None:
    agent.advance_to("001", "verify")

    apply = plan_state(agent.repo)["items"]["001"]["attempts"][2]["provenance"]
    assert apply == {
        "worker": "sinsekvo-openspec-apply",
        "requestedModel": "opus",
        "requestedEffort": "medium",
        "observedModel": "opus",
        "observedEffort": "medium",
        "configDigest": plan_state(agent.repo)["run"]["configDigest"],
    }


def test_observed_values_unknown(agent: SimulatedAgent) -> None:
    agent.report_observed = False
    agent.advance_to("001", "propose")

    explore = plan_state(agent.repo)["items"]["001"]["attempts"][0]
    assert (explore["provenance"]["observedModel"], explore["provenance"]["observedEffort"]) == (
        "unknown",
        "unknown",
    )
    assert explore["runId"] == agent.run_id
    assert explore["approvalDigest"] == plan_state(agent.repo)["approval"]["digest"]
    assert explore["startedAt"] <= explore["finishedAt"]


def test_different_model_blocks(agent: SimulatedAgent) -> None:
    agent.script[("001", "apply", 1)] = "mismatch"
    agent.advance_to("001", "apply")

    step = agent.step()

    assert step.closed is not None
    _unchanged(agent, step.closed, "provenance.mismatch", 3)
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("blocked", "apply")
    assert item["attempts"][-1]["provenance"]["observedModel"] == "haiku"
    assert item["attempts"][-1]["result"] == "blocked"


def test_different_effort_blocks(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    evidence = _evidence(agent, "001", "explore", 1)

    result = agent.transition(
        "001",
        "explore",
        "passed",
        revision=offered["stateRevision"],
        evidence=evidence,
        observed=("fable", "low"),
    )

    _unchanged(agent, result, "provenance.mismatch", 3)


def test_resolved_model_identifier_matches(agent: SimulatedAgent) -> None:
    offered = agent.advance_to("001", "apply")
    started = agent.transition("001", "apply", "started", revision=offered["stateRevision"])
    context = agent.context("001")
    agent._apply("001", "sv-demo-001-step")
    evidence = write_evidence(
        agent.repo,
        "demo",
        "item-001-apply-1.json",
        evidence_document(plan_id="demo", item_id="001", stage="apply", attempt=context["attempt"]),
    )

    result = agent.transition(
        "001",
        "apply",
        "passed",
        revision=started.json()["stateRevision"],
        evidence=evidence,
        observed=("claude-opus-5-5", "medium"),
    )

    assert result.returncode == 0, result.stderr


def test_configuration_edited_mid_run(agent: SimulatedAgent) -> None:
    configure(agent.repo, sync=False, execution={"max_attempts_per_stage": 3})
    before = runtime_snapshot(agent.repo)

    result = agent.transition("001", "explore", "started", revision=_revision(agent))

    _unchanged(agent, result, "config.changed_during_run", 3)
    assert runtime_snapshot(agent.repo) == before


def test_defect_found_returns_to_apply(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "fail"
    agent.advance_to("001", "verify")

    agent.step()

    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"], item["verification"]) == ("running", "apply", None)
    result = agent.transition("001", "archive", "started", revision=_revision(agent))
    _unchanged(agent, result, "transition.invalid", 2)


def test_repair_succeeds(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "fail"
    agent.advance_to("001", "verify")
    agent.step()

    offered = agent.advance_to("001", "archive")

    item = plan_state(agent.repo)["items"]["001"]
    assert item["verification"]["attempt"] == 2
    assert [a["stage"] for a in item["attempts"]] == [
        "explore",
        "propose",
        "apply",
        "verify",
        "apply",
        "verify",
    ]
    started = agent.transition("001", "archive", "started", revision=offered["stateRevision"])
    assert started.returncode == 0, started.stderr


def test_repair_exhausted(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"

    last = agent.drive()

    assert (last.next["disposition"], last.next["stage"], last.next["code"]) == (
        "blocked",
        "verify",
        "attempts.exhausted",
    )


def test_failed_verify_gate_stays_at_verify(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "omit-criterion"
    agent.advance_to("001", "verify")

    step = agent.step()

    assert step.closed is not None
    _unchanged(agent, step.closed, "gate.criteria_unmapped", 3)
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "verify")


@pytest.mark.parametrize("edit", ["source", "evidence"])
def test_stale_verification_returns_to_verify(agent: SimulatedAgent, edit: str) -> None:
    offered = agent.advance_to("001", "archive")
    if edit == "source":
        (agent.repo / "src" / "item_001.txt").write_text("edited after verification\n")
    else:
        evidence = agent.repo / "sinsekvo/.runtime/demo/evidence/item-001-verify-1.json"
        evidence.write_text(evidence.read_text().replace("follows", "really follows"))

    result = agent.transition("001", "archive", "started", revision=offered["stateRevision"])

    _unchanged(agent, result, "verification.stale", 3)
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["stage"], item["verification"]) == ("verify", None)
    assert all(attempt["stage"] != "archive" for attempt in item["attempts"])
    intents = agent.repo / "sinsekvo/.runtime/demo/intents"
    assert not any("archive" in path.name for path in intents.iterdir())
    assert events_of(agent.repo)[-1]["type"] == "verification.stale"
    assert agent.next()["stage"] == "verify"


def test_token_from_the_environment(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)

    result = run_cli(
        "run",
        "transition",
        "demo",
        "001",
        "--run-id",
        agent.run_id,
        "--expected-revision",
        str(_revision(agent)),
        "--stage",
        "explore",
        "--outcome",
        "started",
        "--json",
        cwd=initialized_repo,
        env={"SINSEKVO_RUN_TOKEN": agent.token},
    )

    assert result.returncode == 0, result.stderr
    assert result.json()["stateRevision"] == 3


def test_text_output_and_diagnostics_on_stderr(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)
    base = ["run", "transition", "demo", "001", "--run-id", agent.run_id]
    common = ["--run-token", agent.token, "--stage", "explore", "--outcome", "started"]

    ok = run_cli(*base, *common, "--expected-revision", "2", cwd=initialized_repo)
    refused = run_cli(*base, *common, "--expected-revision", "2", "--json", cwd=initialized_repo)

    assert ok.stdout == "item 001: explore started; now running at explore (state revision 3)\n"
    assert refused.returncode == 5
    assert set(refused.json()) == {"schemaVersion", "error"}
    assert refused.stderr.startswith("error: expected state revision 2")


def test_concurrent_transitions_of_one_run(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)
    revision = str(_revision(agent))
    arguments = [
        sys.executable,
        "-m",
        "sinsekvo",
        "run",
        "transition",
        "demo",
        "001",
        "--run-id",
        agent.run_id,
        "--run-token",
        agent.token,
        "--expected-revision",
        revision,
        "--stage",
        "explore",
        "--outcome",
        "started",
        "--json",
    ]

    processes = [
        subprocess.Popen(arguments, cwd=initialized_repo, stdout=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    outputs = [(process.communicate(timeout=120)[0], process.returncode) for process in processes]

    assert sorted(code for _, code in outputs) == [0, 5]
    refused = next(output for output, code in outputs if code == 5)
    assert '"code": "state.stale_revision"' in refused
    assert len(plan_state(initialized_repo)["items"]["001"]["attempts"]) == 1


def test_completed_plan_refuses_transitions(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    from tests.fixtures.plans import chained_items

    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    before = runtime_snapshot(initialized_repo)

    result = agent.transition(None, "verify", "started", revision=_revision(agent))

    _unchanged(agent, result, "transition.invalid", 2)
    assert runtime_snapshot(initialized_repo) == before


@pytest.mark.parametrize(
    ("situation", "exit_code", "code"),
    [
        ("skip", 2, "transition.invalid"),
        ("config", 3, "config.changed_during_run"),
        ("edit", 6, "approval.digest_mismatch"),
    ],
)
def test_exit_codes_through_the_command_line(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    situation: str,
    exit_code: int,
    code: str,
) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)
    stage = "apply" if situation == "skip" else "explore"
    if situation == "config":
        configure(initialized_repo, sync=False, execution={"max_attempts_per_stage": 5})
    if situation == "edit":
        plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
        plan.write_bytes(plan.read_bytes().replace(b"Implement step 1.", b"Implement step one."))

    result = agent.transition("001", stage, "started", revision=2)

    assert result.returncode == exit_code
    assert result.json()["error"]["code"] == code
    assert result.stderr.startswith("error: ")


def test_one_event_per_transition(agent: SimulatedAgent) -> None:
    offered = agent.open("001", "explore")
    evidence = _evidence(agent, "001", "explore", 1)
    agent.transition(
        "001", "explore", "passed", revision=offered["stateRevision"], evidence=evidence
    )

    events = events_of(agent.repo)
    state = plan_state(agent.repo)
    assert [event["stateRevision"] for event in events] == [1, 2, 3, 4]
    assert [event["type"] for event in events] == [
        "plan.approved",
        "run.started",
        "stage.started",
        "stage.passed",
    ]
    assert len({event["eventId"] for event in events}) == 4
    last, transition = events[-1], state["lastTransition"]
    assert last["stateRevision"] == state["stateRevision"] == 4
    assert (last["transitionId"], last["type"], last["at"]) == (
        transition["id"],
        transition["type"],
        transition["at"],
    )
    assert (last["runId"], last["itemId"], last["data"]) == (
        transition["runId"],
        transition["itemId"],
        transition["data"],
    )


def test_verification_under_an_earlier_approval_is_stale(agent: SimulatedAgent) -> None:
    agent.advance_to("001", "archive")
    assert agent.pause().returncode == 0
    plan = agent.repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_bytes(
        plan.read_bytes().replace(
            b"- The demonstration works.\n",
            b"- The demonstration works.\n- A new criterion.\n",
            1,
        )
    )
    approved = agent.approve()
    assert approved.returncode == 0
    assert approved.json()["approval"]["amendedItems"] == []
    assert agent.start().returncode == 0

    result = agent.transition("001", "archive", "started", revision=_revision(agent))

    _unchanged(agent, result, "verification.stale", 3)
    assert "earlier approval" in result.stderr
    assert agent.next()["stage"] == "verify"
    assert agent.context("001")["initiative"]["criteria"] == [
        "The demonstration works.",
        "A new criterion.",
    ]


def test_started_takes_no_evidence(agent: SimulatedAgent) -> None:
    evidence = _evidence(agent, "001", "explore", 1)
    before = runtime_snapshot(agent.repo)

    result = agent.transition(
        "001", "explore", "started", revision=_revision(agent), evidence=evidence
    )

    _unchanged(agent, result, "transition.invalid", 2)
    assert runtime_snapshot(agent.repo) == before


# Apply rounds


def test_a_failed_verification_opens_a_new_apply_round(agent: SimulatedAgent) -> None:
    """Issue 1: Apply fails, Apply passes, Verify fails, two attempts allowed."""
    agent.script[("001", "apply", 1)] = "fail"
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "apply", 3)] = "fail"
    agent.script[("001", "apply", 4)] = "fail"
    agent.advance_to("001", "verify")
    agent.step()

    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"], item["applyRoundStart"]) == ("running", "apply", 3)
    offered = agent.next()
    assert (offered["stage"], offered["attempt"]) == ("apply", 3)

    agent.step()
    assert agent.next()["attempt"] == 4
    agent.step()

    blocked = agent.next()
    assert (blocked["disposition"], blocked["stage"], blocked["code"]) == (
        "blocked",
        "apply",
        "attempts.exhausted",
    )
    assert blocked["message"].startswith("`apply` used 2 of 2 attempts under the current approval")
    applies = [a["number"] for a in plan_state(agent.repo)["items"]["001"]["attempts"]]
    assert applies.count(5) == 0


def test_retry_and_interruption_stay_in_one_round(agent: SimulatedAgent) -> None:
    agent.script[("001", "apply", 1)] = "fail"
    agent.advance_to("001", "apply")
    agent.step()

    item = plan_state(agent.repo)["items"]["001"]
    assert item["applyRoundStart"] == 1
    assert agent.next()["attempt"] == 2


def test_exhausted_verify_budget_is_named_with_its_counts(agent: SimulatedAgent) -> None:
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"

    last = agent.drive()

    message = last.next["message"]
    assert message.startswith("`verify` used 2 of 2 attempts under the current approval")
    assert "[stage.failed] The verify stage failed." in message
    status = run_cli("status", "demo", "--json", cwd=agent.repo).json()
    assert status["blockers"][0]["message"] == message


def test_definition_is_recorded_at_the_first_attempt(agent: SimulatedAgent) -> None:
    assert plan_state(agent.repo)["items"]["001"]["definitionDigest"] is None

    agent.transition("001", "explore", "started", revision=_revision(agent))

    recorded = plan_state(agent.repo)["items"]["001"]["definitionDigest"]
    assert recorded is not None
    agent.drive()
    assert plan_state(agent.repo)["items"]["001"]["definitionDigest"] == recorded


# Adaptive repair at the transitions


def _agent_with(repo: Path, fake: FakeOpenSpec, **repair: Any) -> SimulatedAgent:
    """An agent whose run starts under the given adaptive repair settings."""
    configured = prepare(repo, fake, start=False)
    configure(repo, execution={"adaptive_repair": repair})
    commit_all(repo)
    started = configured.start()
    assert started.returncode == 0, started.stderr
    return configured


def _fail_verify_outside(agent: SimulatedAgent, path: str) -> dict[str, Any]:
    agent.outside_file = path
    agent.script[("001", "verify", 1)] = "fail-outside"
    agent.advance_to("001", "verify")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == 0, step.closed
    item = plan_state(agent.repo)["items"]["001"]
    assert isinstance(item, dict)
    return item


def test_flaky_test_of_an_earlier_item_returns_to_apply(agent: SimulatedAgent) -> None:
    item = _fail_verify_outside(agent, "tests/agent_evals/stub_agent.py")

    assert (item["status"], item["stage"]) == ("running", "apply")
    context = agent.context("001")
    assert context["failedVerification"].endswith("item-001-verify-1.json")


def test_outside_file_beyond_the_patterns_blocks(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _agent_with(initialized_repo, fake_openspec, paths=["tests/**"])
    item = _fail_verify_outside(agent, "src/app/signals.py")

    state = plan_state(agent.repo)
    assert (state["status"], item["status"], item["stage"]) == ("blocked", "blocked", "verify")
    assert item["blocker"]["code"] == "repair.outside_policy"
    assert "src/app/signals.py" in item["blocker"]["message"]
    assert item["attempts"][-1]["result"] == "failed"


def test_repair_limit_reached_blocks(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _agent_with(initialized_repo, fake_openspec, max_per_plan=1)
    agent.script[("002", "verify", 1)] = "fail-outside"
    agent.script[("002", "apply", 2)] = "repair"
    agent.script[("003", "verify", 1)] = "fail-outside"
    agent.advance_to("003", "verify")
    agent.step()

    item = plan_state(agent.repo)["items"]["003"]
    assert (item["status"], item["stage"]) == ("blocked", "verify")
    assert item["blocker"]["code"] == "repair.limit_reached"


def test_findings_of_the_item_consult_no_policy(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _agent_with(initialized_repo, fake_openspec, paths=[], max_per_plan=1)
    agent.script[("001", "verify", 1)] = "fail"
    agent.advance_to("001", "verify")
    agent.step()

    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "apply")


def test_apply_records_an_admitted_repair(agent: SimulatedAgent) -> None:
    _fail_verify_outside(agent, "tests/agent_evals/stub_agent.py")
    agent.script[("001", "apply", 2)] = "repair"

    step = agent.step()

    assert step.closed is not None
    assert step.closed.returncode == 0, step.closed.stderr
    item = plan_state(agent.repo)["items"]["001"]
    assert item["stage"] == "verify"
    assert item["attempts"][-1]["adaptiveRepair"] == ["tests/agent_evals/stub_agent.py"]
    event = events_of(agent.repo)[-1]
    assert event["type"] == "stage.passed"
    assert event["data"]["adaptiveRepair"] == ["tests/agent_evals/stub_agent.py"]
    assert (agent.repo / "tests/agent_evals/stub_agent.py").is_file()


def test_apply_reporting_a_file_outside_the_patterns_is_blocked(agent: SimulatedAgent) -> None:
    agent.repairs[("001", 1)] = ["src/app/signals.py"]
    agent.script[("001", "apply", 1)] = "repair"
    agent.advance_to("001", "apply")

    step = agent.step()

    assert step.closed is not None
    _unchanged(agent, step.closed, "repair.outside_policy", 3)
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("blocked", "apply")
    assert (item["attempts"][-1]["result"], item["attempts"][-1]["adaptiveRepair"]) == (
        "blocked",
        [],
    )
    # The worker wrote it; the command line changed nothing in the worktree.
    assert (agent.repo / "src/app/signals.py").read_text() == "# repaired by item 001\n"


def test_apply_without_repairs_counts_nothing(agent: SimulatedAgent) -> None:
    agent.advance_to("001", "verify")

    apply = [a for a in plan_state(agent.repo)["items"]["001"]["attempts"] if a["stage"] == "apply"]
    assert apply[-1]["adaptiveRepair"] == []
    assert "adaptiveRepair" not in events_of(agent.repo)[-1]["data"]

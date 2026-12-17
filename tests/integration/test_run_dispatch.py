"""``run next`` and ``run context``."""

from pathlib import Path

import pytest

from sinsekvo.execution.plan_access import Workspace
from sinsekvo.verification.fingerprint import compute_fingerprint
from tests.fixtures.agent import configure, plan_state, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import lock_path
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import ItemSpec, chained_items
from tests.fixtures.reconciling import set_checkbox
from tests.fixtures.runtime import runtime_snapshot

PLAN = "sinsekvo/plans/demo/plan.md"


def _plan(repo: Path) -> Path:
    return repo / PLAN


def _set_marker(repo: Path, change_id: str, checked: bool) -> None:
    plan = _plan(repo)
    old, new = (
        (b"- [ ] Complete", b"- [x] Complete")
        if checked
        else (
            b"- [x] Complete",
            b"- [ ] Complete",
        )
    )
    plan.write_bytes(
        plan.read_bytes().replace(
            old + b"\n- Change ID: " + change_id.encode(),
            new + b"\n- Change ID: " + change_id.encode(),
        )
    )


def test_next_stage_of_a_fresh_run(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False)
    before = runtime_snapshot(initialized_repo)
    lock = lock_path(initialized_repo).read_bytes()

    result = run_cli(
        "run", "next", "demo", "--run-id", agent.run_id, "--json", cwd=initialized_repo
    )

    assert result.returncode == 0
    document = result.json()
    assert {key: document[key] for key in document if key != "schemaVersion"} == {
        "planId": "demo",
        "disposition": "stage",
        "target": "item",
        "itemId": "001",
        "changeId": "sv-demo-001-step",
        "stage": "explore",
        "attempt": 1,
        "attemptOpen": False,
        "worker": "sinsekvo-openspec-explore",
        "model": "fable",
        "effort": "high",
        "code": None,
        "message": None,
        "completedAt": None,
        "archivePath": None,
        "drift": [],
        "stateRevision": 2,
    }
    assert runtime_snapshot(initialized_repo) == before
    assert lock_path(initialized_repo).read_bytes() == lock


def test_text_output(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    result = run_cli("run", "next", "demo", "--run-id", agent.run_id, cwd=initialized_repo)

    assert result.stdout == (
        "Next: item 001, stage explore, attempt 1: sinsekvo-openspec-explore (fable, high); "
        "state revision 2\n"
    )


def test_run_id_of_another_run(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec)

    result = run_cli("run", "next", "demo", "--run-id", "other", "--json", cwd=initialized_repo)

    assert result.returncode == 5
    assert result.json()["error"]["code"] == "lock.not_owner"


def test_approval_no_longer_matches(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    plan = _plan(initialized_repo)
    plan.write_bytes(plan.read_bytes().replace(b"Implement step 3.", b"Implement step three."))
    before = runtime_snapshot(initialized_repo)

    result = agent.cli("run", "next", "demo", "--run-id", agent.run_id, "--json")

    assert result.returncode == 6
    assert result.json()["error"]["code"] == "approval.digest_mismatch"
    assert runtime_snapshot(initialized_repo) == before
    assert lock_path(initialized_repo).exists()


def test_earlier_item_blocked(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "propose", 1)] = "block"

    agent.drive()
    document = agent.next()

    assert (document["disposition"], document["itemId"]) == ("blocked", "001")
    assert (document["stage"], document["code"]) == ("propose", "stage.blocked")
    assert all(step.next.get("itemId") != "002" for step in agent.history)


def test_item_in_progress(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    document = agent.open("002", "verify")

    assert (document["itemId"], document["stage"]) == ("002", "verify")
    assert (document["attempt"], document["attemptOpen"]) == (1, True)
    assert document["worker"] == "sinsekvo-verify"


def test_missing_checkmark(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("002", "explore")
    set_checkbox(initialized_repo, "001", checked=False)

    document = agent.next()

    assert (document["disposition"], document["code"]) == ("blocked", "plan.checkbox_missing")
    assert document["itemId"] == "001"
    assert "`001`" in document["message"]


def test_checkmark_without_completion_is_drift(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("002", "explore")
    _set_marker(initialized_repo, "sv-demo-002-step", checked=True)

    document = agent.next()

    assert (document["disposition"], document["itemId"], document["stage"]) == (
        "stage",
        "002",
        "explore",
    )
    assert document["drift"] == [{"itemId": "002", "code": "plan.checkbox_without_completion"}]


def test_final_stage_after_the_last_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))

    document = agent.advance_to(None, "verify")

    assert (document["target"], document["itemId"], document["changeId"]) == ("final", None, None)
    assert (document["worker"], document["model"], document["effort"]) == (
        "sinsekvo-verify",
        "fable",
        "high",
    )


def test_final_routing_is_independent_of_apply(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, verification={"model": "sonnet", "effort": "low"})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))

    document = agent.advance_to(None, "verify")

    assert (document["worker"], document["model"], document["effort"]) == (
        "sinsekvo-verify",
        "sonnet",
        "low",
    )
    apply = plan_state(initialized_repo)["items"]["001"]["attempts"][2]["provenance"]
    assert (apply["requestedModel"], apply["requestedEffort"]) == ("opus", "medium")


def test_completed_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))

    document = agent.drive().next

    assert document["disposition"] == "completed"
    assert document["completedAt"] == plan_state(initialized_repo)["completedAt"]


PROMPT = "Use\ttabs and keep trailing spaces." + "   " + "\n$HOME stays literal.\n- [ ] Complete\n"


def test_context_holds_the_exact_prompt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    items = [ItemSpec("001", "sv-demo-001-step", prompt=PROMPT, criteria=("A.", "B."))]
    prepare(initialized_repo, fake_openspec, items, in_process=False)
    data = _plan(initialized_repo).read_bytes()
    opening = data.index(b"```text\n") + len(b"```text\n")
    closing = data.index(b"\n```", opening) + 1
    before = runtime_snapshot(initialized_repo)

    result = run_cli("run", "context", "demo", "001", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert document["prompt"] == data[opening:closing].decode("utf-8") == PROMPT
    assert document["planPath"] == PLAN
    assert (document["itemId"], document["title"], document["changeId"]) == (
        "001",
        "An item",
        "sv-demo-001-step",
    )
    assert (document["stage"], document["attempt"]) == ("explore", 1)
    assert document["criteria"] == ["A.", "B."]
    assert document["dependsOn"] == []
    assert document["evidencePath"] == "sinsekvo/.runtime/demo/evidence/item-001-explore-1.json"
    assert document["fingerprint"] is None
    assert document["failedVerification"] is None
    assert document["reportPath"] is None
    assert runtime_snapshot(initialized_repo) == before


def test_text_context_prints_the_prompt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    items = [ItemSpec("001", "sv-demo-001-step", prompt=PROMPT)]
    prepare(initialized_repo, fake_openspec, items)

    result = run_cli("run", "context", "demo", "001", cwd=initialized_repo)

    assert result.stdout.endswith("Prompt:\n" + PROMPT)


def test_approved_initiative_context(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    directory = initialized_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "proposal.md").write_text("# Proposal\n")
    (directory / "exploration.md").write_text("# Exploration\n")
    agent = prepare(initialized_repo, fake_openspec)

    document = agent.context("001")

    initiative = document["initiative"]
    assert initiative == {
        "title": "Demo plan",
        "goal": "Deliver the demonstration.",
        "criteria": ["The demonstration works."],
        "revision": 1,
        "approvedDigest": plan_state(initialized_repo)["approval"]["digest"],
        "proposalPath": "sinsekvo/plans/demo/proposal.md",
    }
    assert "exploration" not in str(document)


def test_prior_outcomes(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("003", "explore")

    document = agent.context("003")

    state = plan_state(initialized_repo)
    assert document["priorOutcomes"] == [
        {
            "itemId": item_id,
            "title": f"Step {number}",
            "changeId": f"sv-demo-{item_id}-step",
            "archivePath": state["items"][item_id]["archivePath"],
            "verificationEvidence": f"sinsekvo/.runtime/demo/evidence/item-{item_id}-verify-1.json",
        }
        for number, item_id in ((1, "001"), (2, "002"))
    ]
    assert document["priorOutcomes"][0]["archivePath"].startswith("openspec/changes/archive/")
    assert document["dependsOn"] == ["002"]


def test_checks_as_argument_arrays(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    configure(
        initialized_repo,
        sync=False,
        verification={"item_checks": [["uv", "run", "pytest"]], "final_checks": [["make", "all"]]},
    )

    item = agent.context("001")
    final = agent.context(None)

    assert item["checks"] == [["uv", "run", "pytest"]]
    assert final["checks"] == [["make", "all"]]
    assert final["target"] == "final"
    assert final["prompt"] is None
    assert final["criteria"] == ["The demonstration works."]
    assert final["reportPath"] == "sinsekvo/plans/demo/report.md"
    assert final["evidencePath"] == "sinsekvo/.runtime/demo/evidence/final-verify-1.json"


@pytest.mark.parametrize("target", [("999",), ("001", "--final"), (), ("../x",)])
def test_unknown_or_ambiguous_target(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, target: tuple[str, ...]
) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    result = agent.cli("run", "context", "demo", *target, "--json")

    assert result.returncode == 2


def test_context_after_an_approved_byte_changed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    plan = _plan(initialized_repo)
    plan.write_bytes(plan.read_bytes().replace(b"Deliver the", b"Deliver  the"))
    before = runtime_snapshot(initialized_repo)

    result = agent.cli("run", "context", "demo", "001", "--json")

    assert result.returncode == 6
    assert runtime_snapshot(initialized_repo) == before


def test_fingerprint_for_the_verifier(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "verify")

    document = agent.context("001")

    workspace = Workspace.discover(initialized_repo)
    expected = compute_fingerprint(
        initialized_repo,
        workspace.openspec_dir,
        workspace.openspec_dir / "changes" / "sv-demo-001-step",
    )
    assert document["fingerprint"] == expected.model_dump(mode="json", by_alias=True)
    assert document["fingerprint"]["change"] is not None


def test_failed_verification_for_the_repair(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "verify", 1)] = "fail"
    agent.advance_to("001", "verify")
    agent.step()

    document = agent.context("001")

    assert document["stage"] == "apply"
    assert document["attempt"] == 2
    assert (
        document["failedVerification"] == "sinsekvo/.runtime/demo/evidence/item-001-verify-1.json"
    )


DEFAULT_PATTERNS = ["tests/**", "test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"]


def test_context_names_the_default_repair_policy(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "apply")
    before = runtime_snapshot(initialized_repo)

    context = agent.context("001")

    assert context["adaptiveRepair"] == {"paths": DEFAULT_PATTERNS, "remaining": 5, "recorded": []}
    assert context["amended"] is False
    assert runtime_snapshot(initialized_repo) == before


def test_context_lists_the_recorded_repair(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.outside_file = "tests/agent_evals/stub_agent.py"
    agent.script[("001", "verify", 1)] = "fail-outside"
    agent.script[("001", "apply", 2)] = "repair"
    agent.advance_to("001", "verify")
    agent.step()
    agent.step()
    assert agent.next()["stage"] == "verify"

    repair = agent.context("001")["adaptiveRepair"]

    assert repair["recorded"] == [{"attempt": 2, "files": ["tests/agent_evals/stub_agent.py"]}]
    assert repair["remaining"] == 4
    assert agent.context("002")["adaptiveRepair"]["recorded"] == []


def test_final_context_has_no_repair_policy(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.advance_to(None, "verify")

    context = agent.context(None)

    assert (context["adaptiveRepair"], context["amended"]) == (None, False)


def test_context_follows_the_configured_policy(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    configure(initialized_repo, execution={"adaptive_repair": {"paths": [], "max_per_plan": 2}})

    result = run_cli("run", "context", "demo", "001", "--json", cwd=initialized_repo)

    assert result.json()["adaptiveRepair"] == {"paths": [], "remaining": 2, "recorded": []}

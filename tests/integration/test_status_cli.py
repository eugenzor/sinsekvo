"""``sinsekvo status``: the read-only view of one plan."""

import shutil
from pathlib import Path
from typing import Any

from tests.fixtures.agent import SimulatedAgent, configure, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import digest_of, state_of, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plans import ItemSpec, chained_items, write_plan
from tests.fixtures.reconciling import complete_through, plan_file, set_checkbox
from tests.fixtures.snapshots import tree_snapshot

EXAMPLE_TITLES = ("Organization model", "Memberships", "Permissions", "Administration UI")


def _status(agent_or_repo: SimulatedAgent | Path, *flags: str) -> CliResult:
    if isinstance(agent_or_repo, SimulatedAgent):
        return agent_or_repo.cli("status", "demo", *flags)
    return run_cli("status", "demo", *flags, cwd=agent_or_repo)


def _json(agent_or_repo: SimulatedAgent | Path) -> dict[str, Any]:
    result = _status(agent_or_repo, "--json")
    assert result.returncode == 0, result.stderr
    return result.json()


def _example(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    items = [
        ItemSpec(
            item_id=spec.item_id,
            change_id=spec.change_id,
            depends_on=spec.depends_on,
            title=title,
            prompt=spec.prompt,
        )
        for spec, title in zip(chained_items(4), EXAMPLE_TITLES, strict=True)
    ]
    agent = prepare(repo, fake, items, title="Organization permissions")
    complete_through(agent, "002")
    agent.open("003", "apply")
    return agent


def test_plan_in_progress(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _example(initialized_repo, fake_openspec)

    document = _json(agent)

    for member in (
        "schemaVersion",
        "planId",
        "title",
        "planRevision",
        "approvedRevision",
        "progress",
        "persisted",
        "drift",
        "archivedChanges",
        "nextAction",
    ):
        assert member in document
    assert document["progress"] == {"completedItems": 2, "totalItems": 4}
    assert (document["planRevision"], document["approvedRevision"]) == (1, 1)
    archived = [change["path"] for change in document["archivedChanges"]]
    assert [Path(path).name.split("-", 3)[-1] for path in archived] == [
        "sv-demo-001-step",
        "sv-demo-002-step",
    ]
    persisted = {item["itemId"]: item for item in document["persisted"]["items"]}
    assert (persisted["003"]["status"], persisted["003"]["stage"]) == ("running", "apply")
    assert persisted["003"]["attempts"][-1]["result"] == "open"
    assert document["nextAction"]["message"] == (
        "finish the owned OpenSpec change and verify acceptance."
    )


def test_text_follows_the_specification_example(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _example(initialized_repo, fake_openspec)

    result = _status(initialized_repo)

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:2] == [
        "Organization permissions \N{EM DASH} revision 1",
        "Progress: 2/4 items archived",
    ]
    rows = [
        "001 Organization model       COMPLETED",
        "002 Memberships              COMPLETED",
        "003 Permissions              RUNNING / APPLY",
        "004 Administration UI        PENDING",
    ]
    start = lines.index(rows[0])
    assert lines[start : start + 4] == rows
    assert lines[start - 1] == ""
    assert lines[-1] == "Next action: finish the owned OpenSpec change and verify acceptance."
    assert "Drift (found in the repository, not recorded in the state):" not in lines


def test_terminal_without_unicode(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _example(initialized_repo, fake_openspec)

    result = run_cli("status", "demo", cwd=initialized_repo, env={"PYTHONIOENCODING": "ascii"})

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "Organization permissions - revision 1"


def test_never_approved_plan(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    document = _json(initialized_repo)

    assert document["approvedRevision"] is None
    assert [item["status"] for item in document["items"]] == ["pending"] * 3
    assert document["persisted"] is None
    assert document["nextAction"]["code"] == "approve"
    assert digest_of(initialized_repo) in document["nextAction"]["message"]


def test_unknown_plan(initialized_repo: Path) -> None:
    result = run_cli("status", "nothing", "--json", cwd=initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (2, "plan.not_found")


def test_status_during_a_run_is_read_only(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.advance_to("002", "archive")
    before = tree_snapshot(initialized_repo)

    text = _status(initialized_repo)
    again = _status(initialized_repo)
    structured = _status(initialized_repo, "--json")

    assert (text.returncode, structured.returncode) == (0, 0)
    assert text.stdout == again.stdout
    assert structured.json()["status"] == "running"
    assert tree_snapshot(initialized_repo) == before


def test_manually_checked_unfinished_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "002", checked=True)
    plan_before = plan_file(initialized_repo).read_bytes()

    document = _json(agent)

    persisted = {item["itemId"]: item for item in document["persisted"]["items"]}
    assert persisted["002"]["status"] == "pending"
    assert [(f["code"], f["itemId"]) for f in document["drift"]] == [
        ("plan.checkbox_without_completion", "002")
    ]
    assert document["progress"]["completedItems"] == 1
    assert plan_file(initialized_repo).read_bytes() == plan_before
    text = _status(agent).stdout
    assert "Drift (found in the repository, not recorded in the state):" in text


def test_manually_unchecked_completed_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    before = tree_snapshot(initialized_repo / "sinsekvo")

    document = _json(agent)

    persisted = {item["itemId"]: item for item in document["persisted"]["items"]}
    assert persisted["001"]["status"] == "completed"
    assert [(f["code"], f["action"]) for f in document["drift"]] == [
        ("plan.checkbox_missing", "repair")
    ]
    assert tree_snapshot(initialized_repo / "sinsekvo") == before


def test_run_with_a_live_owner_and_after_the_session_died(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert _json(agent)["status"] == "running"

    agent.end_session()
    document = _json(agent)

    assert (document["status"], document["persisted"]["status"]) == ("interrupted", "running")
    assert document["nextAction"]["code"] == "repair"
    assert "invoke Apply again" in document["nextAction"]["message"]


def test_archived_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()

    document = _json(agent)

    path = state_of(initialized_repo)["archive"]["path"]
    assert (document["status"], document["archivePath"]) == ("archived", path)
    assert f"Archive: {path}" in _status(agent).stdout


def test_blocked_item(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "fail"
    agent.script[("001", "apply", 2)] = "fail"
    agent.drive()

    document = _json(agent)

    assert [(b["itemId"], b["stage"], b["code"]) for b in document["blockers"]] == [
        ("001", "apply", "attempts.exhausted")
    ]
    assert document["nextAction"]["code"] == "attempts.exhausted"
    assert "001 at apply: [attempts.exhausted]" in _status(agent).stdout


def test_all_items_archived_final_pending(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    agent.advance_to(None, "verify")

    document = _json(agent)

    assert document["progress"] == {"completedItems": 2, "totalItems": 2}
    assert document["status"] != "completed"
    assert document["nextAction"]["code"] == "final"


def test_completed_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    assert agent.release().returncode == 0

    document = _json(agent)

    assert (document["status"], document["completedAt"]) == (
        "completed",
        state_of(initialized_repo)["completedAt"],
    )
    assert document["nextAction"]["message"] == "run `sinsekvo archive demo`."
    assert "Final verification" in _status(agent).stdout


def test_invalid_plan(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", invalid_plan("completion-after-paragraph.md"))

    document = _json(initialized_repo)

    assert document["status"] == "invalid"
    assert document["progress"] is None
    assert "plan.content.unexpected" in [d["code"] for d in document["diagnostics"]]
    assert all(d["line"] for d in document["diagnostics"])
    text = _status(initialized_repo).stdout
    assert "Status: INVALID" in text
    assert "plan.content.unexpected" in text


def test_exploration_draft(initialized_repo: Path) -> None:
    directory = initialized_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_text("# Exploring\n")

    document = _json(initialized_repo)

    assert (document["status"], document["items"]) == ("exploring", [])


def test_unreadable_state(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    state = initialized_repo / "sinsekvo" / ".runtime" / "demo" / "state.json"
    state.write_text("{")

    document = _json(initialized_repo)

    assert document["status"] == "unknown"
    assert [f["code"] for f in document["drift"]] == ["state.invalid"]
    assert state.read_text() == "{"
    shutil.rmtree(state.parent)


def test_repeated_status_of_a_completed_plan_has_no_effect(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-16: repeating status returns the same result and changes no file or time."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    before = tree_snapshot(initialized_repo)

    first = _status(initialized_repo, "--json")
    second = _status(initialized_repo, "--json")
    text = [_status(initialized_repo).stdout for _ in range(2)]

    assert (first.returncode, second.returncode) == (0, 0)
    assert first.stdout == second.stdout
    assert text[0] == text[1]
    document = first.json()
    assert (document["status"], document["progress"]) == (
        "completed",
        {"completedItems": 2, "totalItems": 2},
    )
    assert document["completedAt"] == state_of(initialized_repo)["completedAt"]
    assert tree_snapshot(initialized_repo) == before


def test_exhausted_verify_budget_names_both_remedies(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"
    agent.drive()

    action = _json(agent)["nextAction"]

    assert action["code"] == "attempts.exhausted"
    message = action["message"]
    assert "item 001 at verify" in message
    assert "`verify` used 2 of 2 attempts" in message
    assert "revise the plan and approve it again" in message
    assert "execution.max_attempts_per_stage" in message


def test_provenance_mismatch_names_only_the_plan_revision(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.script[("001", "apply", 1)] = "mismatch"
    agent.drive()

    message = _json(agent)["nextAction"]["message"]

    assert "revise the plan and approve it again" in message
    assert "max_attempts_per_stage" not in message


def test_plan_without_amendments_or_repairs(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")

    persisted = _json(agent)["persisted"]

    assert [(a["planRevision"], a["note"], a["amendedItems"]) for a in persisted["approvals"]] == [
        (1, None, [])
    ]
    assert persisted["adaptiveRepairs"] == {"used": 0, "limit": 5, "repairs": []}
    assert all(
        attempt["adaptiveRepair"] == []
        for item in persisted["items"]
        for attempt in item["attempts"]
    )
    text = _status(agent).stdout
    assert "Amendments:" not in text
    assert "Adaptive repairs" not in text


def test_never_approved_plan_has_no_approvals_or_repairs(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    document = _json(initialized_repo)

    # Without runtime state nothing is persisted: no approval and no repair.
    assert document["persisted"] is None
    text = _status(initialized_repo).stdout
    assert "Amendments:" not in text
    assert "Adaptive repairs" not in text


def test_amendment_and_repair_are_listed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.outside_file = "tests/agent_evals/stub_agent.py"
    agent.script[("001", "verify", 1)] = "fail-outside"
    agent.script[("001", "apply", 2)] = "repair"
    agent.advance_to("001", "archive")
    agent.advance_to("002", "apply")
    assert agent.release().returncode == 0
    note = "Repair the stub of item 001 inside item 002"
    assert agent.amend("002", "Also repair the stub.", note).returncode == 0

    document = _json(agent)

    persisted = document["persisted"]
    assert persisted["approvals"][-1]["planRevision"] == 2
    assert (persisted["approvals"][-1]["note"], persisted["approvals"][-1]["amendedItems"]) == (
        note,
        ["002"],
    )
    assert persisted["adaptiveRepairs"] == {
        "used": 1,
        "limit": 5,
        "repairs": [{"itemId": "001", "attempt": 2, "files": ["tests/agent_evals/stub_agent.py"]}],
    }
    lines = _status(agent).stdout.splitlines()
    assert f"  revision 2 amended 002: {note}" in lines
    assert "  001 apply #2: tests/agent_evals/stub_agent.py" in lines
    assert lines.index("Amendments:") < len(lines) - 1
    assert lines[-1].startswith("Next action:")

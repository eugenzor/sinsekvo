"""The Archive gate, item completion with its checkbox, and final acceptance."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.execution import completion
from sinsekvo.execution.plan_access import validate_with_state
from sinsekvo.plans.completion import write_marker, write_marker_and_stages
from sinsekvo.plans.models import PlanDocument
from sinsekvo.reporting.stage_table import StageTableError
from tests.fixtures.agent import FAILING_CHECK, SimulatedAgent, configure, plan_state, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import commit_all, events_of, lock_path
from tests.fixtures.evidence import evidence_document, write_evidence
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import ItemSpec, chained_items, stages_of, strip_stages
from tests.fixtures.repos import add_archive, add_change
from tests.fixtures.runtime import approve_as_version_1
from tests.fixtures.snapshots import content_snapshot

PLAN = "sinsekvo/plans/demo/plan.md"
CHANGES = "openspec/changes"


def _plan_bytes(repo: Path) -> bytes:
    return (repo / PLAN).read_bytes()


def _close_archive(agent: SimulatedAgent, item_id: str = "001") -> CliResult:
    offered = agent.next()
    document = evidence_document(
        plan_id="demo", item_id=item_id, stage="archive", attempt=offered["attempt"]
    )
    evidence = write_evidence(
        agent.repo, "demo", f"item-{item_id}-archive-{offered['attempt']}.json", document
    )
    return agent.transition(
        item_id, "archive", "passed", revision=offered["stateRevision"], evidence=evidence
    )


def _blocked(agent: SimulatedAgent, result: CliResult, code: str) -> None:
    assert result.returncode == 3, result.stdout + result.stderr
    assert result.json()["error"]["code"] == code
    item = plan_state(agent.repo)["items"]["001"]
    assert (item["status"], item["stage"], item["blocker"]["code"]) == ("blocked", "archive", code)
    assert plan_state(agent.repo)["status"] == "blocked"
    assert b"- [x]" not in _plan_bytes(agent.repo)


@pytest.fixture
def agent(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "archive")
    return agent


def test_change_still_active(agent: SimulatedAgent) -> None:
    _blocked(agent, _close_archive(agent), "gate.change_still_active")


def test_two_archives(agent: SimulatedAgent) -> None:
    agent._archive("sv-demo-001-step")
    add_archive(agent.repo, "2026-01-01-sv-demo-001-step")

    _blocked(agent, _close_archive(agent), "gate.archive_ambiguous")


def test_archive_missing(agent: SimulatedAgent) -> None:
    shutil.rmtree(agent.repo / CHANGES / "sv-demo-001-step")

    _blocked(agent, _close_archive(agent), "gate.archive_missing")


def test_unrelated_change_archived(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    add_change(initialized_repo, "sv-unrelated-change")
    agent.open("001", "archive")
    agent._archive("sv-demo-001-step")
    agent._archive("sv-unrelated-change")

    _blocked(agent, _close_archive(agent), "gate.unrelated_change_touched")


def test_unrelated_change_created(agent: SimulatedAgent) -> None:
    agent._archive("sv-demo-001-step")
    add_change(agent.repo, "sv-new-change")

    _blocked(agent, _close_archive(agent), "gate.unrelated_change_touched")


def test_spec_merge_missing(agent: SimulatedAgent) -> None:
    archive = agent.repo / CHANGES / "archive" / "2026-12-03-sv-demo-001-step"
    archive.parent.mkdir(parents=True, exist_ok=True)
    (agent.repo / CHANGES / "sv-demo-001-step").rename(archive)
    base = agent.repo / "openspec" / "specs" / "cap-001" / "spec.md"
    base.parent.mkdir(parents=True)
    base.write_text("# cap-001 Specification\n\n## Requirements\n\n### Requirement: Other\nX.\n")

    result = _close_archive(agent)

    _blocked(agent, result, "gate.specs_unconfirmed")
    assert "cap-001: requirement `Item 001 behavior`" in result.stderr


def test_archive_content_changed(agent: SimulatedAgent) -> None:
    agent._archive("sv-demo-001-step")
    (archive,) = (agent.repo / CHANGES / "archive").iterdir()
    (archive / "design.md").write_text("# Design\n\nRewritten after verification.\n")

    _blocked(agent, _close_archive(agent), "gate.archive_content_changed")


def test_unrelated_specification_edited(agent: SimulatedAgent) -> None:
    other = agent.repo / "openspec" / "specs" / "other" / "spec.md"
    other.parent.mkdir(parents=True)
    other.write_text("# other Specification\n")
    agent._archive("sv-demo-001-step")

    _blocked(agent, _close_archive(agent), "gate.inputs_changed")


def test_source_edited_during_archive(agent: SimulatedAgent) -> None:
    agent._archive("sv-demo-001-step")
    (agent.repo / "src" / "item_001.txt").write_text("edited during archive\n")

    result = _close_archive(agent)

    _blocked(agent, result, "gate.inputs_changed")
    assert "source" in result.stderr


def test_merge_of_the_verified_delta_completes(agent: SimulatedAgent) -> None:
    before = _plan_bytes(agent.repo)
    agent._archive("sv-demo-001-step")

    result = _close_archive(agent)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["status"], document["currentStage"]) == ("completed", "done")
    state = plan_state(agent.repo)
    item = state["items"]["001"]
    assert item["archivePath"].startswith("openspec/changes/archive/")
    assert item["archivePath"].endswith("-sv-demo-001-step")
    assert item["verification"]["attempt"] == 1
    assert item["definitionDigest"].startswith("sha256:")
    assert item["completedAt"] == state["lastTransition"]["at"]
    written = _plan_bytes(agent.repo)
    assert stages_of(written, "001") is not None
    after = strip_stages(written)
    differences = [index for index, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert len(differences) == 1
    assert after[differences[0] : differences[0] + 1] == b"x"
    intent = json.loads(
        (agent.repo / "sinsekvo/.runtime/demo/intents/item-001-complete.json").read_text()
    )
    assert intent["operation"] == "complete-item"
    assert intent["preOperation"]["archivePath"] == item["archivePath"]
    assert intent["preOperation"]["checked"] is False
    assert intent["preOperation"]["markerOffset"] == differences[0]
    assert events_of(agent.repo)[-1]["type"] == "item.completed"


def test_one_marker_byte_changes_for_the_middle_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """Under an approval of digest version 1 the marker byte is all that changes."""
    agent = prepare(initialized_repo, fake_openspec)
    approve_as_version_1(initialized_repo)
    agent.open("002", "archive")
    validation_before = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo).json()
    before = _plan_bytes(initialized_repo)
    agent._archive("sv-demo-002-step")

    assert _close_archive(agent, "002").returncode == 0

    after = _plan_bytes(initialized_repo)
    changed = [index for index, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert len(changed) == 1
    items = {item["id"]: item for item in validation_before["items"]}
    validation_after = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo).json()
    assert validation_after["digest"] == validation_before["digest"]
    assert validation_after["revision"] == validation_before["revision"]
    checked = {item["id"]: item["checked"] for item in validation_after["items"]}
    assert checked == {"001": True, "002": True, "003": False}
    assert items["003"]["checked"] is False


@pytest.mark.parametrize("version", [1, 2])
def test_plan_edited_concurrently(
    agent: SimulatedAgent, monkeypatch: pytest.MonkeyPatch, version: int
) -> None:
    """The marker write and the write with the section refuse a plan edited since validation."""
    if version == 1:
        approve_as_version_1(agent.repo)
    agent._archive("sv-demo-001-step")
    plan = agent.repo / PLAN

    def edit(document: PlanDocument) -> None:
        plan.write_bytes(plan.read_bytes() + b"\nA foreign edit.\n")

    def edit_then_write(document: PlanDocument, item_id: str, *, checked: bool) -> bool:
        edit(document)
        return write_marker(document, item_id, checked=checked)

    def edit_then_write_both(document: PlanDocument, item_id: str, section: bytes) -> bool:
        edit(document)
        return write_marker_and_stages(document, item_id, section)

    monkeypatch.setattr(completion, "write_marker", edit_then_write)
    monkeypatch.setattr(completion, "write_marker_and_stages", edit_then_write_both)

    result = _close_archive(agent)

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "plan.changed_on_disk"
    assert plan.read_bytes().endswith(b"\nA foreign edit.\n")
    assert b"- [x]" not in plan.read_bytes()
    assert b"#### Stages" not in plan.read_bytes()
    assert plan_state(agent.repo)["items"]["001"]["status"] == "completed"


def test_approval_mismatch_at_completion_invalidates(
    agent: SimulatedAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent._archive("sv-demo-001-step")
    plan = agent.repo / PLAN
    original = validate_with_state

    def edit_then_validate(*args: Any, **kwargs: Any) -> Any:
        plan.write_bytes(plan.read_bytes().replace(b"Implement step 3.", b"Step three."))
        return original(*args, **kwargs)

    monkeypatch.setattr(completion, "validate_with_state", edit_then_validate)

    result = _close_archive(agent)

    assert result.returncode == 6
    state = plan_state(agent.repo)
    assert state["items"]["001"]["status"] == "completed"
    assert (state["status"], state["approval"]) == ("proposed", None)
    assert b"- [x]" not in plan.read_bytes()
    assert not lock_path(agent.repo).exists()


def _complete_items(repo: Path, fake: FakeOpenSpec, count: int = 2) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(count))
    agent.advance_to(None, "verify")
    return agent


def test_plan_completed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _complete_items(initialized_repo, fake_openspec)

    final = agent.drive()

    assert final.next["disposition"] == "completed"
    state = plan_state(initialized_repo)
    assert state["status"] == "completed"
    assert state["final"]["status"] == "completed"
    metadata = json.loads((initialized_repo / "sinsekvo/plans/demo/metadata.json").read_text())
    assert metadata["completion"] == {
        "completedAt": state["completedAt"],
        "digest": state["approval"]["digest"],
        "digestVersion": 2,
        "report": "report.md",
    }
    assert metadata["createdAt"] == metadata["updatedAt"] == state["completedAt"]
    intent = json.loads(
        (initialized_repo / "sinsekvo/.runtime/demo/intents/final-complete.json").read_text()
    )
    assert intent["operation"] == "record-completion"
    assert intent["preOperation"]["report"] == "report.md"
    assert events_of(initialized_repo)[-1]["type"] == "plan.completed"
    assert lock_path(initialized_repo).exists()
    assert agent.release().returncode == 0
    assert plan_state(initialized_repo)["status"] == "completed"


def test_existing_metadata_keeps_its_creation(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1), start=False)
    assert agent.cli("plan", "record", "demo", "--activity", "proposal").returncode == 0
    created = json.loads((initialized_repo / "sinsekvo/plans/demo/metadata.json").read_text())
    assert agent.start().returncode == 0

    agent.drive()

    metadata = json.loads((initialized_repo / "sinsekvo/plans/demo/metadata.json").read_text())
    assert metadata["createdAt"] == created["createdAt"]
    assert metadata["proposalRevisions"] == created["proposalRevisions"]
    assert metadata["completion"]["completedAt"] == plan_state(initialized_repo)["completedAt"]


def test_missing_report(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _complete_items(initialized_repo, fake_openspec)
    agent.script[("final", "verify", 1)] = "claim"

    step = agent.step()

    assert step.closed is not None
    assert step.closed.returncode == 3
    assert step.closed.json()["error"]["code"] == "gate.report_missing"
    state = plan_state(initialized_repo)
    assert (state["status"], state["completedAt"]) == ("blocked", None)
    assert state["final"]["blocker"]["code"] == "gate.report_missing"


def test_plan_criterion_unmapped(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _complete_items(initialized_repo, fake_openspec)
    agent.script[("final", "verify", 1)] = "omit-criterion"

    step = agent.step()

    assert step.closed is not None
    assert step.closed.json()["error"]["code"] == "gate.criteria_unmapped"


def test_failed_final_verification_with_every_box_checked(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _complete_items(initialized_repo, fake_openspec)
    agent.script[("final", "verify", 1)] = "fail"

    agent.step()

    state = plan_state(initialized_repo)
    assert (state["status"], state["completedAt"]) == ("blocked", None)
    assert state["final"]["status"] == "blocked"
    assert _plan_bytes(initialized_repo).count(b"- [x] Complete") == 2
    assert not (initialized_repo / "sinsekvo/plans/demo/metadata.json").exists()
    offered = agent.next()
    assert (offered["disposition"], offered["target"], offered["stage"]) == (
        "blocked",
        "final",
        "verify",
    )


def test_corrective_item_after_failed_final_verification(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _complete_items(initialized_repo, fake_openspec)
    agent.script[("final", "verify", 1)] = "fail"
    agent.script[("final", "verify", 2)] = "fail"
    agent.step()
    assert agent.release().returncode == 0
    assert agent.start().returncode == 0
    agent.step()
    assert agent.release().returncode == 0
    assert agent.start().json()["error"]["code"] == "run.blocked"

    items = [
        *chained_items(2),
        ItemSpec("003", "sv-demo-003-fix", ("002",), title="Fix", prompt="Fix it.\n"),
    ]
    from tests.fixtures.engine import commit_all, write_demo_plan

    plan_bytes = _plan_bytes(initialized_repo)
    write_demo_plan(initialized_repo, items, revision=2)
    rewritten = (
        _plan_bytes(initialized_repo)
        .replace(
            b"- [ ] Complete\n- Change ID: sv-demo-001", b"- [x] Complete\n- Change ID: sv-demo-001"
        )
        .replace(
            b"- [ ] Complete\n- Change ID: sv-demo-002", b"- [x] Complete\n- Change ID: sv-demo-002"
        )
    )
    (initialized_repo / PLAN).write_bytes(rewritten)
    assert plan_bytes != rewritten
    commit_all(initialized_repo)
    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0

    offered = agent.next()
    assert (offered["itemId"], offered["stage"]) == ("003", "explore")
    assert b"- [ ] Complete\n- Change ID: sv-demo-003-fix" in _plan_bytes(initialized_repo)
    reached = agent.advance_to(None, "verify")
    assert reached["attempt"] == 3

    assert agent.drive().next["disposition"] == "completed"


def test_archive_gate_failure_after_the_archive_is_not_resumed(agent: SimulatedAgent) -> None:
    agent._archive("sv-demo-001-step")
    (agent.repo / "src" / "item_001.txt").write_text("edited during archive\n")
    _blocked(agent, _close_archive(agent), "gate.inputs_changed")
    assert agent.release().returncode == 0

    refused = agent.start()

    assert refused.returncode == 3
    assert refused.json()["error"]["code"] == "run.blocked"
    assert "[gate.inputs_changed]" in refused.stderr
    assert plan_state(agent.repo)["items"]["001"]["blocker"]["code"] == "gate.inputs_changed"


def test_failing_configured_final_check_keeps_the_plan_open(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-12: a configured final check exits nonzero; the plan is neither completed nor archived."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2), start=False)
    configure(initialized_repo, verification={"final_checks": [FAILING_CHECK]})
    commit_all(initialized_repo)
    assert agent.start().returncode == 0
    agent.advance_to(None, "verify")

    step = agent.step()

    assert step.closed is not None
    assert (step.closed.returncode, step.closed.json()["error"]["code"]) == (
        3,
        "gate.checks_failed",
    )
    state = plan_state(initialized_repo)
    assert (state["status"], state["completedAt"]) == ("blocked", None)
    assert (state["final"]["status"], state["final"]["blocker"]["code"]) == (
        "blocked",
        "gate.checks_failed",
    )
    assert _plan_bytes(initialized_repo).count(b"- [x] Complete") == 2
    assert not (initialized_repo / "sinsekvo/plans/demo/metadata.json").exists()
    assert agent.release().returncode == 0
    listed = run_cli("list", "--json", cwd=initialized_repo).json()["plans"]
    assert [(e["id"], e["completedItems"], e["totalItems"], e["completedAt"]) for e in listed] == [
        ("demo", 2, 2, None)
    ]
    row = run_cli("list", cwd=initialized_repo).stdout.splitlines()[1]
    assert "2/2 items" in row
    assert row.endswith("blocked")
    assert "Complete" not in row

    before = content_snapshot(initialized_repo / "sinsekvo")

    archived = run_cli("archive", "demo", "--json", cwd=initialized_repo)

    assert (archived.returncode, archived.json()["error"]["code"]) == (3, "archive.not_completed")
    assert content_snapshot(initialized_repo / "sinsekvo") == before
    assert list((initialized_repo / "sinsekvo/archive").iterdir()) == []


def test_checked_corrective_item_does_not_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-48: a corrective item whose box is already checked is not taken as completed."""
    agent = _complete_items(initialized_repo, fake_openspec)
    agent.script[("final", "verify", 1)] = "fail"
    agent.step()
    assert agent.release().returncode == 0
    from tests.fixtures.engine import write_demo_plan

    items = [*chained_items(2), ItemSpec("003", "sv-demo-003-fix", ("002",), title="Fix")]
    write_demo_plan(initialized_repo, items, revision=2)
    plan = initialized_repo / PLAN
    plan.write_bytes(plan.read_bytes().replace(b"- [ ] Complete", b"- [x] Complete"))
    commit_all(initialized_repo)
    assert agent.approve().returncode == 0
    before = content_snapshot(initialized_repo / "sinsekvo")

    refused = agent.start()

    assert (refused.returncode, refused.json()["error"]["code"]) == (
        3,
        "plan.checkbox_without_completion",
    )
    assert content_snapshot(initialized_repo / "sinsekvo") == before
    assert not lock_path(initialized_repo).exists()
    status = run_cli("status", "demo", "--json", cwd=initialized_repo).json()
    corrective = next(item for item in status["items"] if item["itemId"] == "003")
    assert (corrective["status"], corrective["classification"]) == ("pending", "pending")
    assert status["completedAt"] is None
    (entry,) = run_cli("list", "--json", cwd=initialized_repo).json()["plans"]
    assert (entry["completedItems"], entry["totalItems"]) == (2, 3)

    plan.write_bytes(
        plan.read_bytes().replace(
            b"- [x] Complete\n- Change ID: sv-demo-003-fix",
            b"- [ ] Complete\n- Change ID: sv-demo-003-fix",
        )
    )
    assert agent.start().returncode == 0
    offered = agent.next()
    assert (offered["itemId"], offered["stage"]) == ("003", "explore")


def _one_byte_completion(agent: SimulatedAgent, item_id: str = "001") -> None:
    """The item completes, and its marker is the only byte of ``plan.md`` that changes."""
    before = _plan_bytes(agent.repo)
    agent._archive(f"sv-demo-{item_id}-step")

    result = _close_archive(agent, item_id)

    assert result.returncode == 0, result.stdout + result.stderr
    after = _plan_bytes(agent.repo)
    assert len(after) == len(before)
    changed = [index for index, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert len(changed) == 1
    assert after[changed[0] : changed[0] + 1] == b"x"
    assert plan_state(agent.repo)["items"][item_id]["status"] == "completed"
    assert events_of(agent.repo)[-1]["type"] == "item.completed"


def test_stages_section_written_with_the_marker(agent: SimulatedAgent) -> None:
    before = _plan_bytes(agent.repo)
    agent._archive("sv-demo-001-step")

    assert _close_archive(agent).returncode == 0

    after = _plan_bytes(agent.repo)
    section = stages_of(after, "001")
    assert section is not None
    assert section.startswith(b"\n#### Stages\n\n| Action ")
    for stage in (b"| explore ", b"| propose ", b"| apply ", b"| verify ", b"| archive "):
        assert stage in section
    stripped = strip_stages(after)
    changed = [index for index, (a, b) in enumerate(zip(before, stripped, strict=True)) if a != b]
    assert len(changed) == 1
    validation = run_cli("plan", "validate", "demo", "--json", cwd=agent.repo).json()
    assert validation["valid"] is True
    assert validation["digest"]["value"] == plan_state(agent.repo)["approval"]["digest"]


def test_version_1_approval_sets_only_the_marker(agent: SimulatedAgent) -> None:
    approve_as_version_1(agent.repo)

    _one_byte_completion(agent)


def test_item_without_final_line_ending_sets_only_the_marker(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1), final_newline=False)
    assert not _plan_bytes(initialized_repo).endswith(b"\n")
    agent.open("001", "archive")

    _one_byte_completion(agent)


def test_unrenderable_section_sets_only_the_marker(
    agent: SimulatedAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> bytes:
        raise StageTableError("no attempts to render")

    monkeypatch.setattr(completion, "stages_section", fail)

    _one_byte_completion(agent)

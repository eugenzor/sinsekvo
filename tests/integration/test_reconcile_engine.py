"""The reconciliation engine on real plans driven by the simulated agent."""

import json
import os
import shutil
from pathlib import Path

import pytest

from sinsekvo.reconcile.engine import ItemReport, Report
from tests.fixtures.agent import configure, prepare
from tests.fixtures.engine import lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.reconciling import (
    archive_dirs,
    change_dir,
    codes,
    complete_through,
    copy_archive,
    interrupt_after,
    plan_file,
    reconciled,
    set_checkbox,
)
from tests.fixtures.snapshots import tree_snapshot

CHANGE_1 = "sv-demo-001-step"
CHANGE_2 = "sv-demo-002-step"


def _item(report: Report, item_id: str) -> ItemReport:
    return next(item for item in report.items if item.item_id == item_id)


# Read-only


def test_nothing_is_written(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    set_checkbox(initialized_repo, "002", checked=True)
    before = tree_snapshot(initialized_repo)
    lock_before = lock_path(initialized_repo).read_bytes()

    report = reconciled(initialized_repo)

    assert codes(report) == ["plan.checkbox_missing", "plan.checkbox_without_completion"]
    assert tree_snapshot(initialized_repo) == before
    assert lock_path(initialized_repo).read_bytes() == lock_before


def test_works_without_the_openspec_executable(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    shutil.rmtree(archive_dirs(initialized_repo, CHANGE_1)[0])
    monkeypatch.setenv("PATH", os.defpath.replace(str(fake_openspec.bin_dir), ""))
    invocations = len(fake_openspec.invocations())

    report = reconciled(initialized_repo)

    assert codes(report) == ["item.completion_contradicted"]
    assert len(fake_openspec.invocations()) == invocations


# Consistent plans and work in progress


def test_consistent_plan_has_no_findings(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert report.status == "running"
    assert (report.verified, report.total) == (1, 3)
    assert _item(report, "001").classification == "completed"


def test_version_1_evidence_is_read_like_before(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """Evidence an earlier release wrote still proves a completed and a verified item."""
    agent = prepare(initialized_repo, fake_openspec)
    agent.evidence_version = 1
    complete_through(agent, "001")
    agent.advance_to("002", "archive")
    evidence = initialized_repo / "sinsekvo/.runtime/demo/evidence/item-002-verify-1.json"
    assert json.loads(evidence.read_text())["schemaVersion"] == 1

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert _item(report, "001").classification == "completed"


def test_action_per_finding(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.advance_to("002", "verify")
    set_checkbox(initialized_repo, "001", checked=False)
    archive = initialized_repo / "openspec" / "changes" / "archive" / f"2026-12-01-{CHANGE_2}"
    shutil.copytree(change_dir(initialized_repo, CHANGE_2), archive)

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [
        ("plan.checkbox_missing", "repair"),
        ("item.active_and_archived", "resolve"),
    ]
    both = report.findings[1]
    assert f"openspec/changes/{CHANGE_2}" in both.message
    assert f"openspec/changes/archive/2026-12-01-{CHANGE_2}" in both.message


def test_proposal_not_started(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert [item.classification for item in report.items] == ["pending"] * 3
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_plan_owned_active_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    tasks = change_dir(initialized_repo, CHANGE_1) / "tasks.md"
    tasks.write_text(tasks.read_text() + "- [x] 1.2 Partly done\n")

    report = reconciled(initialized_repo)
    item = _item(report, "001")

    assert report.findings == ()
    assert (item.classification, item.stage, item.change_id) == (
        "in_progress",
        "apply",
        CHANGE_1,
    )
    assert item.record is not None
    assert item.record.attempts[-1].result == "open"


def test_change_not_created_before_the_interruption(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "propose")

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert _item(report, "001").classification == "pending"


# Archive matching


def test_archive_before_the_checkpoint(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")

    report = reconciled(initialized_repo)
    found = [f for f in report.findings if f.item_id == "001"]

    assert [(f.code, f.action) for f in found] == [("item.archived_unrecorded", "repair")]
    archive = archive_dirs(initialized_repo, CHANGE_1)[0]
    assert found[0].details["archivePath"] == archive.relative_to(initialized_repo).as_posix()
    assert set(codes(report)) == {"lock.abandoned", "run.interrupted", "item.archived_unrecorded"}


@pytest.mark.parametrize("name", [f"2026-12-05-{CHANGE_1}-old", CHANGE_1])
def test_directory_with_a_similar_name(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, name: str
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "archive")
    shutil.move(
        change_dir(initialized_repo, CHANGE_1),
        initialized_repo / "openspec" / "changes" / "archive" / name,
    )

    report = reconciled(initialized_repo)

    assert codes(report, "001") == ["item.change_missing"]


def test_archived_content_differs(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    archive = archive_dirs(initialized_repo, CHANGE_1)[0]
    (archive / "design.md").write_text("# Edited after the archive\n")

    report = reconciled(initialized_repo)
    found = [f for f in report.findings if f.item_id == "001"]

    assert [(f.code, f.action) for f in found] == [("item.archive_unverified", "resolve")]
    assert "gate.archive_content_changed" in found[0].message


def test_spec_updates_not_confirmed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    interrupt_after(agent, "001", "archive")
    spec = initialized_repo / "openspec" / "specs" / "cap-001" / "spec.md"
    spec.write_text("# cap-001\n\n## Requirements\n")

    report = reconciled(initialized_repo)
    found = [f for f in report.findings if f.item_id == "001"]

    assert [f.code for f in found] == ["item.archive_unverified"]
    assert "cap-001" in found[0].message
    assert "Item 001 behavior" in found[0].message


@pytest.mark.parametrize("stage", ["apply", "verify", "archive"])
def test_archive_without_intent_or_verification(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, stage: str
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    if stage == "archive":
        agent.advance_to("001", "archive")
    else:
        agent.open("001", stage)
    result = agent.openspec("archive", CHANGE_1, "--yes")
    assert result.returncode == 0, result.stderr

    report = reconciled(initialized_repo)

    assert codes(report, "001") == ["item.archive_unverified"]


def test_both_copies_block(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    shutil.copytree(
        change_dir(initialized_repo, CHANGE_1),
        initialized_repo / "openspec" / "changes" / "archive" / f"2026-12-01-{CHANGE_1}",
    )

    assert codes(reconciled(initialized_repo), "001") == ["item.active_and_archived"]


def test_change_deleted_after_creation(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "verify")
    shutil.rmtree(change_dir(initialized_repo, CHANGE_1))

    report = reconciled(initialized_repo)

    assert codes(report, "001") == ["item.change_missing"]
    assert CHANGE_1 in report.findings[0].message


def test_two_archives_of_one_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    copy_archive(initialized_repo, CHANGE_1, f"2026-12-04-{CHANGE_1}")

    report = reconciled(initialized_repo)

    assert codes(report, "001") == ["item.archive_ambiguous"]
    assert f"2026-12-04-{CHANGE_1}" in report.findings[0].message
    assert report.verified == 0


# Approval and checkboxes


def test_prompt_edited_after_approval(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    path = plan_file(initialized_repo)
    path.write_bytes(path.read_bytes().replace(b"Implement step 2.", b"Implement step two.", 1))

    report = reconciled(initialized_repo)

    assert codes(report) == ["approval.digest_mismatch"]
    finding = report.findings[0]
    assert finding.action == "review"
    assert finding.details["approvedDigest"] != finding.details["currentDigest"]
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_checkbox_only_edit_changes_no_approval(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "003", checked=True)

    report = reconciled(initialized_repo)

    assert report.approval == "matches"
    assert codes(report) == ["plan.checkbox_without_completion"]
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_unchecked_completed_item(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)

    report = reconciled(initialized_repo)

    assert [(f.code, f.action, f.item_id) for f in report.findings] == [
        ("plan.checkbox_missing", "repair", "001")
    ]
    assert report.verified == 0


def test_manually_checked_unfinished_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "002", checked=True)

    report = reconciled(initialized_repo)

    assert [(f.code, f.item_id) for f in report.findings] == [
        ("plan.checkbox_without_completion", "002")
    ]
    assert _item(report, "002").classification == "pending"


# Missing and invalid state


def test_state_removed_with_complete_evidence(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    (initialized_repo / "sinsekvo" / ".runtime" / "demo" / "state.json").unlink()

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings if f.code == "state.missing"] == [
        ("state.missing", "repair")
    ]
    assert report.status == "unknown"


def test_checked_boxes_without_runtime_records(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime" / "demo")
    set_checkbox(initialized_repo, "001", checked=True)

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [("state.missing", "resolve")]
    assert report.verified == 0


def test_never_approved(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime" / "demo")

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert (report.status, report.approval) == ("proposed", "none")


def test_unreadable_state(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    (initialized_repo / "sinsekvo" / ".runtime" / "demo" / "state.json").write_text("{")

    report = reconciled(initialized_repo)

    assert "state.invalid" in codes(report)
    assert report.status == "unknown"
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


# Stale verification and contradicted completion


def test_source_edited_after_verification(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "archive")
    (initialized_repo / "src" / "item_001.txt").write_text("edited after verification\n")

    report = reconciled(initialized_repo)

    assert codes(report) == ["verification.stale"]
    assert report.findings[0].action == "repair"
    assert "source changed" in report.findings[0].message


def test_archive_of_a_completed_item_removed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    archive = archive_dirs(initialized_repo, CHANGE_1)[0]
    shutil.rmtree(archive)

    report = reconciled(initialized_repo)

    assert [(f.code, f.item_id, f.action) for f in report.findings] == [
        ("item.completion_contradicted", "001", "resolve")
    ]
    assert archive.relative_to(initialized_repo).as_posix() in report.findings[0].message


# Events, runs, locks and provenance


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def test_event_of_the_last_transition_missing(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    events = _runtime(initialized_repo) / "events.jsonl"
    events.write_bytes(b"".join(events.read_bytes().splitlines(keepends=True)[:-1]))

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [("events.missing", "repair")]
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_event_log_ahead_of_the_state(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    events = _runtime(initialized_repo) / "events.jsonl"
    last = events.read_bytes().splitlines(keepends=True)[-1]
    events.write_bytes(
        events.read_bytes() + last.replace(b'"stateRevision":2', b'"stateRevision":3')
    )

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [("events.inconsistent", "resolve")]
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_interrupted_run_without_a_lock(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    lock_path(initialized_repo).unlink()

    report = reconciled(initialized_repo)

    assert codes(report) == ["run.interrupted"]
    assert report.findings[0].details["runId"] == state_of(initialized_repo)["run"]["runId"]
    assert report.status == "interrupted"
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_lock_of_a_dead_owner(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.end_session()

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [
        ("lock.abandoned", "repair"),
        ("run.interrupted", "repair"),
    ]
    assert report.status == "interrupted"


def test_lock_without_an_owner_process(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    document = json.loads(lock_path(initialized_repo).read_text())
    document["owner"]["pid"] = None
    lock_path(initialized_repo).write_text(json.dumps(document))

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [
        ("lock.ownership_ambiguous", "confirm")
    ]
    finding = report.findings[0]
    assert document["lockId"] in (finding.remediation or "")
    assert finding.details["option"] == "--take-over-lock"
    assert report.status == "running"
    # The run's owner, the agent's session, lived throughout.
    assert agent.session_alive


def test_routing_changed_since_the_previous_run(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    configure(initialized_repo, verification={"model": "opus"})

    report = reconciled(initialized_repo)

    assert codes(report) == ["provenance.changed"]
    finding = report.findings[0]
    assert finding.action == "confirm"
    assert (
        "verify: sinsekvo-verify (fable, high) -> sinsekvo-verify (opus, high)" in finding.message
    )
    assert finding.details["provenanceDigest"] in (finding.remediation or "")


# Completion records and verified completion


def _complete_plan(repo: Path, fake: FakeOpenSpec, items: int = 1) -> None:
    agent = prepare(repo, fake, chained_items(items))
    last = agent.drive()
    assert last.next["disposition"] == "completed", last


def _metadata(repo: Path) -> Path:
    return repo / "sinsekvo" / "plans" / "demo" / "metadata.json"


def test_completed_plan_is_confirmed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _complete_plan(initialized_repo, fake_openspec)

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert report.completion_confirmed
    assert report.completed_at == state_of(initialized_repo)["completedAt"]


def test_completion_record_missing(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _complete_plan(initialized_repo, fake_openspec)
    _metadata(initialized_repo).unlink()

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [
        ("metadata.completion_missing", "repair")
    ]
    assert not report.completion_confirmed


def test_completion_record_contradicts_the_state(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _complete_plan(initialized_repo, fake_openspec)
    document = json.loads(_metadata(initialized_repo).read_text())
    document["completion"]["completedAt"] = "2020-01-01T00:00:00Z"
    _metadata(initialized_repo).write_text(json.dumps(document))

    report = reconciled(initialized_repo)

    assert [(f.code, f.action) for f in report.findings] == [
        ("metadata.completion_mismatch", "resolve")
    ]


def test_unverified_checkmark_is_not_counted(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(4))
    complete_through(agent, "002")
    set_checkbox(initialized_repo, "003", checked=True)

    report = reconciled(initialized_repo)

    assert (report.verified, report.total) == (2, 4)


def test_all_boxes_checked_final_verification_failed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"max_attempts_per_stage": 1})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("final", "verify", 1)] = "fail"
    agent.drive()

    report = reconciled(initialized_repo)

    assert state_of(initialized_repo)["final"]["status"] == "blocked"
    assert report.verified == 1
    assert not report.completion_confirmed
    assert report.status == "blocked"


def test_new_clone_of_a_completed_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _complete_plan(initialized_repo, fake_openspec, items=2)
    completed_at = state_of(initialized_repo)["completedAt"]
    shutil.rmtree(_runtime(initialized_repo))
    lock_path(initialized_repo).unlink(missing_ok=True)

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert report.completion_confirmed
    assert (report.status, report.completed_at, report.verified) == ("completed", completed_at, 2)


def test_light_depth_counts_without_reading_evidence(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    evidence = _runtime(initialized_repo) / "evidence"
    for path in evidence.iterdir():
        path.write_text("{}")

    assert reconciled(initialized_repo, "light").verified == 1
    assert codes(reconciled(initialized_repo)) == ["item.completion_contradicted"]


def test_empty_runtime_directory_is_no_trace(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    runtime = _runtime(initialized_repo)
    shutil.rmtree(runtime)
    for name in ("evidence", "intents"):
        (runtime / name).mkdir(parents=True)
    (runtime / "state.mutex").touch()

    report = reconciled(initialized_repo)

    assert report.findings == ()
    assert report.status == "proposed"

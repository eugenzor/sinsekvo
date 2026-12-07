"""The ``sinsekvo plan record`` command.

Recording takes the repository lock, so every test runs in a repository
prepared by ``sinsekvo init``.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.core.clock import parse_timestamp, utc_now
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.persistence.lock import acquire, new_run_credentials
from tests.fixtures.agent import prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import invalid_plan, valid_plan
from tests.fixtures.plans import chained_items, render_plan, write_plan
from tests.fixtures.repos import add_change, snapshot_tree

VALID = valid_plan("minimal.md")
METADATA = "sinsekvo/plans/demo/metadata.json"


def _record(repo: Path, *arguments: str) -> CliResult:
    return run_cli("plan", "record", *arguments, cwd=repo)


def _digest(repo: Path) -> dict[str, Any]:
    document = run_cli("plan", "validate", "demo", "--json", cwd=repo).json()
    digest = document["digest"]
    assert isinstance(digest, dict)
    return digest


def _stored(repo: Path) -> dict[str, Any]:
    document = json.loads((repo / METADATA).read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _changed_paths(before: dict[str, bytes | str], after: dict[str, bytes | str]) -> list[str]:
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def test_proposal_as_json(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", VALID)
    digest = _digest(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")
    document = result.json()

    assert result.returncode == 0
    assert result.stderr == ""
    assert set(document) == {"schemaVersion", "planId", "activity", "changed", "path", "metadata"}
    assert (document["schemaVersion"], document["planId"], document["activity"]) == (
        1,
        "demo",
        "proposal",
    )
    assert document["changed"] is True
    assert document["path"] == METADATA
    metadata = document["metadata"]
    assert metadata == _stored(initialized_repo)
    assert metadata["schemaVersion"] == 1
    assert metadata["planId"] == "demo"
    assert metadata["createdAt"] == metadata["updatedAt"]
    assert metadata["createdAt"].endswith("Z")
    assert parse_timestamp(metadata["createdAt"]).tzinfo is not None
    assert metadata["exploration"] is None
    assert metadata["completion"] is None
    assert metadata["proposalRevisions"] == [
        {
            "revision": 1,
            "digest": digest["value"],
            "digestVersion": digest["version"],
            "recordedAt": metadata["createdAt"],
        }
    ]


def test_text_output_states_activity_plan_and_outcome(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")

    first = _record(initialized_repo, "demo", "--activity", "exploration")
    second = _record(initialized_repo, "demo", "--activity", "exploration")

    assert first.returncode == 0
    assert first.stdout == f"Recorded exploration activity for plan demo in {METADATA}\n"
    assert second.returncode == 0
    assert second.stdout == (
        f"Exploration activity for plan demo is already up to date in {METADATA}\n"
    )
    assert first.stderr == second.stderr == ""


def test_exploration_only_draft(initialized_repo: Path) -> None:
    directory = initialized_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_bytes(b"Notes.\n")

    result = _record(initialized_repo, "demo", "--activity", "exploration", "--json")
    metadata = result.json()["metadata"]

    assert result.returncode == 0
    assert metadata["exploration"]["digest"] == sha256_digest(b"Notes.\n")
    assert metadata["exploration"]["recordedAt"] == metadata["createdAt"]
    assert metadata["proposalRevisions"] == []


def test_repetition_reports_no_change_and_leaves_the_file_byte_identical(
    initialized_repo: Path,
) -> None:
    write_plan(initialized_repo, "demo", VALID)
    first = _record(initialized_repo, "demo", "--activity", "proposal", "--json")
    path = initialized_repo / METADATA
    before = (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino)

    second = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert second.returncode == 0
    assert second.json()["changed"] is False
    assert second.json()["metadata"] == first.json()["metadata"]
    assert (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino) == before


def test_later_record_keeps_created_at(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    first = _record(initialized_repo, "demo", "--activity", "exploration", "--json").json()
    stored = _stored(initialized_repo)
    stored["createdAt"] = stored["updatedAt"] = "2026-01-01T00:00:00Z"
    stored["exploration"]["recordedAt"] = "2026-01-01T00:00:00Z"
    (initialized_repo / METADATA).write_text(json.dumps(stored))

    second = _record(initialized_repo, "demo", "--activity", "proposal", "--json").json()

    assert first["changed"] is True
    assert second["changed"] is True
    assert second["metadata"]["createdAt"] == "2026-01-01T00:00:00Z"
    assert second["metadata"]["updatedAt"] > "2026-01-01T00:00:00Z"
    assert second["metadata"]["exploration"] == stored["exploration"]
    assert len(second["metadata"]["proposalRevisions"]) == 1


def test_metadata_is_the_only_file_created_or_changed(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    (directory / "proposal.md").write_text("Why.\n")
    write_plan(
        initialized_repo, "other", render_plan("other", chained_items(1, "other"), revision=0)
    )
    initial = snapshot_tree(initialized_repo)

    _record(initialized_repo, "demo", "--activity", "exploration")
    created = snapshot_tree(initialized_repo)
    _record(initialized_repo, "demo", "--activity", "proposal")
    updated = snapshot_tree(initialized_repo)

    assert _changed_paths(initial, created) == [METADATA]
    assert _changed_paths(created, updated) == [METADATA]


def test_recording_does_not_change_the_digest_or_validity(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    before = _digest(initialized_repo)

    _record(initialized_repo, "demo", "--activity", "exploration")
    _record(initialized_repo, "demo", "--activity", "proposal")
    after = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo)

    assert after.returncode == 0
    assert after.json()["digest"] == before
    assert after.json()["diagnostics"] == []
    assert _stored(initialized_repo)["proposalRevisions"][0]["digest"] == before["value"]


@pytest.mark.parametrize(
    "arguments",
    [
        ("demo",),
        ("demo", "--activity", "completion"),
        ("demo", "--activity", ""),
        ("--activity", "proposal"),
        ("../demo", "--activity", "proposal"),
        ("Demo", "--activity", "proposal"),
        ("", "--activity", "proposal"),
        ("missing", "--activity", "proposal"),
        ("missing", "--activity", "exploration"),
    ],
    ids=[
        "activity-omitted",
        "activity-unknown",
        "activity-empty",
        "plan-omitted",
        "plan-traversal",
        "plan-uppercase",
        "plan-empty",
        "plan-missing-proposal",
        "plan-missing-exploration",
    ],
)
def test_bad_arguments_exit_with_two_and_write_nothing(
    initialized_repo: Path, arguments: tuple[str, ...]
) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, *arguments)

    assert result.returncode == 2
    assert result.stdout == ""
    assert snapshot_tree(initialized_repo) == before


def test_missing_plan_directory_reports_plan_not_found(initialized_repo: Path) -> None:
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "missing", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.not_found"
    assert not (initialized_repo / "sinsekvo" / "plans" / "missing").exists()
    assert snapshot_tree(initialized_repo) == before


def test_missing_exploration_document(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", VALID)
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "exploration", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.exploration_missing"
    assert snapshot_tree(initialized_repo) == before


def test_invalid_plan_lists_the_diagnostics_on_stderr_and_writes_nothing(
    initialized_repo: Path,
) -> None:
    write_plan(initialized_repo, "demo", invalid_plan("completion-after-paragraph.md"))
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.invalid"
    stderr = result.stderr.splitlines()
    assert stderr[0].startswith("error: [plan.content.unexpected] sinsekvo/plans/demo/plan.md:19: ")
    assert stderr[1].startswith(
        "error: [plan.item.completion_position] sinsekvo/plans/demo/plan.md:21: "
    )
    assert stderr[2] == "error: plan `demo` is invalid: 2 error(s)"
    assert snapshot_tree(initialized_repo) == before


def test_lowered_revision_is_rejected(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID.replace(b"Revision: 1", b"Revision: 3"))
    _record(initialized_repo, "demo", "--activity", "proposal")
    (directory / "plan.md").write_bytes(VALID.replace(b"Revision: 1", b"Revision: 2"))
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "metadata.revision_regressed"
    assert snapshot_tree(initialized_repo) == before


def test_activity_after_completion_is_blocked(initialized_repo: Path) -> None:
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    _record(initialized_repo, "demo", "--activity", "proposal")
    stored = _stored(initialized_repo)
    stored["completion"] = {
        "completedAt": stored["updatedAt"],
        "digest": stored["proposalRevisions"][0]["digest"],
        "digestVersion": 1,
        "report": "report.md",
    }
    (initialized_repo / METADATA).write_text(json.dumps(stored))
    (directory / "proposal.md").write_text("A late proposal.\n")
    before = snapshot_tree(initialized_repo)

    for activity in ("exploration", "proposal"):
        result = _record(initialized_repo, "demo", "--activity", activity, "--json")

        assert result.returncode == 3
        assert result.json()["error"]["code"] == "metadata.completed"

    assert snapshot_tree(initialized_repo) == before


def test_malformed_metadata_is_rejected_and_kept(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", VALID)
    (initialized_repo / METADATA).write_text('{"schemaVersion": 1, "planId": "demo"}')
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "metadata.invalid"
    assert "createdAt" in result.json()["error"]["message"]
    assert snapshot_tree(initialized_repo) == before


def test_metadata_linked_outside_the_plan_directory(initialized_repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("untouched")
    directory = write_plan(initialized_repo, "demo", VALID)
    (directory / "metadata.json").symlink_to(outside)
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.companion.escapes"
    assert outside.read_text() == "untouched"
    assert snapshot_tree(initialized_repo) == before


LOCK = "sinsekvo/.runtime/repository.lock"


def _hold_run_lock(repo: Path) -> bytes:
    acquire(
        ProjectLayout(repo),
        kind="run",
        plan_id="other",
        command="run start",
        at=utc_now(),
        run_id="run-1",
        token=new_run_credentials().token,
    )
    return (repo / LOCK).read_bytes()


def test_lock_held_by_a_run_exits_with_five(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", VALID)
    lock = _hold_run_lock(initialized_repo)
    before = snapshot_tree(initialized_repo)

    result = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 5
    assert result.json()["error"]["code"] == "lock.held"
    assert "run run-1 of plan `other`" in result.stderr
    assert not (initialized_repo / METADATA).exists()
    assert (initialized_repo / LOCK).read_bytes() == lock
    assert snapshot_tree(initialized_repo) == before


def test_repository_without_runtime_directory_exits_with_four(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "project.not_initialized"
    assert "sinsekvo init" in result.stderr
    assert snapshot_tree(openspec_repo) == before


@pytest.mark.parametrize("plan", ["valid", "invalid"])
def test_no_lock_remains_after_success_or_failure(initialized_repo: Path, plan: str) -> None:
    data = VALID if plan == "valid" else invalid_plan("completion-after-paragraph.md")
    write_plan(initialized_repo, "demo", data)

    result = _record(initialized_repo, "demo", "--activity", "proposal")

    assert result.returncode == (0 if plan == "valid" else 2)
    assert not (initialized_repo / LOCK).exists()
    assert (
        sorted(path.name for path in (initialized_repo / "sinsekvo" / ".runtime").iterdir()) == []
    )


# Ownership: a plan whose items already have their changes can still be revised.


def test_revised_plan_with_a_started_item_is_recorded(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """Found by the real agent session: recording ignored the changes the plan owns."""
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "apply")
    assert agent.release().returncode == 0
    assert (initialized_repo / "openspec" / "changes" / "sv-demo-001-step").is_dir()
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"- Revision: 1\n", b"- Revision: 2\n"))

    recorded = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert recorded.returncode == 0, recorded.stderr
    assert recorded.stderr == ""
    revisions = recorded.json()["metadata"]["proposalRevisions"]
    assert (revisions[-1]["revision"], revisions[-1]["digest"]) == (
        2,
        _digest(initialized_repo)["value"],
    )


def test_change_the_plan_does_not_own_still_collides_when_recording(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "apply")
    assert agent.release().returncode == 0
    add_change(initialized_repo, "sv-demo-002-step")
    before = snapshot_tree(initialized_repo / "sinsekvo" / "plans")

    recorded = _record(initialized_repo, "demo", "--activity", "proposal", "--json")

    assert recorded.returncode == 2
    assert "[plan.change_id.openspec_collision]" in recorded.stderr
    assert "sv-demo-002-step" in recorded.stderr
    assert "sv-demo-001-step" not in recorded.stderr
    assert snapshot_tree(initialized_repo / "sinsekvo" / "plans") == before

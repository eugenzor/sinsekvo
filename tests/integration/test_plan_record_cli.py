"""The ``sinsekvo plan record`` command."""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.core.clock import parse_timestamp
from sinsekvo.core.hashing import sha256_digest
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.plan_corpus import invalid_plan, valid_plan
from tests.fixtures.plans import chained_items, render_plan, write_plan
from tests.fixtures.repos import snapshot_tree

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


def test_proposal_as_json(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    digest = _digest(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")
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
    assert metadata == _stored(openspec_repo)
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


def test_text_output_states_activity_plan_and_outcome(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")

    first = _record(openspec_repo, "demo", "--activity", "exploration")
    second = _record(openspec_repo, "demo", "--activity", "exploration")

    assert first.returncode == 0
    assert first.stdout == f"Recorded exploration activity for plan demo in {METADATA}\n"
    assert second.returncode == 0
    assert second.stdout == (
        f"Exploration activity for plan demo is already up to date in {METADATA}\n"
    )
    assert first.stderr == second.stderr == ""


def test_exploration_only_draft(openspec_repo: Path) -> None:
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_bytes(b"Notes.\n")

    result = _record(openspec_repo, "demo", "--activity", "exploration", "--json")
    metadata = result.json()["metadata"]

    assert result.returncode == 0
    assert metadata["exploration"]["digest"] == sha256_digest(b"Notes.\n")
    assert metadata["exploration"]["recordedAt"] == metadata["createdAt"]
    assert metadata["proposalRevisions"] == []


def test_repetition_reports_no_change_and_leaves_the_file_byte_identical(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", VALID)
    first = _record(openspec_repo, "demo", "--activity", "proposal", "--json")
    path = openspec_repo / METADATA
    before = (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino)

    second = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert second.returncode == 0
    assert second.json()["changed"] is False
    assert second.json()["metadata"] == first.json()["metadata"]
    assert (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino) == before


def test_later_record_keeps_created_at(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    first = _record(openspec_repo, "demo", "--activity", "exploration", "--json").json()
    stored = _stored(openspec_repo)
    stored["createdAt"] = stored["updatedAt"] = "2026-01-01T00:00:00Z"
    stored["exploration"]["recordedAt"] = "2026-01-01T00:00:00Z"
    (openspec_repo / METADATA).write_text(json.dumps(stored))

    second = _record(openspec_repo, "demo", "--activity", "proposal", "--json").json()

    assert first["changed"] is True
    assert second["changed"] is True
    assert second["metadata"]["createdAt"] == "2026-01-01T00:00:00Z"
    assert second["metadata"]["updatedAt"] > "2026-01-01T00:00:00Z"
    assert second["metadata"]["exploration"] == stored["exploration"]
    assert len(second["metadata"]["proposalRevisions"]) == 1


def test_metadata_is_the_only_file_created_or_changed(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    (directory / "proposal.md").write_text("Why.\n")
    write_plan(openspec_repo, "other", render_plan("other", chained_items(1, "other"), revision=0))
    initial = snapshot_tree(openspec_repo)

    _record(openspec_repo, "demo", "--activity", "exploration")
    created = snapshot_tree(openspec_repo)
    _record(openspec_repo, "demo", "--activity", "proposal")
    updated = snapshot_tree(openspec_repo)

    assert _changed_paths(initial, created) == [METADATA]
    assert _changed_paths(created, updated) == [METADATA]


def test_recording_does_not_change_the_digest_or_validity(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    before = _digest(openspec_repo)

    _record(openspec_repo, "demo", "--activity", "exploration")
    _record(openspec_repo, "demo", "--activity", "proposal")
    after = run_cli("plan", "validate", "demo", "--json", cwd=openspec_repo)

    assert after.returncode == 0
    assert after.json()["digest"] == before
    assert after.json()["diagnostics"] == []
    assert _stored(openspec_repo)["proposalRevisions"][0]["digest"] == before["value"]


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
    openspec_repo: Path, arguments: tuple[str, ...]
) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, *arguments)

    assert result.returncode == 2
    assert result.stdout == ""
    assert snapshot_tree(openspec_repo) == before


def test_missing_plan_directory_reports_plan_not_found(openspec_repo: Path) -> None:
    result = _record(openspec_repo, "missing", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.not_found"
    assert not (openspec_repo / "sinsekvo").exists()


def test_missing_exploration_document(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "exploration", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.exploration_missing"
    assert snapshot_tree(openspec_repo) == before


def test_invalid_plan_lists_the_diagnostics_on_stderr_and_writes_nothing(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("completion-after-paragraph.md"))
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.invalid"
    stderr = result.stderr.splitlines()
    assert stderr[0].startswith("error: [plan.content.unexpected] sinsekvo/plans/demo/plan.md:19: ")
    assert stderr[1].startswith(
        "error: [plan.item.completion_position] sinsekvo/plans/demo/plan.md:21: "
    )
    assert stderr[2] == "error: plan `demo` is invalid: 2 error(s)"
    assert snapshot_tree(openspec_repo) == before


def test_lowered_revision_is_rejected(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID.replace(b"Revision: 1", b"Revision: 3"))
    _record(openspec_repo, "demo", "--activity", "proposal")
    (directory / "plan.md").write_bytes(VALID.replace(b"Revision: 1", b"Revision: 2"))
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "metadata.revision_regressed"
    assert snapshot_tree(openspec_repo) == before


def test_activity_after_completion_is_blocked(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    _record(openspec_repo, "demo", "--activity", "proposal")
    stored = _stored(openspec_repo)
    stored["completion"] = {
        "completedAt": stored["updatedAt"],
        "digest": stored["proposalRevisions"][0]["digest"],
        "digestVersion": 1,
        "report": "report.md",
    }
    (openspec_repo / METADATA).write_text(json.dumps(stored))
    (directory / "proposal.md").write_text("A late proposal.\n")
    before = snapshot_tree(openspec_repo)

    for activity in ("exploration", "proposal"):
        result = _record(openspec_repo, "demo", "--activity", activity, "--json")

        assert result.returncode == 3
        assert result.json()["error"]["code"] == "metadata.completed"

    assert snapshot_tree(openspec_repo) == before


def test_malformed_metadata_is_rejected_and_kept(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    (openspec_repo / METADATA).write_text('{"schemaVersion": 1, "planId": "demo"}')
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "metadata.invalid"
    assert "createdAt" in result.json()["error"]["message"]
    assert snapshot_tree(openspec_repo) == before


def test_metadata_linked_outside_the_plan_directory(openspec_repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("untouched")
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "metadata.json").symlink_to(outside)
    before = snapshot_tree(openspec_repo)

    result = _record(openspec_repo, "demo", "--activity", "proposal", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.companion.escapes"
    assert outside.read_text() == "untouched"
    assert snapshot_tree(openspec_repo) == before

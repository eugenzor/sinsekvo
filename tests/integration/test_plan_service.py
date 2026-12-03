"""The plan service: validating a plan directory and recording activity."""

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.completion import marker_update
from sinsekvo.plans.digest import approval_digest
from sinsekvo.plans.metadata import load_metadata, record_completion, save_metadata
from sinsekvo.plans.service import (
    PlanInvalidError,
    RecordResult,
    ValidationResult,
    record_activity,
    validate_plan,
)
from tests.fixtures.plan_corpus import invalid_plan, valid_plan
from tests.fixtures.plans import (
    EXAMPLE_PLAN_ID,
    ItemSpec,
    chained_items,
    document_for,
    render_plan,
    section_8_1_example,
    write_plan,
)
from tests.fixtures.repos import snapshot_tree

VALID = valid_plan("minimal.md")
T0 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(minutes=30)
T2 = T0 + timedelta(hours=2)


def _validate(repo: Path, plan_id: str = "demo") -> ValidationResult:
    return validate_plan(ProjectLayout(repo), plan_id, openspec_dir=repo / "openspec")


def _record(repo: Path, activity: str, at: datetime = T0, plan_id: str = "demo") -> RecordResult:
    assert activity in ("exploration", "proposal")
    return record_activity(
        ProjectLayout(repo),
        plan_id,
        "exploration" if activity == "exploration" else "proposal",
        openspec_dir=repo / "openspec",
        at=at,
    )


def _deny_reading(monkeypatch: pytest.MonkeyPatch, denied: Path) -> None:
    """Make reading ``denied`` fail as it does without read permission."""
    read_bytes = Path.read_bytes

    def guarded(self: Path) -> bytes:
        if self == denied:
            raise PermissionError(13, "Permission denied", str(self))
        return read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", guarded)


def _metadata_path(repo: Path, plan_id: str = "demo") -> Path:
    return repo / "sinsekvo" / "plans" / plan_id / "metadata.json"


# validate_plan


def test_valid_plan_yields_document_and_digest(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, EXAMPLE_PLAN_ID, section_8_1_example())

    result = _validate(openspec_repo, EXAMPLE_PLAN_ID)

    assert result.valid
    assert result.diagnostics == ()
    assert result.legacy_format is None
    assert result.plan_id == EXAMPLE_PLAN_ID
    assert result.path == "sinsekvo/plans/organization-permissions/plan.md"
    assert result.document is not None
    assert result.document.path == directory / "plan.md"
    assert result.document.source == section_8_1_example()
    assert result.digest == approval_digest(result.document, {})


def test_three_independent_problems_are_reported_in_one_run(openspec_repo: Path) -> None:
    items = chained_items(5)
    items[2] = ItemSpec("003", items[0].change_id, depends_on=("002",))
    items[4] = ItemSpec("005", "sv-demo-005-step", depends_on=("004",), prompt="\n")
    write_plan(openspec_repo, "demo", render_plan("demo", items, schema_version="3"))

    result = _validate(openspec_repo)

    assert [(item.code, item.line) for item in result.diagnostics] == [
        (codes.SCHEMA_VERSION_UNSUPPORTED, 4),
        (codes.CHANGE_ID_DUPLICATE, 52),
        (codes.PROMPT_EMPTY, 93),
    ]
    assert not result.valid
    assert result.document is None
    assert result.digest is None
    assert (result.error_count, result.warning_count) == (3, 0)


def test_same_invalid_plan_reports_the_same_diagnostics_in_the_same_order(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("completion-after-paragraph.md"))
    write_plan(openspec_repo, "other", invalid_plan("goal-empty.md"))
    write_plan(openspec_repo, "third", invalid_plan("items-empty.md"))

    first = _validate(openspec_repo)
    second = _validate(openspec_repo)

    assert [(item.code, item.line) for item in first.diagnostics] == [
        (codes.COLLISION_UNVERIFIED, None),
        (codes.COLLISION_UNVERIFIED, None),
        (codes.CONTENT_UNEXPECTED, 19),
        (codes.ITEM_COMPLETION_POSITION, 21),
        (codes.CHANGE_ID_PLAN_COLLISION, 22),
        (codes.CHANGE_ID_PLAN_COLLISION, 38),
    ]
    assert first.diagnostics == second.diagnostics
    assert first.to_json() == second.to_json()


def test_warning_alone_leaves_the_plan_valid(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    write_plan(openspec_repo, "other", render_plan("other", chained_items(2, "other"), revision=0))

    result = _validate(openspec_repo)

    assert [(item.code, item.severity) for item in result.diagnostics] == [
        (codes.COLLISION_UNVERIFIED, "warning")
    ]
    assert result.valid
    assert result.digest is not None
    assert (result.error_count, result.warning_count) == (0, 1)
    assert result.to_text()[-1] == "Result: 0 error(s), 1 warning(s)"


def test_legacy_json_plan_is_reported_and_left_untouched(openspec_repo: Path) -> None:
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "plan.json").write_text('{"items": []}')
    (directory / "proposal.md").write_text("proposal")
    before = snapshot_tree(openspec_repo)

    result = _validate(openspec_repo)

    (found,) = result.diagnostics
    assert (found.code, found.severity, found.line, found.path) == (
        codes.LEGACY_JSON_PLAN,
        "error",
        None,
        "sinsekvo/plans/demo/plan.json",
    )
    assert "Explicit migration and review are required" in found.message
    assert result.legacy_format == "json-plan"
    assert not result.valid
    assert result.digest is None
    assert snapshot_tree(openspec_repo) == before


def test_legacy_json_beside_a_markdown_plan_keeps_the_plan_invalid(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "plan.json").write_text("{}")

    result = _validate(openspec_repo)

    assert [item.code for item in result.diagnostics] == [codes.LEGACY_JSON_PLAN]
    assert result.legacy_format == "json-plan"
    assert result.digest is None


def test_legacy_markdown_plan_is_reported_and_left_untouched(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("legacy-no-checkboxes.md"))
    before = snapshot_tree(openspec_repo)

    result = _validate(openspec_repo)

    assert [(item.code, item.line) for item in result.diagnostics] == [
        (codes.LEGACY_NO_COMPLETION_MARKERS, 15)
    ]
    assert result.legacy_format == "markdown-without-checkboxes"
    assert "migration and review are required" in result.diagnostics[0].message
    assert snapshot_tree(openspec_repo) == before


def test_plan_with_one_missing_checkbox_is_not_legacy(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("completion-missing.md"))

    result = _validate(openspec_repo)

    assert result.legacy_format is None
    assert [item.code for item in result.diagnostics] == [codes.ITEM_COMPLETION_MISSING]


def test_digest_inputs_with_and_without_a_proposal(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    without = _validate(openspec_repo).digest
    (directory / "proposal.md").write_bytes(b"")
    empty = _validate(openspec_repo).digest
    (directory / "proposal.md").write_bytes(b"Why.\n")
    filled = _validate(openspec_repo).digest

    assert without is not None
    assert empty is not None
    assert filled is not None
    assert without.inputs == ("plan.md",)
    assert empty.inputs == filled.inputs == ("plan.md", "proposal.md")
    assert len({without.value, empty.value, filled.value}) == 3
    assert filled == approval_digest(document_for(VALID), {"proposal.md": b"Why.\n"})


@pytest.mark.parametrize("name", ["exploration.md", "metadata.json", "report.md", "notes.txt"])
def test_files_that_are_not_approval_inputs_never_change_the_digest(
    openspec_repo: Path, name: str
) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal.md").write_bytes(b"Why.\n")
    original = _validate(openspec_repo).digest

    (directory / name).write_text("first content")
    added = _validate(openspec_repo)
    (directory / name).write_text("edited content")
    edited = _validate(openspec_repo)
    (directory / name).unlink()
    removed = _validate(openspec_repo)

    assert original is not None
    assert added.digest == edited.digest == removed.digest == original
    assert added.valid
    assert edited.valid


def test_marker_update_keeps_the_digest_of_the_directory(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal.md").write_bytes(b"Why.\n")
    before = _validate(openspec_repo)
    assert before.document is not None

    (directory / "plan.md").write_bytes(marker_update(before.document, "001", checked=True))
    after = _validate(openspec_repo)

    assert after.digest == before.digest
    assert after.document is not None
    assert [item.checked for item in after.document.plan.items] == [True, True]


def test_five_hundred_items_validate_in_under_two_seconds(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", render_plan("demo", chained_items(500)))
    write_plan(openspec_repo, "other", render_plan("other", chained_items(20, "other")))
    (openspec_repo / "sinsekvo" / "plans" / "demo" / "proposal.md").write_text("Why.\n")

    started = time.perf_counter()
    result = _validate(openspec_repo)
    elapsed = time.perf_counter() - started

    assert result.valid
    assert result.diagnostics == ()
    assert result.document is not None
    assert result.digest is not None
    assert [item.id for item in result.document.plan.items] == [
        f"{number:03d}" for number in range(1, 501)
    ]
    assert result.document.plan.items[499].depends_on == ("499",)
    assert elapsed < 2.0


@pytest.mark.parametrize("name", ["plan.md", "proposal.md"])
def test_unreadable_file_of_the_validated_plan_is_invalid_input(
    openspec_repo: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal.md").write_text("Why.\n")
    _deny_reading(monkeypatch, directory / name)

    with pytest.raises(InvalidInputError) as raised:
        _validate(openspec_repo)

    assert raised.value.code == "plan.file.unreadable"
    assert raised.value.exit_code == 2
    assert f"sinsekvo/plans/demo/{name}" in raised.value.message


def test_broken_plan_elsewhere_never_breaks_validation(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    blank_goal = render_plan("blank", chained_items(1, "blank"), goal="\x0c")
    huge_revision = render_plan("huge", chained_items(1, "huge")).replace(
        b"Revision: 1", b"Revision: " + b"9" * 5000
    )
    write_plan(openspec_repo, "blank", blank_goal)
    write_plan(openspec_repo, "huge", huge_revision)
    archived = openspec_repo / "sinsekvo" / "archive" / "2026-11-30-blank"
    archived.mkdir(parents=True)
    (archived / "plan.md").write_bytes(blank_goal)

    result = _validate(openspec_repo)

    assert result.valid
    assert [(item.code, item.severity) for item in result.diagnostics] == [
        (codes.COLLISION_UNVERIFIED, "warning")
    ] * 3
    assert [
        item.code
        for item in _validate(openspec_repo, "blank").diagnostics
        if item.severity == "error"
    ] == [
        codes.GOAL_EMPTY,
        codes.CHANGE_ID_PLAN_COLLISION,
    ]
    assert codes.REVISION_INVALID in [
        item.code for item in _validate(openspec_repo, "huge").diagnostics
    ]


# record_activity


def test_unreadable_exploration_document_is_invalid_input(
    openspec_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("Notes.\n")
    _deny_reading(monkeypatch, directory / "exploration.md")

    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "exploration")

    assert raised.value.code == "plan.file.unreadable"
    assert not (directory / "metadata.json").exists()


def test_exploration_only_draft_gets_its_metadata(openspec_repo: Path) -> None:
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_bytes(b"Notes.\n")

    result = _record(openspec_repo, "exploration")

    assert result.changed is True
    assert result.path == "sinsekvo/plans/demo/metadata.json"
    assert json.loads(_metadata_path(openspec_repo).read_text()) == {
        "schemaVersion": 1,
        "planId": "demo",
        "createdAt": "2026-12-03T10:00:00Z",
        "updatedAt": "2026-12-03T10:00:00Z",
        "exploration": {
            "digest": sha256_digest(b"Notes.\n"),
            "recordedAt": "2026-12-03T10:00:00Z",
        },
        "proposalRevisions": [],
        "completion": None,
    }
    assert sorted(entry.name for entry in directory.iterdir()) == [
        "exploration.md",
        "metadata.json",
    ]


def test_revised_exploration_is_recorded_again(openspec_repo: Path) -> None:
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_bytes(b"Notes.\n")
    _record(openspec_repo, "exploration", T0)
    (directory / "exploration.md").write_bytes(b"Better notes.\n")

    result = _record(openspec_repo, "exploration", T1)

    assert result.changed is True
    assert result.metadata.created_at == "2026-12-03T10:00:00Z"
    assert result.metadata.updated_at == "2026-12-03T10:30:00Z"
    assert result.metadata.exploration is not None
    assert result.metadata.exploration.digest == sha256_digest(b"Better notes.\n")
    assert result.metadata.exploration.recorded_at == "2026-12-03T10:30:00Z"


def test_missing_exploration_document_writes_nothing(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    before = snapshot_tree(openspec_repo)

    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "exploration")

    assert raised.value.code == "plan.exploration_missing"
    assert raised.value.exit_code == 2
    assert snapshot_tree(openspec_repo) == before


def test_proposal_records_the_revision_and_digest_of_the_validated_plan(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", VALID)
    digest = _validate(openspec_repo).digest
    assert digest is not None

    result = _record(openspec_repo, "proposal")

    assert result.changed is True
    assert [entry.model_dump() for entry in result.metadata.proposal_revisions] == [
        {
            "revision": 1,
            "digest": digest.value,
            "digest_version": 1,
            "recorded_at": "2026-12-03T10:00:00Z",
        }
    ]
    assert load_metadata(_metadata_path(openspec_repo), plan_id="demo") == result.metadata
    assert _validate(openspec_repo).digest == digest


def test_repeated_record_changes_nothing_and_does_not_rewrite_the_file(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", VALID)
    first = _record(openspec_repo, "proposal", T0)
    path = _metadata_path(openspec_repo)
    before = (path.read_bytes(), path.stat().st_ino, path.stat().st_mtime_ns)

    second = _record(openspec_repo, "proposal", T2)

    assert second.changed is False
    assert second.metadata == first.metadata
    assert (path.read_bytes(), path.stat().st_ino, path.stat().st_mtime_ns) == before


def test_revised_plan_appends_a_second_entry(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    first = _record(openspec_repo, "proposal", T0)
    revised = VALID.replace(b"- Revision: 1", b"- Revision: 2").replace(b"works.", b"works well.")
    (directory / "plan.md").write_bytes(revised)

    second = _record(openspec_repo, "proposal", T1)

    assert second.changed is True
    assert second.metadata.proposal_revisions[0] == first.metadata.proposal_revisions[0]
    assert [entry.revision for entry in second.metadata.proposal_revisions] == [1, 2]
    assert (
        second.metadata.proposal_revisions[1].digest != first.metadata.proposal_revisions[0].digest
    )
    assert second.metadata.created_at == first.metadata.created_at
    assert second.metadata.updated_at == "2026-12-03T10:30:00Z"


def test_changed_content_under_the_same_revision_appends_an_entry(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    _record(openspec_repo, "proposal", T0)
    (directory / "proposal.md").write_text("A proposal was added.\n")

    second = _record(openspec_repo, "proposal", T1)

    assert second.changed is True
    assert [entry.revision for entry in second.metadata.proposal_revisions] == [1, 1]


def test_changed_plan_content_under_the_same_revision_appends_an_entry(
    openspec_repo: Path,
) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    first = _record(openspec_repo, "proposal", T0)
    (directory / "plan.md").write_bytes(VALID.replace(b"works.", b"works well."))

    second = _record(openspec_repo, "proposal", T1)

    assert second.changed is True
    assert [entry.revision for entry in second.metadata.proposal_revisions] == [1, 1]
    assert second.metadata.proposal_revisions[0] == first.metadata.proposal_revisions[0]
    assert (
        second.metadata.proposal_revisions[1].digest != first.metadata.proposal_revisions[0].digest
    )


def test_checkbox_only_change_records_nothing(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    _record(openspec_repo, "proposal", T0)
    before = _metadata_path(openspec_repo).read_bytes()
    document = _validate(openspec_repo).document
    assert document is not None
    (directory / "plan.md").write_bytes(marker_update(document, "001", checked=True))

    result = _record(openspec_repo, "proposal", T1)

    assert result.changed is False
    assert _metadata_path(openspec_repo).read_bytes() == before


def test_invalid_plan_records_nothing(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("goal-empty.md"))
    before = snapshot_tree(openspec_repo)

    with pytest.raises(PlanInvalidError) as raised:
        _record(openspec_repo, "proposal")

    assert raised.value.code == "plan.invalid"
    assert raised.value.exit_code == 2
    assert [item.code for item in raised.value.result.diagnostics] == [codes.GOAL_EMPTY]
    assert snapshot_tree(openspec_repo) == before


def test_lowered_revision_records_nothing(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID.replace(b"- Revision: 1", b"- Revision: 3"))
    _record(openspec_repo, "proposal", T0)
    (directory / "plan.md").write_bytes(VALID.replace(b"- Revision: 1", b"- Revision: 2"))
    before = snapshot_tree(openspec_repo)

    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "proposal", T1)

    assert raised.value.code == "metadata.revision_regressed"
    assert snapshot_tree(openspec_repo) == before


def test_metadata_linked_outside_the_plan_directory_is_neither_read_nor_written(
    openspec_repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("not even JSON")
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("notes")
    (directory / "metadata.json").symlink_to(outside)

    for activity in ("exploration", "proposal"):
        with pytest.raises(InvalidInputError) as raised:
            _record(openspec_repo, activity)
        assert raised.value.code == "plan.companion.escapes"
        assert raised.value.exit_code == 2

    assert outside.read_text() == "not even JSON"
    assert (directory / "metadata.json").is_symlink()


def test_exploration_linked_outside_the_plan_directory_is_not_read(
    openspec_repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("secret")
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").symlink_to(outside)

    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "exploration")

    assert raised.value.code == "plan.companion.escapes"
    assert not (directory / "metadata.json").exists()


def test_unreadable_metadata_is_never_overwritten(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)
    _metadata_path(openspec_repo).write_text('{"schemaVersion": 2}')

    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "proposal")

    assert raised.value.code == "metadata.unsupported_schema_version"
    assert _metadata_path(openspec_repo).read_text() == '{"schemaVersion": 2}'


def test_no_activity_is_recorded_after_completion(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "exploration.md").write_text("notes")
    recorded = _record(openspec_repo, "proposal", T0)
    digest = _validate(openspec_repo).digest
    assert digest is not None
    save_metadata(
        _metadata_path(openspec_repo),
        record_completion(recorded.metadata, digest, "report.md", T1),
    )
    before = _metadata_path(openspec_repo).read_bytes()
    (directory / "plan.md").write_bytes(invalid_plan("goal-empty.md"))

    for activity in ("exploration", "proposal"):
        with pytest.raises(BlockedError) as raised:
            _record(openspec_repo, activity, T2)
        assert raised.value.code == "metadata.completed"
        assert raised.value.exit_code == 3

    assert _metadata_path(openspec_repo).read_bytes() == before


def test_unknown_plan_cannot_record_activity(openspec_repo: Path) -> None:
    with pytest.raises(InvalidInputError) as raised:
        _record(openspec_repo, "proposal", plan_id="missing")

    assert raised.value.code == "plan.not_found"
    assert not (openspec_repo / "sinsekvo").exists()


def test_metadata_link_inside_the_plan_directory_stays_a_link(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    _record(openspec_repo, "proposal", T0)
    (directory / "metadata.json").rename(directory / "metadata-store.json")
    (directory / "metadata.json").symlink_to("metadata-store.json")
    (directory / "proposal.md").write_text("A proposal was added.\n")

    result = _record(openspec_repo, "proposal", T1)

    assert result.changed is True
    assert (directory / "metadata.json").is_symlink()
    assert load_metadata(directory / "metadata-store.json", plan_id="demo") == result.metadata
    assert len(result.metadata.proposal_revisions) == 2

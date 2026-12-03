"""The plan directory: location, companion files and containment."""

from pathlib import Path

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.directory import (
    check_companions,
    companion_problem,
    has_json_plan,
    locate_plan_directory,
)
from sinsekvo.plans.service import ValidationResult, validate_plan
from tests.fixtures.plan_corpus import invalid_plan, valid_plan
from tests.fixtures.plans import write_plan

VALID = valid_plan("minimal.md")


def _validate(repo: Path, plan_id: str = "demo") -> ValidationResult:
    return validate_plan(ProjectLayout(repo), plan_id, openspec_dir=repo / "openspec")


def _found(result: ValidationResult) -> list[tuple[str, str, int | None]]:
    return [(item.code, item.path, item.line) for item in result.diagnostics]


def test_plan_directory_is_located_inside_the_repository(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", VALID)

    directory = locate_plan_directory(ProjectLayout(openspec_repo), "demo")

    assert directory.path == openspec_repo / "sinsekvo" / "plans" / "demo"
    assert directory.relative == "sinsekvo/plans/demo"
    assert directory.relative_file("plan.md") == "sinsekvo/plans/demo/plan.md"
    assert directory.file("plan.md").read_bytes() == VALID


def test_unknown_plan_is_not_found(openspec_repo: Path) -> None:
    (openspec_repo / "sinsekvo" / "plans").mkdir(parents=True)
    (openspec_repo / "sinsekvo" / "plans" / "a-file").write_text("not a directory")

    for plan_id in ("missing", "a-file"):
        with pytest.raises(InvalidInputError) as raised:
            locate_plan_directory(ProjectLayout(openspec_repo), plan_id)
        assert raised.value.code == "plan.not_found"
        assert raised.value.exit_code == 2


@pytest.mark.parametrize("plan_id", ["../../etc", "a/b", "Plan", "", "..", ".", "a b", "a\x00b"])
def test_unsafe_plan_identifier_is_rejected_before_any_path_is_built(
    openspec_repo: Path, plan_id: str
) -> None:
    with pytest.raises(InvalidInputError) as raised:
        locate_plan_directory(ProjectLayout(openspec_repo), plan_id)

    assert raised.value.code == "identifier.invalid"


def test_plan_directory_linked_outside_the_repository_is_rejected(
    openspec_repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "plan.md").write_bytes(VALID)
    plans = openspec_repo / "sinsekvo" / "plans"
    plans.mkdir(parents=True)
    (plans / "demo").symlink_to(outside, target_is_directory=True)

    with pytest.raises(InvalidInputError) as raised:
        _validate(openspec_repo)

    assert raised.value.code == "path.escapes_root"
    assert raised.value.exit_code == 2


def test_plan_directory_linked_inside_the_repository_is_accepted(openspec_repo: Path) -> None:
    elsewhere = openspec_repo / "drafts" / "demo"
    elsewhere.mkdir(parents=True)
    (elsewhere / "plan.md").write_bytes(VALID)
    plans = openspec_repo / "sinsekvo" / "plans"
    plans.mkdir(parents=True)
    (plans / "demo").symlink_to(elsewhere, target_is_directory=True)

    result = _validate(openspec_repo)

    assert result.valid
    assert result.path == "sinsekvo/plans/demo/plan.md"


def test_proposal_linked_outside_the_plan_directory_is_rejected(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (openspec_repo / "elsewhere.md").write_text("inside the repository, outside the plan")
    (directory / "proposal.md").symlink_to(openspec_repo / "elsewhere.md")

    result = _validate(openspec_repo)

    assert _found(result) == [(codes.COMPANION_ESCAPES, "sinsekvo/plans/demo/proposal.md", None)]
    assert "`proposal.md`" in result.diagnostics[0].message
    assert not result.valid
    assert result.digest is None
    assert result.document is None


def test_plan_file_linked_outside_the_repository_is_not_read(
    openspec_repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.md"
    outside.write_bytes(invalid_plan("goal-empty.md"))
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "plan.md").symlink_to(outside)

    result = _validate(openspec_repo)

    assert _found(result) == [(codes.COMPANION_ESCAPES, "sinsekvo/plans/demo/plan.md", None)]
    assert result.digest is None


def test_link_that_stays_inside_the_plan_directory_is_accepted(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal-v2.md").write_text("the proposal")
    (directory / "proposal.md").symlink_to("proposal-v2.md")

    linked = _validate(openspec_repo)
    (directory / "proposal.md").unlink()
    (directory / "proposal.md").write_text("the proposal")
    plain = _validate(openspec_repo)

    assert linked.valid
    assert linked.digest is not None
    assert linked.digest.inputs == ("plan.md", "proposal.md")
    assert linked.digest == plain.digest


def test_companion_that_is_a_directory_is_rejected(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal.md").mkdir()

    result = _validate(openspec_repo)

    assert _found(result) == [(codes.COMPANION_NOT_A_FILE, "sinsekvo/plans/demo/proposal.md", None)]
    assert result.digest is None


def test_dangling_link_is_not_a_file(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "report.md").symlink_to("missing.md")

    assert _found(_validate(openspec_repo)) == [
        (codes.COMPANION_NOT_A_FILE, "sinsekvo/plans/demo/report.md", None)
    ]


def test_link_loop_is_not_a_file(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "report.md").symlink_to("report.md")

    assert _found(_validate(openspec_repo)) == [
        (codes.COMPANION_NOT_A_FILE, "sinsekvo/plans/demo/report.md", None)
    ]


@pytest.mark.parametrize("name", ["exploration.md", "metadata.json", "report.md"])
def test_every_companion_must_stay_inside_the_plan_directory(
    openspec_repo: Path, tmp_path: Path, name: str
) -> None:
    outside = tmp_path / "secret"
    outside.write_text("outside the repository")
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / name).symlink_to(outside)

    result = _validate(openspec_repo)

    assert _found(result) == [(codes.COMPANION_ESCAPES, f"sinsekvo/plans/demo/{name}", None)]
    assert result.digest is None


def test_all_failing_companions_are_reported_together(openspec_repo: Path, tmp_path: Path) -> None:
    directory = write_plan(openspec_repo, "demo", invalid_plan("goal-empty.md"))
    (directory / "proposal.md").symlink_to(tmp_path)
    (directory / "exploration.md").mkdir()

    result = _validate(openspec_repo)

    assert _found(result) == [
        (codes.COMPANION_ESCAPES, "sinsekvo/plans/demo/proposal.md", None),
        (codes.COMPANION_NOT_A_FILE, "sinsekvo/plans/demo/exploration.md", None),
        (codes.GOAL_EMPTY, "sinsekvo/plans/demo/plan.md", 7),
    ]


def test_plan_directory_without_a_plan_file(openspec_repo: Path) -> None:
    directory = openspec_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_text("notes")

    result = _validate(openspec_repo)

    assert _found(result) == [(codes.FILE_MISSING, "sinsekvo/plans/demo/plan.md", None)]
    assert result.legacy_format is None
    assert result.digest is None


def test_usable_companions_are_reported_by_name(openspec_repo: Path, tmp_path: Path) -> None:
    directory = write_plan(openspec_repo, "demo", VALID)
    (directory / "proposal.md").write_text("proposal")
    (directory / "report.md").symlink_to(tmp_path)
    (directory / "notes.md").symlink_to(tmp_path)
    located = locate_plan_directory(ProjectLayout(openspec_repo), "demo")

    usable, diagnostics = check_companions(located)

    assert usable == {"plan.md", "proposal.md"}
    assert [(item.code, item.path) for item in diagnostics] == [
        (codes.COMPANION_ESCAPES, "sinsekvo/plans/demo/report.md")
    ]
    assert companion_problem(directory, "plan.md") is None
    assert has_json_plan(directory) is False

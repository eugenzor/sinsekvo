"""Change ID collisions with other plans and with OpenSpec changes."""

from pathlib import Path

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import Diagnostic
from sinsekvo.plans.service import ValidationResult, validate_plan
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plans import ItemSpec, render_plan, write_plan
from tests.fixtures.repos import add_archive, add_change

SHARED = "sv-shared-001-x"
CHANGE_ID_LINE = 20


def _plan(plan_id: str, *change_ids: str) -> bytes:
    items = [
        ItemSpec(f"{number:03d}", change_id) for number, change_id in enumerate(change_ids, start=1)
    ]
    return render_plan(plan_id, items)


def _validate(repo: Path, plan_id: str, owned: frozenset[str] = frozenset()) -> ValidationResult:
    return validate_plan(
        ProjectLayout(repo), plan_id, openspec_dir=repo / "openspec", owned_change_ids=owned
    )


def _archive_plan(repo: Path, directory_name: str, data: bytes) -> Path:
    directory = repo / "sinsekvo" / "archive" / directory_name
    directory.mkdir(parents=True)
    (directory / "plan.md").write_bytes(data)
    return directory


def _only(result: ValidationResult) -> Diagnostic:
    (found,) = result.diagnostics
    return found


# Other plans


def test_two_active_plans_with_one_change_id_collide_from_both_sides(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", SHARED))
    write_plan(openspec_repo, "beta", _plan("beta", "sv-beta-001-own", SHARED))

    alpha = _only(_validate(openspec_repo, "alpha"))
    beta = _only(_validate(openspec_repo, "beta"))

    assert (alpha.code, alpha.line, alpha.path) == (
        codes.CHANGE_ID_PLAN_COLLISION,
        CHANGE_ID_LINE,
        "sinsekvo/plans/alpha/plan.md",
    )
    assert "sinsekvo/plans/beta" in alpha.message
    assert (beta.code, beta.line) == (codes.CHANGE_ID_PLAN_COLLISION, 36)
    assert "sinsekvo/plans/alpha" in beta.message
    assert not _validate(openspec_repo, "alpha").valid


def test_collision_with_an_archived_plan_names_its_path(openspec_repo: Path) -> None:
    _archive_plan(openspec_repo, "2026-11-30-old", _plan("old", "sv-old-001-x"))
    write_plan(openspec_repo, "new", _plan("new", "sv-old-001-x"))

    result = _validate(openspec_repo, "new")

    found = _only(result)
    assert (found.code, found.line, found.severity) == (
        codes.CHANGE_ID_PLAN_COLLISION,
        CHANGE_ID_LINE,
        "error",
    )
    assert "sinsekvo/archive/2026-11-30-old" in found.message
    assert result.digest is None


def test_plans_with_different_change_ids_do_not_collide(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", "sv-alpha-001-x"))
    write_plan(openspec_repo, "beta", _plan("beta", "sv-beta-001-x"))
    _archive_plan(openspec_repo, "2026-11-30-old", _plan("old", "sv-old-001-x"))

    result = _validate(openspec_repo, "alpha")

    assert result.diagnostics == ()
    assert result.valid


@pytest.mark.parametrize(
    ("fixture", "reason"),
    [
        ("goal-empty.md", "not a valid plan"),
        ("legacy-no-checkboxes.md", "legacy Markdown plan"),
        ("encoding-nul.md", "not a valid plan"),
        ("plan-id-mismatch.md", "not a valid plan"),
    ],
)
def test_unreadable_other_plan_is_a_warning_that_names_it(
    openspec_repo: Path, fixture: str, reason: str
) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", "sv-alpha-001-x"))
    write_plan(openspec_repo, "demo", invalid_plan(fixture))

    result = _validate(openspec_repo, "alpha")

    found = _only(result)
    assert (found.code, found.severity, found.line) == (
        codes.COLLISION_UNVERIFIED,
        "warning",
        None,
    )
    assert "sinsekvo/plans/demo" in found.message
    assert reason in found.message
    assert result.valid
    assert result.digest is not None


def test_legacy_json_plan_elsewhere_is_a_warning(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", "sv-alpha-001-x"))
    legacy = openspec_repo / "sinsekvo" / "plans" / "legacy"
    legacy.mkdir()
    (legacy / "plan.json").write_text("{}")

    found = _only(_validate(openspec_repo, "alpha"))

    assert found.code == codes.COLLISION_UNVERIFIED
    assert "sinsekvo/plans/legacy" in found.message
    assert "legacy JSON plan" in found.message


def test_other_plan_whose_file_is_not_readable_safely_is_a_warning(
    openspec_repo: Path, tmp_path: Path
) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", SHARED))
    outside = tmp_path / "outside.md"
    outside.write_bytes(_plan("beta", SHARED))
    beta = openspec_repo / "sinsekvo" / "plans" / "beta"
    beta.mkdir()
    (beta / "plan.md").symlink_to(outside)
    gamma = openspec_repo / "sinsekvo" / "plans" / "gamma"
    gamma.symlink_to(tmp_path, target_is_directory=True)

    result = _validate(openspec_repo, "alpha")

    assert [(item.code, item.severity) for item in result.diagnostics] == [
        (codes.COLLISION_UNVERIFIED, "warning"),
        (codes.COLLISION_UNVERIFIED, "warning"),
    ]
    assert "sinsekvo/plans/beta" in result.diagnostics[0].message
    assert "sinsekvo/plans/gamma" in result.diagnostics[1].message
    assert result.valid


def test_change_ids_of_a_plan_with_errors_still_collide(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", SHARED))
    broken = _plan("beta", SHARED).replace(b"- Revision: 1", b"- Revision: 0")
    write_plan(openspec_repo, "beta", broken)

    result = _validate(openspec_repo, "alpha")

    assert [(item.code, item.line) for item in result.diagnostics] == [
        (codes.COLLISION_UNVERIFIED, None),
        (codes.CHANGE_ID_PLAN_COLLISION, CHANGE_ID_LINE),
    ]


def test_draft_without_a_plan_is_neither_a_collision_nor_a_warning(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", "sv-alpha-001-x"))
    draft = openspec_repo / "sinsekvo" / "plans" / "draft"
    draft.mkdir()
    (draft / "exploration.md").write_text("notes")
    (openspec_repo / "sinsekvo" / "plans" / ".gitkeep").write_text("")
    (openspec_repo / "sinsekvo" / "archive").mkdir()

    assert _validate(openspec_repo, "alpha").diagnostics == ()


def test_a_plan_does_not_collide_with_itself_through_a_link(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", "sv-alpha-001-x"))
    (openspec_repo / "sinsekvo" / "plans" / "alias").symlink_to("alpha", target_is_directory=True)

    assert _validate(openspec_repo, "alpha").diagnostics == ()


def test_own_invalid_plan_still_reports_its_collisions(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", SHARED))
    broken = _plan("beta", SHARED).replace(b"- Revision: 1", b"- Revision: 0")
    write_plan(openspec_repo, "beta", broken)

    result = _validate(openspec_repo, "beta")

    assert [(item.code, item.line) for item in result.diagnostics] == [
        (codes.REVISION_INVALID, 5),
        (codes.CHANGE_ID_PLAN_COLLISION, CHANGE_ID_LINE),
    ]


# OpenSpec changes


def test_unrelated_active_openspec_change_collides(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    write_plan(openspec_repo, "demo", _plan("demo", "sv-demo-001-model", "sv-demo-002-api"))

    result = _validate(openspec_repo, "demo")

    found = _only(result)
    assert (found.code, found.line, found.severity) == (
        codes.CHANGE_ID_OPENSPEC_COLLISION,
        CHANGE_ID_LINE,
        "error",
    )
    assert "openspec/changes/sv-demo-001-model" in found.message
    assert result.digest is None


def test_unrelated_archived_openspec_change_collides(openspec_repo: Path) -> None:
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")
    write_plan(openspec_repo, "demo", _plan("demo", "sv-demo-001-model"))

    found = _only(_validate(openspec_repo, "demo"))

    assert (found.code, found.line) == (codes.CHANGE_ID_OPENSPEC_COLLISION, CHANGE_ID_LINE)
    assert "openspec/changes/archive/2026-11-30-sv-demo-001-model" in found.message


def test_active_and_archived_changes_are_named_together(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")
    add_archive(openspec_repo, "2026-12-01-sv-demo-001-model")
    write_plan(openspec_repo, "demo", _plan("demo", "sv-demo-001-model"))

    found = _only(_validate(openspec_repo, "demo"))

    assert found.message.endswith(
        "openspec/changes/sv-demo-001-model, "
        "openspec/changes/archive/2026-11-30-sv-demo-001-model, "
        "openspec/changes/archive/2026-12-01-sv-demo-001-model"
    )


def test_similar_but_different_openspec_names_do_not_collide(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model-extra")
    add_archive(openspec_repo, "2026-11-30-other-sv-demo-001-model")
    write_plan(openspec_repo, "demo", _plan("demo", "sv-demo-001-model"))

    result = _validate(openspec_repo, "demo")

    assert result.diagnostics == ()
    assert result.valid


def test_owned_change_does_not_collide(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-sv-demo-002-api")
    write_plan(openspec_repo, "demo", _plan("demo", "sv-demo-001-model", "sv-demo-002-api"))

    unowned = _validate(openspec_repo, "demo")
    partly = _validate(openspec_repo, "demo", frozenset({"sv-demo-001-model"}))
    owned = _validate(openspec_repo, "demo", frozenset({"sv-demo-001-model", "sv-demo-002-api"}))

    assert [(item.code, item.line) for item in unowned.diagnostics] == [
        (codes.CHANGE_ID_OPENSPEC_COLLISION, 20),
        (codes.CHANGE_ID_OPENSPEC_COLLISION, 36),
    ]
    assert [(item.code, item.line) for item in partly.diagnostics] == [
        (codes.CHANGE_ID_OPENSPEC_COLLISION, 36)
    ]
    assert owned.diagnostics == ()
    assert owned.digest is not None


def test_ownership_does_not_excuse_a_collision_with_another_plan(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _plan("alpha", SHARED))
    write_plan(openspec_repo, "beta", _plan("beta", SHARED))

    result = _validate(openspec_repo, "alpha", frozenset({SHARED}))

    assert [item.code for item in result.diagnostics] == [codes.CHANGE_ID_PLAN_COLLISION]


def test_missing_openspec_directory_means_no_openspec_changes(git_repo: Path) -> None:
    write_plan(git_repo, "demo", _plan("demo", "sv-demo-001-model"))

    result = validate_plan(ProjectLayout(git_repo), "demo", openspec_dir=git_repo / "openspec")

    assert result.diagnostics == ()
    assert result.valid

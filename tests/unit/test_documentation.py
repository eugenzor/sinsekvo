"""The README, the compatibility matrix, the changelog and the specification agree with the code.

Every check is shown to pass on the document and to fail on an altered copy.
"""

import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

import sinsekvo
from sinsekvo.openspec.compat import SUPPORTED_RANGE, TESTED_RELEASES
from tests.fixtures.documents import (
    CHANGELOG,
    COMPATIBILITY,
    README,
    REPOSITORY,
    SMOKE_SUMMARY,
    SPECIFICATION,
    changelog_problems,
    command_problems,
    compatibility_problems,
    configuration_problems,
    exit_code_problems,
    installation_problems,
    link_problems,
    readme_section_problems,
    smoke_facts,
    specification_problems,
    workflow_problems,
)


def _readme() -> str:
    return README.read_text(encoding="utf-8")


def _altered(old: str, new: str) -> str:
    text = _readme()
    assert old in text, old
    return text.replace(old, new, 1)


# README


def test_readme_has_every_required_section() -> None:
    assert readme_section_problems(_readme()) == []
    assert readme_section_problems(_altered("## Security model", "## Safety")) == [
        "README has no section `Security model`"
    ]


def test_installation_matches_the_specification() -> None:
    assert installation_problems(_readme()) == []
    assert installation_problems(_altered("uv tool install sinsekvo", "pipx install sinsekvo")) == [
        "the installation section does not say 'uv tool install sinsekvo'"
    ]


def test_workflows_name_the_five_host_commands() -> None:
    assert workflow_problems(_readme()) == []
    assert workflow_problems(_altered("| `/sinsekvo:status` |", "| `/sinsekvo:report` |")) == [
        "the workflows section does not name /sinsekvo:status"
    ]


def test_readme_commands_and_options_exist_and_every_command_is_named() -> None:
    assert command_problems(_readme()) == []


def test_unknown_option_in_the_readme_is_named() -> None:
    altered = _altered(
        "`sinsekvo plan validate <plan-id>`", "`sinsekvo plan validate <plan-id> --fix`"
    )

    assert command_problems(altered) == [
        "README.md: `sinsekvo plan validate <plan-id> --fix`: "
        "`sinsekvo plan validate` has no option --fix"
    ]


def test_undocumented_command_is_named() -> None:
    lines = [line for line in _readme().splitlines() if "`sinsekvo run heartbeat" not in line]

    assert command_problems("\n".join(lines)) == [
        "the command-line reference does not name `sinsekvo run heartbeat`"
    ]


def test_exit_code_table_equals_the_command_line() -> None:
    assert exit_code_problems(_readme()) == []
    assert exit_code_problems(_altered("| 5 | Lock conflict |", "| 5 | Busy |")) != []


def test_configuration_reference_explains_every_key_with_its_default() -> None:
    assert configuration_problems(_readme()) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            "| `execution.max_attempts_per_stage` | `2` |",
            "| `execution.max_attempts_per_stage` | `3` |",
            "`execution.max_attempts_per_stage` is documented with `3`, the template has `2`",
        ),
        (
            "| `verification.final_checks` |",
            "| `verification.final_check` |",
            "the configuration reference does not explain `verification.final_checks`",
        ),
    ],
)
def test_configuration_check_fails_on_an_altered_copy(old: str, new: str, problem: str) -> None:
    assert configuration_problems(_altered(old, new)) == [problem]


def test_fixed_values_are_named() -> None:
    altered = _altered("`execution.stop_on_failure` accepts only `true`", "nothing")

    assert configuration_problems(altered) == [
        "the configuration reference does not say '`execution.stop_on_failure` accepts only `true`'"
    ]


def test_links_are_absolute_or_anchors() -> None:
    assert link_problems(_readme()) == []
    assert link_problems(_readme() + "\n[spec](docs/x.md) [gone](#nowhere)\n") == [
        "the link docs/x.md is not absolute",
        "the anchor #nowhere names no heading",
    ]


# Compatibility matrix


def _project() -> dict[str, Any]:
    return tomllib.loads((REPOSITORY / "pyproject.toml").read_text(encoding="utf-8"))


def _matrix_pythons() -> list[str]:
    workflow = yaml.safe_load((REPOSITORY / ".github" / "workflows" / "ci.yml").read_text())
    return [str(v) for v in workflow["jobs"]["test"]["strategy"]["matrix"]["python-version"]]


def _matrix_runners() -> list[str]:
    workflow = yaml.safe_load((REPOSITORY / ".github" / "workflows" / "ci.yml").read_text())
    return [str(v) for v in workflow["jobs"]["test"]["strategy"]["matrix"]["os"]]


def _compatibility(text: str, tested: list[str] | None = None) -> list[str]:
    classifiers = [
        c.removeprefix("Programming Language :: Python :: ")
        for c in _project()["project"]["classifiers"]
        if c.startswith("Programming Language :: Python :: 3.")
    ]
    assert classifiers == _matrix_pythons()
    return compatibility_problems(
        text,
        supported_range=SUPPORTED_RANGE,
        tested=[str(r) for r in TESTED_RELEASES] if tested is None else tested,
        python_versions=classifiers,
        runners=_matrix_runners(),
        smoke=smoke_facts(SMOKE_SUMMARY.read_text(encoding="utf-8")),
    )


def test_compatibility_matrix_agrees_with_the_package_and_the_record() -> None:
    assert smoke_facts(SMOKE_SUMMARY.read_text(encoding="utf-8")) == {
        "date": "2026-12-07",
        "host": "2.1.332",
        "openspec": "2.3.0",
    }
    assert _compatibility(COMPATIBILITY.read_text(encoding="utf-8")) == []


def test_release_added_to_the_code_only_is_named() -> None:
    tested = [*(str(r) for r in TESTED_RELEASES), "2.4.0"]

    assert _compatibility(COMPATIBILITY.read_text(encoding="utf-8"), tested) == [
        "the matrix lists the releases ['2.2.0', '2.3.0'], the package tests "
        "['2.2.0', '2.3.0', '2.4.0']"
    ]


def test_compatibility_check_fails_on_altered_rows() -> None:
    text = COMPATIBILITY.read_text(encoding="utf-8")

    assert (
        len(_compatibility(text.replace("| Claude Code | 2.1.332 |", "| Claude Code | 2.0.0 |")))
        == 1
    )
    assert (
        len(_compatibility(text.replace("| Windows | not supported |", "| Windows | supported |")))
        == 1
    )
    assert len(_compatibility(text.replace("| 3.14 | supported |", "| 3.11 | supported |"))) == 1
    assert (
        len(_compatibility(text.replace("| none | not supported |", "| none | supported |"))) == 1
    )


# Changelog


def test_changelog_entry_is_the_package_version() -> None:
    text = CHANGELOG.read_text(encoding="utf-8")

    assert changelog_problems(text, sinsekvo.__version__) == []
    assert changelog_problems(text, "0.3.0") == [
        "the newest entry '[0.2.0] - Unreleased' is not version 0.3.0"
    ]
    assert changelog_problems(text.replace("**Recovery.**", "**Repair.**"), "0.2.0") == [
        "the first entry does not cover Recovery"
    ]


# The specification


def test_specification_changes_in_its_status_line_only() -> None:
    assert specification_problems(SPECIFICATION.read_bytes()) == []


def test_any_other_edit_of_the_specification_fails(tmp_path: Path) -> None:
    content = SPECIFICATION.read_bytes()

    edited = content.replace(b"Plan globally. Implement incrementally.", b"Plan globally.")
    assert specification_problems(edited) == [
        "the specification differs from its reviewed text outside the status row"
    ]
    reverted = content.replace(
        b"MVP implemented in Sinsekvo 0.1.0; not published", b"Proposed, not implemented"
    )
    assert specification_problems(reverted) != []


def test_operating_systems_follow_the_ci_runners() -> None:
    text = COMPATIBILITY.read_text(encoding="utf-8")
    classifiers = _matrix_pythons()
    smoke = smoke_facts(SMOKE_SUMMARY.read_text(encoding="utf-8"))
    tested = [str(r) for r in TESTED_RELEASES]

    problems = compatibility_problems(
        text,
        supported_range=SUPPORTED_RANGE,
        tested=tested,
        python_versions=classifiers,
        runners=[*_matrix_runners(), "windows-latest"],
        smoke=smoke,
    )

    assert len(problems) == 1
    assert problems[0].startswith("the operating systems are")

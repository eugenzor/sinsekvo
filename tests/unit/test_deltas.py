"""Reading delta specifications and confirming spec updates."""

from pathlib import Path

import pytest

from sinsekvo.openspec.deltas import (
    CapabilityDelta,
    Rename,
    RequirementBlock,
    base_requirements,
    confirm_spec_updates,
    declares_skip_specs,
    normalize_body,
    parse_delta,
    read_change_deltas,
)

DELTA = """## ADDED Requirements

### Requirement: Echo
The system SHALL do echo.

#### Scenario: Echo works
- **WHEN** echo
- **THEN** works

```text
### Requirement: Fake
## REMOVED Requirements
```

## MODIFIED Requirements

### Requirement: Bravo
The system SHALL do bravo better.<SP>

#### Scenario: Bravo works
- **WHEN** bravo
- **THEN** works better

## REMOVED Requirements

### Requirement: Charlie
**Reason**: obsolete
**Migration**: none

## RENAMED Requirements

- FROM: `### Requirement: Delta`
- TO: `### Requirement: Foxtrot`
""".replace("<SP>", "   ")

BASE_BEFORE = """# demo Specification

## Purpose

Demo capability.

## Requirements

### Requirement: Alpha
The system SHALL do alpha.

### Requirement: Bravo
The system SHALL do bravo.

#### Scenario: Bravo works
- **WHEN** bravo
- **THEN** works

### Requirement: Charlie
The system SHALL do charlie.

### Requirement: Delta
The system SHALL do delta.
"""

# The file the real OpenSpec 2.2.0 writes when it archives DELTA onto BASE_BEFORE.
BASE_MERGED = """# demo Specification

## Purpose

Demo capability.

## Requirements

### Requirement: Alpha
The system SHALL do alpha.

### Requirement: Bravo
The system SHALL do bravo better.<SP>

#### Scenario: Bravo works
- **WHEN** bravo
- **THEN** works better

### Requirement: Foxtrot
The system SHALL do delta.

### Requirement: Echo
The system SHALL do echo.

#### Scenario: Echo works
- **WHEN** echo
- **THEN** works

```text
### Requirement: Fake
## REMOVED Requirements
```
""".replace("<SP>", "   ")


def _change(
    tmp_path: Path, delta: str | None = DELTA, metadata: str = "schema: spec-driven\n"
) -> Path:
    change = tmp_path / "change"
    change.mkdir()
    (change / ".openspec.yaml").write_text(metadata, encoding="utf-8")
    if delta is not None:
        path = change / "specs" / "demo" / "spec.md"
        path.parent.mkdir(parents=True)
        path.write_text(delta, encoding="utf-8")
    return change


def _specs(tmp_path: Path, text: str | None) -> Path:
    specs = tmp_path / "specs"
    specs.mkdir()
    if text is not None:
        (specs / "demo").mkdir()
        (specs / "demo" / "spec.md").write_text(text, encoding="utf-8")
    return specs


def test_all_four_operations() -> None:
    delta = parse_delta(DELTA, "demo")

    assert [block.name for block in delta.added] == ["Echo"]
    assert delta.added[0].body.startswith("The system SHALL do echo.")
    assert delta.added[0].body.endswith("## REMOVED Requirements\n```")
    assert delta.modified == (
        RequirementBlock(
            "Bravo",
            "The system SHALL do bravo better.\n\n#### Scenario: Bravo works\n"
            "- **WHEN** bravo\n- **THEN** works better",
        ),
    )
    assert delta.removed == ("Charlie",)
    assert delta.renamed == (Rename("Delta", "Foxtrot"),)


def test_header_inside_a_code_fence_is_content() -> None:
    delta = parse_delta(DELTA, "demo")
    names = [block.name for block in (*delta.added, *delta.modified)] + list(delta.removed)

    assert "Fake" not in names
    assert all(block.name != "Fake" for block in base_requirements(BASE_MERGED))


def test_tilde_fences_and_longer_closing_runs() -> None:
    text = (
        "## ADDED Requirements\n\n### Requirement: A\nBody.\n~~~~\n### Requirement: B\n"
        "~~~\nstill fenced\n~~~~~\n### Requirement: C\nC body.\n"
    )

    assert [block.name for block in parse_delta(text, "x").added] == ["A", "C"]


def test_sections_other_than_the_four_are_ignored() -> None:
    text = "## Purpose\n\nText.\n\n### Requirement: Outside\nNot a delta.\n"

    assert parse_delta(text, "x").is_empty


def test_normalize_body() -> None:
    assert normalize_body(["", "a  ", "b\t", "", ""]) == "a\nb"


def test_read_change_deltas_reports_each_capability(tmp_path: Path) -> None:
    change = _change(tmp_path)
    nested = change / "specs" / "group" / "inner" / "spec.md"
    nested.parent.mkdir(parents=True)
    nested.write_text("## ADDED Requirements\n\n### Requirement: N\nN.\n", encoding="utf-8")

    deltas = read_change_deltas(change)

    assert [delta.capability for delta in deltas] == ["demo", "group/inner"]
    assert isinstance(deltas[0], CapabilityDelta)


def test_declared_spec_free_change(tmp_path: Path) -> None:
    change = _change(tmp_path, None, "schema: spec-driven\nskip_specs: true\n")

    assert declares_skip_specs(change)
    assert not (change / "specs").exists()


@pytest.mark.parametrize(
    "metadata", ["schema: spec-driven\n", "skip_specs: false\n", "skip_specs: 'true'\n", "- x\n"]
)
def test_no_declaration(tmp_path: Path, metadata: str) -> None:
    assert not declares_skip_specs(_change(tmp_path, None, metadata))


def test_merged_updates_are_confirmed(tmp_path: Path) -> None:
    confirmation = confirm_spec_updates(_change(tmp_path), _specs(tmp_path, BASE_MERGED))

    assert confirmation.confirmed
    assert not confirmation.not_applicable
    assert confirmation.capabilities == ("demo",)


def test_trimmed_trailing_whitespace_still_confirms(tmp_path: Path) -> None:
    trimmed = "\n".join(line.rstrip() for line in BASE_MERGED.split("\n"))
    assert trimmed != BASE_MERGED

    assert confirm_spec_updates(_change(tmp_path), _specs(tmp_path, trimmed)).confirmed


def test_unmerged_base_names_each_requirement(tmp_path: Path) -> None:
    confirmation = confirm_spec_updates(_change(tmp_path), _specs(tmp_path, BASE_BEFORE))

    assert not confirmation.confirmed
    assert {(problem.capability, problem.requirement) for problem in confirmation.problems} == {
        ("demo", "Echo"),
        ("demo", "Bravo"),
        ("demo", "Charlie"),
        ("demo", "Delta"),
        ("demo", "Foxtrot"),
    }
    assert any("differs" in problem.reason for problem in confirmation.problems)


def test_added_requirement_twice_is_unconfirmed(tmp_path: Path) -> None:
    doubled = BASE_MERGED + "\n### Requirement: Echo\nThe system SHALL do echo.\n"

    confirmation = confirm_spec_updates(_change(tmp_path), _specs(tmp_path, doubled))

    assert [problem.requirement for problem in confirmation.problems] == ["Echo"]
    assert "2 times" in confirmation.problems[0].reason


def test_missing_base_spec_is_unconfirmed(tmp_path: Path) -> None:
    confirmation = confirm_spec_updates(_change(tmp_path), _specs(tmp_path, None))

    assert [problem.describe() for problem in confirmation.problems] == [
        "demo: spec.md does not exist"
    ]


def test_spec_free_change_is_not_applicable(tmp_path: Path) -> None:
    change = _change(tmp_path, None, "schema: spec-driven\nskip_specs: true\n")

    confirmation = confirm_spec_updates(change, _specs(tmp_path, None))

    assert confirmation.confirmed
    assert confirmation.not_applicable


def test_missing_delta_without_declaration_fails(tmp_path: Path) -> None:
    confirmation = confirm_spec_updates(_change(tmp_path, None), _specs(tmp_path, None))

    assert not confirmation.confirmed
    assert "does not declare `skip_specs: true`" in confirmation.problems[0].describe()

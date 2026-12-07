"""``docs/release.md`` lists every release precondition with evidence that exists."""

import re
from typing import Final

from tests.fixtures.documents import Section, inline_code, sections, tables
from tests.fixtures.references import (
    REPOSITORY,
    is_test_reference,
    missing_file,
    missing_test,
)

RELEASE: Final = REPOSITORY / "docs" / "release.md"
PRECONDITIONS: Final = (
    "Package name",
    "License",
    "Compatibility matrix",
    "Security checks",
    "Dependency audit",
    "Acceptance audit",
    "Specification review",
    "Clean-environment installation",
    "Minimum dependency versions",
)
DECISIONS: Final = (
    "Confirm the MIT license",
    "Trademark check of the name",
    "Publish, tag and create a release",
)
RESULT_WORDS: Final = ("HTTP 404", "no known vulnerabilities", " passed")
STEPS: Final = ("name lookup", "uv build", "Upload", "Tag")


def release_problems(text: str) -> list[str]:
    found = sections(text)
    preconditions = found.get("Preconditions")
    if preconditions is None:
        return ["the document has no preconditions section"]
    problems: list[str] = []
    rows = {row[0]: row for table in tables(preconditions.body) for row in table[1:]}
    for name in PRECONDITIONS:
        row = rows.get(name)
        if row is None:
            problems.append(f"the precondition {name!r} has no entry")
            continue
        if row[1] == "verified":
            references = [code for code in inline_code(row[2]) if "/" in code or "." in code]
            if "below" in row[2]:
                problems += _dated_result_problems(name, found.get(name))
            elif not references:
                problems.append(f"the precondition {name!r} names no evidence")
            for reference in references:
                problem = (
                    missing_test(reference)
                    if is_test_reference(reference)
                    else missing_file(reference.split(" ")[0])
                )
                if problem is not None:
                    problems.append(f"{name}: {problem}")
    decisions = found.get("Owner decisions")
    listed = (
        set() if decisions is None else {row[0] for t in tables(decisions.body) for row in t[1:]}
    )
    problems += [f"the open decision {d!r} has no entry" for d in DECISIONS if d not in listed]
    steps = found.get("Release steps")
    if steps is None or not all(step in steps.body for step in STEPS):
        problems.append("the release steps are missing")
    return problems


def _dated_result_problems(name: str, section: Section | None) -> list[str]:
    """A result "below" is the precondition's own section, with a date and the observed result."""
    if section is None:
        return [f"the precondition {name!r} refers to a result below that has no section"]
    if re.search(r"\b\d{4}-\d{2}-\d{2}\b", section.body) is None:
        return [f"the result of {name!r} has no date"]
    if not any(word in section.body for word in RESULT_WORDS):
        return [f"the result of {name!r} does not state what was observed"]
    return []


def test_release_document_lists_every_precondition_with_existing_evidence() -> None:
    assert release_problems(RELEASE.read_text(encoding="utf-8")) == []


def test_a_missing_precondition_or_decision_is_named() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    altered = text.replace("| Dependency audit | verified |", "| Audit | verified |").replace(
        "| Trademark check of the name |", "| Name check |"
    )

    assert release_problems(altered) == [
        "the precondition 'Dependency audit' has no entry",
        "the open decision 'Trademark check of the name' has no entry",
    ]


def test_evidence_that_does_not_exist_is_named() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    altered = text.replace(
        "test_init_and_doctor_in_a_fresh_openspec_repository", "test_renamed", 1
    ).replace("`docs/compatibility.md`", "`docs/missing.md`", 1)

    assert release_problems(altered) == [
        "Compatibility matrix: docs/missing.md does not exist",
        "Clean-environment installation: tests/contract/test_clean_install.py has no test "
        "test_renamed",
    ]


def test_a_dated_result_without_its_observation_is_named() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    start = text.index("## Minimum dependency versions")
    end = text.index("## Owner decisions")
    altered = text[:start] + "## Minimum dependency versions\n\nTo be run.\n\n" + text[end:]

    assert release_problems(altered) == ["the result of 'Minimum dependency versions' has no date"]

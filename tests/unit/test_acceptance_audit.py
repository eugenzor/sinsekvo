"""``docs/acceptance.md`` maps every acceptance scenario to evidence that exists."""

from tests.fixtures.acceptance import (
    ACCEPTANCE,
    audit_problems,
    parse,
    passed_checks,
    specification_scenarios,
)
from tests.fixtures.documents import SMOKE_SUMMARY, SPECIFICATION

RECORD = "docs/smoke/2026-12-07-claude-code/summary.md"


def _document() -> str:
    return ACCEPTANCE.read_text(encoding="utf-8")


def _row_line(scenario_id: str) -> str:
    (line,) = [line for line in _document().splitlines() if line.startswith(f"| {scenario_id} |")]
    return line


def test_acceptance_matrix_is_complete() -> None:
    assert audit_problems(_document()) == []


def test_the_specification_defines_48_scenarios_in_order() -> None:
    scenarios = specification_scenarios(SPECIFICATION.read_text(encoding="utf-8"))

    assert [scenario_id for scenario_id, _ in scenarios] == [f"AC-{n:02}" for n in range(1, 49)]
    _, rows = parse(_document())
    assert [(row.scenario_id, row.scenario) for row in rows] == scenarios


def test_scenario_without_a_row_is_named() -> None:
    altered = _document().replace(_row_line("AC-17") + "\n", "")

    assert audit_problems(altered) == ["AC-17 has no row"]


def test_scenario_added_to_the_specification_is_named() -> None:
    scenarios = specification_scenarios(SPECIFICATION.read_text(encoding="utf-8"))

    problems = audit_problems(_document(), [*scenarios, ("AC-49", "A new scenario")])

    assert problems == ["AC-49 has no row"]


def test_renamed_test_is_named() -> None:
    _, rows = parse(_document())
    reference = next(r.path for r in rows[0].evidence if r.check is None)
    file, _, name = reference.partition("::")

    altered = _document().replace(reference, f"{file}::{name}_renamed", 1)

    assert audit_problems(altered) == [f"AC-01: {file} has no test {name}_renamed"]


def test_reference_to_a_missing_file_is_named() -> None:
    _, rows = parse(_document())
    reference = next(r.path for r in rows[4].evidence if r.check is None)
    _, _, name = reference.partition("::")

    altered = _document().replace(reference, f"tests/unit/test_gone.py::{name}", 1)

    assert audit_problems(altered) == [
        "AC-05: the test file tests/unit/test_gone.py does not exist"
    ]


def test_record_check_that_the_summary_does_not_list_as_passed_is_named() -> None:
    line = _row_line("AC-02")
    assert RECORD in line
    check = next(c for c in passed_checks(SMOKE_SUMMARY) if f'"{c}"' in line)

    altered = _document().replace(f'"{check}"', '"explore: the session read minds"', 1)

    assert audit_problems(altered) == [
        f'AC-02: {RECORD} does not list the check "explore: the session read minds" as passed'
    ]


def test_row_without_evidence_is_named() -> None:
    line = _row_line("AC-30")
    cells = line.split(" | ")
    altered = _document().replace(line, " | ".join([*cells[:2], "none", *cells[3:]]))

    assert audit_problems(altered) == ["AC-30: the row names no evidence"]


def test_real_agent_scenarios_cite_the_session_record() -> None:
    _, rows = parse(_document())
    by_id = {row.scenario_id: row for row in rows}

    for scenario_id in ("AC-02", "AC-04", "AC-23", "AC-36"):
        assert any(r.check is not None for r in by_id[scenario_id].evidence), scenario_id
    for scenario_id in ("AC-02", "AC-20", "AC-23", "AC-36"):
        assert by_id[scenario_id].limits, scenario_id
    assert "effort" in by_id["AC-23"].limits
    assert "effort" in by_id["AC-36"].limits

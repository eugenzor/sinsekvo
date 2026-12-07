"""The acceptance audit ``docs/acceptance.md`` and the checks that keep it true.

The document has one table with the columns ``ID``, ``Scenario``, ``Evidence``
and ``Limits``. An evidence cell lists references separated by ``<br>``:

- a test, as inline code ``tests/<path>.py::<test>``;
- a record check, as inline code naming a stored ``summary.md`` followed by the
  check's text in double quotes, exactly as the summary's ``Checks`` table
  states it.

:func:`audit_problems` compares the document with the scenario table of the
specification and resolves every reference.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from tests.fixtures.documents import SPECIFICATION, sections, tables
from tests.fixtures.references import REPOSITORY, is_test_reference, missing_test

ACCEPTANCE: Final = REPOSITORY / "docs" / "acceptance.md"
COLUMNS: Final = ["ID", "Scenario", "Evidence", "Limits"]
SPEC_SECTION: Final = "16. Test strategy and MVP acceptance"


@dataclass(frozen=True)
class Reference:
    """One piece of evidence: a test, or a check of a stored record."""

    path: str
    check: str | None = None


@dataclass(frozen=True)
class Row:
    scenario_id: str
    scenario: str
    evidence: tuple[Reference, ...]
    limits: str


def specification_scenarios(text: str) -> list[tuple[str, str]]:
    """The ID and scenario of every row of the specification's acceptance table."""
    section = sections(text).get(SPEC_SECTION)
    assert section is not None, "the specification has no acceptance section"
    (table,) = tables(section.body)
    return [(row[0], row[1]) for row in table[1:]]


def _reference(part: str) -> Reference | None:
    text = part.strip()
    if not text.startswith("`"):
        return None
    end = text.find("`", 1)
    if end < 0:
        return None
    path = text[1:end]
    rest = text[end + 1 :]
    if path.endswith(".md") and '"' in rest:
        start = rest.index('"')
        stop = rest.find('"', start + 1)
        return Reference(path, rest[start + 1 : stop] if stop > start else rest[start + 1 :])
    return Reference(path)


def parse(text: str) -> tuple[list[str], list[Row]]:
    """The header and the rows of the document's acceptance table."""
    found = tables(text)
    if not found:
        return [], []
    header, *body = found[0]
    rows = []
    for cells in body:
        cells = [*cells, "", "", "", ""][:4]
        references = tuple(
            reference
            for part in cells[2].split("<br>")
            if (reference := _reference(part)) is not None
        )
        rows.append(Row(cells[0].strip(), cells[1].strip(), references, cells[3].strip()))
    return header, rows


def passed_checks(summary: Path) -> set[str]:
    """The checks a stored summary lists with the result ``passed``."""
    checks = sections(summary.read_text(encoding="utf-8")).get("Checks")
    if checks is None:
        return set()
    return {row[1] for table in tables(checks.body) for row in table[1:] if row[0] == "passed"}


def _reference_problem(row: Row, reference: Reference, root: Path) -> str | None:
    if reference.check is not None:
        summary = root / reference.path
        if not reference.path.startswith("docs/smoke/") or not summary.is_file():
            return f"{row.scenario_id}: the record {reference.path} does not exist"
        if reference.check not in passed_checks(summary):
            return (
                f"{row.scenario_id}: {reference.path} does not list the check "
                f'"{reference.check}" as passed'
            )
        return None
    if not is_test_reference(reference.path):
        return f"{row.scenario_id}: `{reference.path}` is neither a test nor a record check"
    problem = missing_test(reference.path, root)
    return None if problem is None else f"{row.scenario_id}: {problem}"


def audit_problems(
    text: str,
    scenarios: Sequence[tuple[str, str]] | None = None,
    root: Path = REPOSITORY,
) -> list[str]:
    """What is wrong with the acceptance document ``text``."""
    if scenarios is None:
        scenarios = specification_scenarios(SPECIFICATION.read_text(encoding="utf-8"))
    header, rows = parse(text)
    problems = []
    if header != COLUMNS:
        problems.append(f"the table's columns are {header}, not {COLUMNS}")
    documented = [row.scenario_id for row in rows]
    expected = [scenario_id for scenario_id, _ in scenarios]
    problems += [f"{s} has no row" for s in expected if s not in documented]
    problems += [
        f"{s} is not a scenario of the specification" for s in documented if s not in expected
    ]
    if [s for s in documented if s in expected] != [s for s in expected if s in documented]:
        problems.append("the rows are not in the order of the specification")
    texts = dict(scenarios)
    for row in rows:
        if row.scenario_id in texts and row.scenario != texts[row.scenario_id]:
            problems.append(f"{row.scenario_id}: the scenario differs from the specification")
        if not row.evidence:
            problems.append(f"{row.scenario_id}: the row names no evidence")
        for reference in row.evidence:
            problem = _reference_problem(row, reference, root)
            if problem is not None:
                problems.append(problem)
    return problems

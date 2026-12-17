"""The plan corpus: every fixture file yields exactly what its table entry says."""

import pytest

from sinsekvo.plans.diagnostics import ALL_CODES
from tests.fixtures.plan_corpus import (
    CORPUS_PLAN_ID,
    DIRECTORY_ONLY_CODES,
    INVALID,
    INVALID_DIR,
    VALID,
    VALID_DIR,
    invalid_plan,
    valid_plan,
)
from tests.fixtures.plans import parse

PATH = f"sinsekvo/plans/{CORPUS_PLAN_ID}/plan.md"
TEXT_INVALID = sorted(name for name in INVALID if not name.startswith("encoding-"))


def _with_line_ending(data: bytes, ending: bytes) -> bytes:
    """``data`` with every line ending, LF or CRLF, replaced by ``ending``."""
    return data.replace(b"\r\n", b"\n").replace(b"\n", ending)


def test_every_corpus_file_has_a_table_entry_and_every_entry_a_file() -> None:
    assert sorted(path.name for path in INVALID_DIR.iterdir()) == sorted(INVALID)
    assert sorted(path.name for path in VALID_DIR.iterdir()) == sorted(VALID)
    assert not set(INVALID) & set(VALID)


@pytest.mark.parametrize("name", sorted(INVALID))
def test_invalid_plan_yields_exactly_its_diagnostics(name: str) -> None:
    parsed = parse(invalid_plan(name))

    assert [(item.code, item.line) for item in parsed.diagnostics] == list(INVALID[name])
    assert parsed.plan is None
    assert all(item.severity == "error" and item.path == PATH for item in parsed.diagnostics)
    assert all(item.message for item in parsed.diagnostics)


@pytest.mark.parametrize("name", sorted(VALID))
def test_valid_plan_yields_its_items_without_diagnostics(name: str) -> None:
    parsed = parse(valid_plan(name))

    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert parsed.plan.plan_id == CORPUS_PLAN_ID
    assert tuple((item.id, item.checked) for item in parsed.plan.items) == VALID[name]


@pytest.mark.parametrize("ending", [b"\r\n", b"\r"], ids=["crlf", "cr"])
@pytest.mark.parametrize("name", TEXT_INVALID)
def test_line_endings_do_not_change_codes_or_lines(name: str, ending: bytes) -> None:
    parsed = parse(_with_line_ending(invalid_plan(name), ending))

    assert [(item.code, item.line) for item in parsed.diagnostics] == list(INVALID[name])


@pytest.mark.parametrize("ending", [b"\r\n", b"\r"], ids=["crlf", "cr"])
@pytest.mark.parametrize("name", sorted(VALID))
def test_valid_plan_keeps_items_and_lines_with_other_line_endings(name: str, ending: bytes) -> None:
    original = parse(valid_plan(name)).plan
    converted = parse(_with_line_ending(valid_plan(name), ending))

    assert original is not None
    assert converted.diagnostics == ()
    assert converted.plan is not None
    assert [
        (item.id, item.line, item.checked, item.depends_on) for item in converted.plan.items
    ] == [(item.id, item.line, item.checked, item.depends_on) for item in original.items]


def _mixed_line_endings(data: bytes) -> bytes:
    """LF, CRLF and lone CR in turn; a CR never directly before an empty line's LF."""
    lines = data.split(b"\n")
    mixed = bytearray()
    for index, line in enumerate(lines[:-1]):
        if index % 3 == 2 and lines[index + 1]:
            mixed += line + b"\r"
        else:
            mixed += line + (b"\r\n" if index % 2 else b"\n")
    return bytes(mixed)


def test_mixed_line_endings_are_accepted() -> None:
    mixed = _mixed_line_endings(valid_plan("minimal.md"))

    parsed = parse(mixed)

    assert {mixed.count(b"\r\n") > 0, mixed.count(b"\r") > mixed.count(b"\r\n")} == {True}
    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert [item.line for item in parsed.plan.items] == [17, 33]
    assert [mixed[item.marker_offset - 3 : item.marker_offset] for item in parsed.plan.items] == [
        b"- [",
        b"- [",
    ]


def test_every_code_a_single_file_can_trigger_is_produced_by_a_fixture() -> None:
    produced = {code for expected in INVALID.values() for code, _ in expected}

    assert produced == set(ALL_CODES) - DIRECTORY_ONLY_CODES


@pytest.mark.parametrize("name", sorted(INVALID))
def test_diagnostics_are_identical_across_runs(name: str) -> None:
    data = invalid_plan(name)

    assert parse(data).diagnostics == parse(data).diagnostics

"""Identity, uniqueness and dependency rules."""

import pytest

from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import Diagnostic
from sinsekvo.plans.rules import (
    DependencyProblem,
    dependency_problems,
    is_canonical_revision,
    later_duplicates,
)
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plans import ItemSpec, chained_items, parse, render_plan


def _only(name: str) -> Diagnostic:
    (found,) = parse(invalid_plan(name)).diagnostics
    return found


@pytest.mark.parametrize("text", ["1", "2", "10", "999999999999999999"])
def test_canonical_revisions(text: str) -> None:
    assert is_canonical_revision(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "0",
        "-1",
        "+1",
        "1.5",
        "01",
        "one",
        " 1",
        "1 ",
        "\N{ARABIC-INDIC DIGIT ONE}",
        "\N{SUPERSCRIPT TWO}",
    ],
)
def test_non_canonical_revisions(text: str) -> None:
    assert not is_canonical_revision(text)


@pytest.mark.parametrize("digits", [19, 30, 4301, 5000])
def test_revision_longer_than_eighteen_digits_is_invalid(digits: int) -> None:
    revision = "9" * digits
    assert not is_canonical_revision(revision)

    parsed = parse(
        render_plan("demo", chained_items(1)).replace(
            b"Revision: 1", f"Revision: {revision}".encode()
        )
    )

    assert [(item.code, item.line) for item in parsed.diagnostics] == [(codes.REVISION_INVALID, 5)]
    assert "at most 18 digits" in parsed.diagnostics[0].message


def test_largest_accepted_revision_reaches_the_model() -> None:
    data = render_plan("demo", chained_items(1)).replace(
        b"Revision: 1", b"Revision: 999999999999999999"
    )

    parsed = parse(data)

    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert parsed.plan.revision == 999_999_999_999_999_999


def test_later_duplicates_point_at_the_first_occurrence() -> None:
    assert later_duplicates(["a", "b", "a", None, "b", "a", None]) == {2: 0, 4: 1, 5: 0}
    assert later_duplicates(["a", "b"]) == {}


def test_valid_chain_has_no_problem() -> None:
    assert dependency_problems(["001", "002", "003"], [(), ("001",), ("001", "002")]) == []


def test_unknown_dependency() -> None:
    assert dependency_problems(["001", "002"], [(), ("999",)]) == [
        DependencyProblem("unknown", 1, ("999",))
    ]


def test_forward_dependency_alone_is_not_a_cycle() -> None:
    assert dependency_problems(["001", "002"], [("002",), ()]) == [
        DependencyProblem("forward", 0, ("002",))
    ]


def test_self_reference_is_reported_as_a_cycle_only() -> None:
    assert dependency_problems(["001", "002"], [(), ("002",)]) == [
        DependencyProblem("cycle", 1, ("002",))
    ]


def test_two_item_cycle_reports_the_forward_edge_and_the_cycle() -> None:
    assert dependency_problems(["001", "002"], [("002",), ("001",)]) == [
        DependencyProblem("forward", 0, ("002",)),
        DependencyProblem("cycle", 0, ("001", "002")),
    ]


def test_three_item_cycle_names_every_member_in_document_order() -> None:
    problems = dependency_problems(["001", "002", "003"], [("003",), ("001",), ("002",)])

    assert problems == [
        DependencyProblem("forward", 0, ("003",)),
        DependencyProblem("cycle", 0, ("001", "002", "003")),
    ]


def test_separate_cycles_are_reported_separately() -> None:
    problems = dependency_problems(["a", "b", "c", "d", "e"], [("b",), ("a",), (), ("e",), ("d",)])

    assert [problem for problem in problems if problem.kind == "cycle"] == [
        DependencyProblem("cycle", 0, ("a", "b")),
        DependencyProblem("cycle", 3, ("d", "e")),
    ]


def test_repeated_dependency_is_reported_once() -> None:
    assert dependency_problems(["001", "002"], [(), ("001", "001", "001")]) == [
        DependencyProblem("duplicate", 1, ("001",))
    ]


def test_malformed_or_missing_dependency_lists_are_skipped() -> None:
    assert dependency_problems(["001", None, "003"], [None, ("001",), ("001",)]) == []


def test_long_chain_is_checked_without_recursion() -> None:
    count = 5000
    item_ids = [f"i{index}" for index in range(count)]
    listed = [(f"i{index + 1}",) if index + 1 < count else ("i0",) for index in range(count)]

    problems = dependency_problems(item_ids, listed)

    cycles = [problem for problem in problems if problem.kind == "cycle"]
    assert len(cycles) == 1
    assert cycles[0].index == 0
    assert len(cycles[0].item_ids) == count


def test_plan_id_mismatch_names_both_identifiers() -> None:
    found = _only("plan-id-mismatch.md")

    assert (found.code, found.line) == (codes.ID_MISMATCH, 3)
    assert "`other`" in found.message
    assert "`demo`" in found.message


def test_plan_id_is_not_compared_when_no_directory_name_is_given() -> None:
    from sinsekvo.plans.models import parse_plan

    parsed = parse_plan(invalid_plan("plan-id-mismatch.md"), plan_id=None, path="plan.md")

    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert parsed.plan.plan_id == "other"


def test_unsupported_schema_version_names_the_supported_one() -> None:
    assert "the supported version is 2" in _only("schema-version-3.md").message


def test_duplicate_change_id_names_the_first_item() -> None:
    found = _only("change-id-duplicate.md")

    assert "item `001`" in found.message
    assert "line 17" in found.message


def test_duplicate_item_id_names_the_first_line() -> None:
    assert "line 17" in _only("item-id-duplicate.md").message


def test_cycle_message_names_the_items_of_the_cycle() -> None:
    two = parse(invalid_plan("dependency-cycle-two.md")).diagnostics
    three = parse(invalid_plan("dependency-cycle-three.md")).diagnostics

    assert "`001`, `002`" in two[0].message
    assert "`001`, `002`, `003`" in three[0].message
    assert "`002` depends on itself" in _only("dependency-self.md").message


def test_several_rule_violations_are_all_reported() -> None:
    items = [
        ItemSpec("001", "sv-demo-001-a", depends_on=("003",)),
        ItemSpec("001", "sv-demo-001-a", depends_on=("999",)),
        ItemSpec("003", "Bad_ID", depends_on=("001", "001")),
    ]

    parsed = parse(render_plan("other", items, schema_version="9"))

    assert sorted(item.code for item in parsed.diagnostics) == sorted(
        [
            codes.ID_MISMATCH,
            codes.SCHEMA_VERSION_UNSUPPORTED,
            codes.DEPENDENCY_FORWARD,
            codes.DEPENDENCY_CYCLE,
            codes.ITEM_ID_DUPLICATE,
            codes.CHANGE_ID_DUPLICATE,
            codes.DEPENDENCY_UNKNOWN,
            codes.CHANGE_ID_INVALID,
            codes.DEPENDENCY_DUPLICATE,
        ]
    )


def test_chained_plan_of_many_items_is_valid() -> None:
    parsed = parse(render_plan("demo", chained_items(40)))

    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert parsed.plan.items[39].depends_on == ("039",)

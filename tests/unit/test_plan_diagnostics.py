"""Plan diagnostics: codes, ordering and rendering."""

from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import (
    ALL_CODES,
    Diagnostic,
    DiagnosticCollector,
    has_errors,
    sort_diagnostics,
)

PATH = "sinsekvo/plans/demo/plan.md"


def _constants() -> dict[str, str]:
    return {
        name: value
        for name, value in vars(codes).items()
        if name.isupper() and isinstance(value, str)
    }


def test_no_two_code_constants_share_a_value() -> None:
    constants = _constants()

    assert len(set(constants.values())) == len(constants)
    assert all(value.startswith("plan.") for value in constants.values())


def test_every_constant_is_listed_once_in_all_codes() -> None:
    assert sorted(ALL_CODES) == sorted(_constants().values())
    assert len(set(ALL_CODES)) == len(ALL_CODES)


def test_diagnostics_are_ordered_by_line_then_code_path_and_message() -> None:
    unordered = [
        Diagnostic("plan.b", "error", "second", PATH, 7),
        Diagnostic("plan.a", "error", "z", PATH, 7),
        Diagnostic("plan.a", "error", "a", PATH, 7),
        Diagnostic("plan.z", "error", "early", PATH, 2),
        Diagnostic("plan.z", "warning", "no line", PATH, None),
        Diagnostic("plan.a", "error", "a", "sinsekvo/plans/alpha/plan.md", 7),
    ]

    ordered = sort_diagnostics(unordered)

    assert [(item.line, item.code, item.path, item.message) for item in ordered] == [
        (None, "plan.z", PATH, "no line"),
        (2, "plan.z", PATH, "early"),
        (7, "plan.a", "sinsekvo/plans/alpha/plan.md", "a"),
        (7, "plan.a", PATH, "a"),
        (7, "plan.a", PATH, "z"),
        (7, "plan.b", PATH, "second"),
    ]


def test_ordering_does_not_depend_on_the_order_of_discovery() -> None:
    found = [
        Diagnostic(f"plan.{name}", "error", "m", PATH, line)
        for name, line in zip("cab", (3, 1, 2), strict=True)
    ]

    assert sort_diagnostics(found) == sort_diagnostics(reversed(found))


def test_a_warning_alone_leaves_a_result_valid() -> None:
    collector = DiagnosticCollector(PATH)
    collector.warning(codes.COLLISION_UNVERIFIED, "another plan is unreadable")

    assert not collector.has_errors
    assert not has_errors(collector.sorted())

    collector.error(codes.TITLE_MISSING, "no title", 1)

    assert collector.has_errors
    assert has_errors(collector.sorted())


def test_collector_stamps_its_path_and_keeps_foreign_diagnostics() -> None:
    collector = DiagnosticCollector(PATH)
    collector.error(codes.GOAL_EMPTY, "empty", 7)
    foreign = Diagnostic(
        codes.COMPANION_ESCAPES, "error", "escapes", "sinsekvo/plans/demo/proposal.md"
    )
    collector.extend([foreign])

    assert collector.sorted() == (
        foreign,
        Diagnostic(codes.GOAL_EMPTY, "error", "empty", PATH, 7),
    )


def test_json_rendering_carries_code_severity_message_path_and_line() -> None:
    located = Diagnostic(codes.GOAL_EMPTY, "error", "`## Goal` has no content", PATH, 7)
    unlocated = Diagnostic(codes.FILE_MISSING, "error", "no plan.md", PATH)

    assert located.to_json() == {
        "code": "plan.goal.empty",
        "severity": "error",
        "message": "`## Goal` has no content",
        "path": PATH,
        "line": 7,
    }
    assert unlocated.to_json()["line"] is None


def test_text_rendering_shows_the_location_with_and_without_a_line() -> None:
    located = Diagnostic(codes.GOAL_EMPTY, "error", "empty", PATH, 7)
    unlocated = Diagnostic(codes.COLLISION_UNVERIFIED, "warning", "unverified", PATH)

    assert located.to_text() == f"  error    {PATH}:7  plan.goal.empty  empty"
    assert unlocated.to_text() == f"  warning  {PATH}  plan.collision.unverified  unverified"
    assert located.to_stderr() == f"error: [plan.goal.empty] {PATH}:7: empty"

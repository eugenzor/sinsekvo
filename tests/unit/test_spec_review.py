"""``docs/spec-review.md`` covers every numbered section of the specification."""

from tests.fixtures.spec_review import (
    README,
    REVIEW,
    SPECIFICATION,
    limitation_problems,
    parse_review,
    review_problems,
    specification_sections,
)


def _specification() -> str:
    return SPECIFICATION.read_text(encoding="utf-8")


def _review() -> str:
    return REVIEW.read_text(encoding="utf-8")


def _replace(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def test_sections_come_from_top_level_headings_only() -> None:
    sections = specification_sections(_specification())
    numbers = [number for number, _ in sections]

    assert len(sections) == 51
    assert numbers[:9] == ["1", "1.1", "1.2", "2", "2.1", "2.2", "3", "3.1", "3.1.1"]
    assert ("6.3.1", "Apply is the only start/continue workflow") in sections
    assert numbers[-1] == "20"
    # The example plan of 8.1 and the shell comments of 3.1.2 are inside fences.
    assert not [title for _, title in sections if title in ("Goal", "Items", "Prompt")]
    assert len(set(numbers)) == len(numbers)


def test_review_covers_every_section() -> None:
    assert review_problems(_specification(), _review()) == []


def test_every_mvp_section_is_implemented_or_a_recorded_deviation() -> None:
    review = parse_review(_review())

    by_design = sorted(
        row.number for row in review.rows if row.status == "not implemented by design"
    )
    assert by_design == ["18", "2.2"]
    assert review.deviations
    assert all(row.implementation for row in review.rows)


def test_section_without_a_row_is_named() -> None:
    altered = _replace(
        _review(),
        "| 6.5 | Archive initiative | implemented |",
        "| 6.6 | Archive initiative | implemented |",
    )

    problems = review_problems(_specification(), altered)

    assert "section 6.5 has no row" in problems
    assert "row 6.6 names no section of the specification" in problems


def test_new_section_of_the_specification_is_named() -> None:
    altered = _specification() + "\n## 21. Appendix\n\nText.\n"

    assert review_problems(altered, _review()) == ["section 21 has no row"]


def test_unknown_status_is_named() -> None:
    altered = _replace(
        _review(), "| 6.4 | Status and list | implemented |", "| 6.4 | Status and list | done |"
    )

    assert review_problems(_specification(), altered) == ["row 6.4: unknown status 'done'"]


def test_not_implemented_by_design_only_for_the_non_goals_and_extensions() -> None:
    altered = _replace(
        _review(),
        "| 6.4 | Status and list | implemented |",
        "| 6.4 | Status and list | not implemented by design |",
    )

    assert review_problems(_specification(), altered) == [
        "row 6.4: 'not implemented by design' is only for sections 2.2 and 18"
    ]


def test_non_goal_that_exists_is_a_deviation_of_a_row_that_stays_by_design() -> None:
    rows = {row.number: row for row in parse_review(_review()).rows}

    assert rows["2.2"].status == rows["18"].status == "not implemented by design"
    assert rows["2.2"].deviations == rows["18"].deviations == ("DEV-31",)
    # In every other row a named deviation still needs the status that says so.
    altered = _replace(
        _review(),
        "Specs: `plan-status`, `plan-listing`. | — |",
        "Specs: `plan-status`, `plan-listing`. | DEV-31 |",
    )
    assert review_problems(_specification(), altered) == [
        "row 6.4: 'implemented with deviation' exactly when deviations are named"
    ]


def test_commits_and_the_archive_model_are_recorded_deviations() -> None:
    review = parse_review(_review())
    deviations = {deviation.id: deviation for deviation in review.deviations}
    referencing = {
        ident: sorted(row.number for row in review.rows if ident in row.deviations)
        for ident in ("DEV-31", "DEV-32")
    }

    assert referencing == {"DEV-31": ["12", "18", "2.2"], "DEV-32": ["12", "16", "19", "4.3"]}
    assert (deviations["DEV-31"].section, deviations["DEV-31"].user_visible) == ("2.2", "yes")
    assert (deviations["DEV-32"].section, deviations["DEV-32"].user_visible) == ("4.3", "yes")
    assert "`execution.auto_commit: false`" in deviations["DEV-31"].behavior
    assert "`sonnet` with effort `medium`" in deviations["DEV-32"].behavior


def test_unknown_deviation_is_named() -> None:
    altered = _replace(
        _review(),
        "| 6.4 | Status and list | implemented |",
        "| 6.4 | Status and list | implemented with deviation |",
    ).replace(
        "Specs: `plan-status`, `plan-listing`. | — |",
        "Specs: `plan-status`, `plan-listing`. | DEV-99 |",
    )

    assert review_problems(_specification(), altered) == [
        "row 6.4 names the unknown deviation DEV-99"
    ]


def test_unreferenced_deviation_is_named() -> None:
    altered = _replace(_review(), "| DEV-01, DEV-02 |", "| DEV-01 |")

    assert review_problems(_specification(), altered) == [
        "deviation DEV-02 is referenced by no row"
    ]


def test_deviation_without_its_reason_is_named() -> None:
    review = _review()
    start = review.index("| DEV-15 | 12 |")
    end = review.index("\n", start)
    cells = review[start:end].split(" | ")
    cells[4] = ""
    altered = review[:start] + " | ".join(cells) + review[end:]

    assert review_problems(_specification(), altered) == [
        "deviation DEV-15 lacks its wording, behavior, reason or origin"
    ]


def test_user_visible_deviations_are_known_limitations() -> None:
    assert limitation_problems(_review(), README.read_text(encoding="utf-8")) == []


def test_known_limitations_check_names_a_missing_deviation() -> None:
    visible = [d.id for d in parse_review(_review()).deviations if d.user_visible == "yes"]
    listed = "\n".join(f"- Limitation ({ident})." for ident in visible[1:])
    readme = f"# Sinsekvo\n\n## Known limitations\n\n{listed}\n\n## License\n\n{visible[0]}\n"

    assert limitation_problems(_review(), readme) == [
        f"{visible[0]} is user-visible but not among the known limitations of README.md"
    ]
    assert limitation_problems(_review(), "# Sinsekvo\n") == [
        "README.md has no section 'Known limitations'"
    ]

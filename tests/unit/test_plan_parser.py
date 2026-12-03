"""The plan grammar: outline, items, completion markers and prompts."""

import pytest

from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.models import Plan
from tests.fixtures.plan_corpus import invalid_plan, valid_plan
from tests.fixtures.plans import (
    EXAMPLE_PLAN_ID,
    ROOT_PLAN_ID,
    ItemSpec,
    fenced_prompts,
    parse,
    render_plan,
    root_plan,
    section_8_1_example,
)

COMPLETION_LINES = (b"- [ ] Complete", b"- [x] Complete")


def _plan(data: bytes, plan_id: str = "demo") -> Plan:
    parsed = parse(data, plan_id)
    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    return parsed.plan


def _message(name: str, code: str) -> str:
    (found,) = [item for item in parse(invalid_plan(name)).diagnostics if item.code == code]
    return found.message


def _line_at(data: bytes, offset: int) -> bytes:
    start = data.rfind(b"\n", 0, offset) + 1
    end = data.find(b"\n", offset)
    return data[start : end if end != -1 else len(data)].rstrip(b"\r")


# Document outline


def test_section_8_1_example_is_valid() -> None:
    plan = _plan(section_8_1_example(), EXAMPLE_PLAN_ID)

    assert plan.title == "Organization-based permissions"
    assert plan.plan_id == "organization-permissions"
    assert plan.schema_version == 2
    assert plan.revision == 1
    assert plan.goal == (
        "Isolate data and actions by organization membership while preserving existing workflows."
    )
    assert plan.criteria == (
        "Users cannot access resources in another organization.",
        "Organization administrators can manage memberships.",
        "Existing single-organization workflows continue to work.",
    )
    assert [(item.id, item.title, item.checked) for item in plan.items] == [
        ("001", "Organization data model", True),
        ("002", "Membership and authorization", False),
    ]
    assert [item.change_id for item in plan.items] == [
        "sv-organization-permissions-001-org-model",
        "sv-organization-permissions-002-memberships",
    ]
    assert [item.depends_on for item in plan.items] == [(), ("001",)]
    assert plan.items[1].criteria == (
        "Cross-organization access is denied.",
        "Membership management is restricted to organization administrators.",
    )


def test_section_8_1_prompts_equal_the_fenced_bytes() -> None:
    data = section_8_1_example()
    plan = _plan(data, EXAMPLE_PLAN_ID)

    expected = fenced_prompts(data)

    assert len(expected) == 2
    assert [item.prompt.encode("utf-8") for item in plan.items] == expected
    assert plan.items[0].prompt.startswith("Introduce the minimal data model")
    assert plan.items[0].prompt.endswith("inspect migration behavior.\n")


def test_root_plan_of_this_repository_is_valid() -> None:
    data = root_plan()
    plan = _plan(data, ROOT_PLAN_ID)

    assert [item.id for item in plan.items] == ["001", "002", "003", "004", "005", "006", "007"]
    assert [item.prompt.encode("utf-8") for item in plan.items] == fenced_prompts(data)
    assert all(_line_at(data, item.marker_offset) in COMPLETION_LINES for item in plan.items)


def test_missing_parts_are_named_in_the_message() -> None:
    assert "`## Acceptance criteria`" in _message(
        "section-missing-criteria.md", codes.SECTION_MISSING
    )
    assert "`- Revision: <value>`" in _message(
        "metadata-missing-revision.md", codes.METADATA_MISSING
    )
    assert "`- Depends on: <value>`" in _message(
        "field-missing-depends.md", codes.ITEM_FIELD_MISSING
    )
    assert "`#### Prompt`" in _message("item-section-missing-prompt.md", codes.ITEM_SECTION_MISSING)


def test_setext_headings_are_read_as_structure() -> None:
    plan = _plan(valid_plan("setext-headings.md"))

    assert plan.title == "Demo plan"
    assert plan.goal == "Deliver the demonstration."


def test_metadata_and_field_order_carry_no_meaning() -> None:
    plan = _plan(valid_plan("reordered-entries.md"))

    assert (plan.plan_id, plan.revision) == ("demo", 1)
    assert [(item.change_id, item.depends_on) for item in plan.items] == [
        ("sv-demo-001-first", ()),
        ("sv-demo-002-second", ("001",)),
    ]


def test_other_bullet_characters_are_accepted_outside_the_completion_line() -> None:
    plan = _plan(valid_plan("mixed-bullets.md"))

    assert plan.criteria == ("The demonstration works.",)
    assert plan.items[0].change_id == "sv-demo-001-first"
    assert plan.items[0].criteria == ("The first item is done.",)


# Goal and acceptance criteria


def test_goal_is_the_verbatim_source_of_its_section() -> None:
    plan = _plan(valid_plan("prose-and-lists.md"))

    assert plan.goal == (
        "Deliver the demonstration.\n"
        "\n"
        "- A list item in the goal\n"
        "\n"
        "  # Another title\n"
        "\n"
        "> ## A quoted heading\n"
        "\n"
        "##### A minor heading\n"
        "\n"
        "1. An ordered step."
    )


def test_reference_definitions_are_allowed_in_goal_and_criteria() -> None:
    plan = _plan(valid_plan("reference-definitions.md"))

    assert plan.goal == "Deliver the demonstration.\n\n[ref]: https://example.invalid/ref"
    assert plan.criteria == ("The demonstration works.",)


@pytest.mark.parametrize(
    "blank",
    ["\x0c", "\x0b", "\x1c", "\N{NO-BREAK SPACE}", "\N{LINE SEPARATOR}", "\N{EM SPACE} \x0c"],
    ids=["form-feed", "vertical-tab", "file-separator", "nbsp", "line-separator", "mixed"],
)
def test_goal_of_whitespace_that_markdown_reads_as_a_paragraph_is_empty(blank: str) -> None:
    data = valid_plan("minimal.md").replace(b"Deliver the demonstration.", blank.encode())

    parsed = parse(data)

    assert [(item.code, item.line) for item in parsed.diagnostics] == [(codes.GOAL_EMPTY, 7)]
    assert parsed.plan is None


def test_reference_definition_is_reported_once_per_run_of_lines() -> None:
    parsed = parse(invalid_plan("reference-after-prompt-fence.md"))

    assert [(item.code, item.line) for item in parsed.diagnostics] == [
        (codes.PROMPT_EXTRA_CONTENT, 49)
    ]
    assert "link reference definition" in parsed.diagnostics[0].message


def test_heading_nested_in_a_goal_list_item_is_content() -> None:
    parsed = parse(valid_plan("prose-and-lists.md"))

    assert parsed.diagnostics == ()
    assert parsed.plan is not None
    assert parsed.plan.title == "Demo plan"


def test_prose_and_several_lists_yield_criteria_in_document_order() -> None:
    plan = _plan(valid_plan("prose-and-lists.md"))

    assert plan.criteria == (
        "The first criterion holds.",
        "The second criterion holds.",
        "The third criterion holds.",
    )


def test_checkbox_like_criterion_is_a_criterion_and_not_a_marker() -> None:
    data = valid_plan("prose-and-lists.md")
    plan = _plan(data)
    item = plan.items[1]

    assert item.criteria == ("[ ] Complete", "A criterion that continues\non a second line.")
    assert item.checked is True
    assert data[item.marker_offset : item.marker_offset + 1] == b"x"


# Items


def test_items_keep_document_order_and_string_identifiers() -> None:
    plan = _plan(valid_plan("item-order.md"))

    assert [item.id for item in plan.items] == ["010", "002", "a-1"]
    assert [item.line for item in plan.items] == [17, 33, 49]
    assert plan.items[2].depends_on == ("010", "002")


def test_dependencies_keep_leading_zeroes() -> None:
    plan = _plan(valid_plan("dependency-chain.md"))

    assert [item.depends_on for item in plan.items] == [(), ("001",), ("001", "002")]


def test_newly_proposed_plan_has_every_item_unchecked() -> None:
    items = [ItemSpec(f"00{n}", f"sv-demo-00{n}-step") for n in (1, 2, 3)]

    plan = _plan(render_plan("demo", items))

    assert [item.checked for item in plan.items] == [False, False, False]


# Completion marker position


def test_marker_offsets_address_the_marker_byte_of_each_item() -> None:
    data = valid_plan("minimal.md")
    plan = _plan(data)

    first, second = plan.items
    assert data[first.marker_offset : first.marker_offset + 1] == b" "
    assert data[second.marker_offset : second.marker_offset + 1] == b"x"
    assert _line_at(data, first.marker_offset) == b"- [ ] Complete"
    assert _line_at(data, second.marker_offset) == b"- [x] Complete"
    assert data.count(b"\n", 0, first.marker_offset) + 1 == 19
    assert data.count(b"\n", 0, second.marker_offset) + 1 == 35


def test_multi_byte_characters_do_not_shift_marker_offsets() -> None:
    data = valid_plan("unicode.md")
    plan = _plan(data)

    assert plan.title == "Démonstration \N{EM DASH} план ✓"
    assert len(data) > len(data.decode("utf-8"))
    assert [data[item.marker_offset : item.marker_offset + 1] for item in plan.items] == [
        b" ",
        b"x",
    ]
    assert [_line_at(data, item.marker_offset) for item in plan.items] == list(COMPLETION_LINES)


@pytest.mark.parametrize("ending", [b"\r\n", b"\r"], ids=["crlf", "cr"])
def test_marker_offsets_follow_the_bytes_of_other_line_endings(ending: bytes) -> None:
    data = valid_plan("unicode.md").replace(b"\n", ending)
    plan = _plan(data)

    for item, state in zip(plan.items, (b" ", b"x"), strict=True):
        assert (
            data[item.marker_offset - 3 : item.marker_offset + 11] == b"- [" + state + b"] Complete"
        )


def test_legacy_markdown_plan_is_recognized_only_without_any_completion_line() -> None:
    legacy = parse(invalid_plan("legacy-no-checkboxes.md"))
    partial = parse(invalid_plan("completion-missing.md"))

    assert legacy.lacks_completion_markers is True
    assert partial.lacks_completion_markers is False
    assert "migration and review are required" in legacy.diagnostics[0].message
    assert [item.code for item in partial.diagnostics] == [codes.ITEM_COMPLETION_MISSING]


def test_unsupported_marker_message_states_the_accepted_form() -> None:
    message = _message("completion-uppercase.md", codes.ITEM_COMPLETION_UNSUPPORTED)

    assert "`- [ ] Complete` or `- [x] Complete`" in message


# Structure comes from blocks, never from fenced text


def test_structure_like_text_inside_a_prompt_is_literal() -> None:
    data = valid_plan("literal-prompt.md")
    plan = _plan(data)

    assert len(plan.items) == 2
    assert plan.items[0].prompt == (
        "## Items\n"
        "### 009 \N{EM DASH} Fake item\n"
        "- Change ID: sv-other-001-x\n"
        "- Depends on: 999\n"
        "- [ ] Complete\n"
        "# Title\n"
        "#### Prompt\n"
        "- Plan ID: other\n"
    )
    assert plan.items[0].change_id == "sv-demo-001-first"
    assert plan.items[0].depends_on == ()


def test_checkbox_like_text_in_a_prompt_is_not_a_marker() -> None:
    data = valid_plan("literal-prompt.md")
    plan = _plan(data)
    lines = data.split(b"\n")

    assert lines.count(b"- [ ] Complete") == 2
    assert [data.count(b"\n", 0, item.marker_offset) + 1 for item in plan.items] == [19, 42]
    assert lines[18] == b"- [ ] Complete"
    assert lines[33] == b"- [ ] Complete"
    assert plan.items[0].prompt.encode() in data


def test_duplicated_field_outside_the_fence_is_counted_without_the_prompt_text() -> None:
    parsed = parse(invalid_plan("field-duplicate-with-prompt-text.md"))

    assert [(item.code, item.line) for item in parsed.diagnostics] == [
        (codes.ITEM_FIELD_DUPLICATE, 21)
    ]


# Prompt fence and verbatim extraction


def test_prompt_keeps_indentation_blank_lines_trailing_spaces_and_shell_syntax() -> None:
    plan = _plan(valid_plan("whitespace-prompt.md"))

    assert plan.items[0].prompt == (
        "\tIndented with a tab.\n"
        "    Indented with four spaces.\n"
        "Trailing spaces.   \n"
        "\n"
        "\n"
        "$HOME $(whoami) {{name}}\n"
    )


def test_crlf_plan_keeps_crlf_in_every_prompt_line() -> None:
    data = valid_plan("whitespace-prompt.md").replace(b"\n", b"\r\n")
    plan = _plan(data)

    prompt = plan.items[0].prompt

    assert prompt == (
        "\tIndented with a tab.\r\n"
        "    Indented with four spaces.\r\n"
        "Trailing spaces.   \r\n"
        "\r\n"
        "\r\n"
        "$HOME $(whoami) {{name}}\r\n"
    )
    assert prompt.encode() in data
    assert plan.items[1].prompt == "Implement the second item.\r\n"


def test_prompt_of_a_file_without_final_newline_ends_before_the_closing_delimiter() -> None:
    plan = _plan(valid_plan("no-final-newline.md"))

    assert plan.items[1].prompt == "Implement the second item.\n"


def test_unclosed_fence_reports_that_later_items_were_not_read() -> None:
    message = _message("prompt-unclosed.md", codes.PROMPT_UNCLOSED)

    assert "never closed" in message
    assert "was not read" in message


def test_nothing_after_an_early_closing_line_becomes_prompt_text() -> None:
    parsed = parse(invalid_plan("prompt-closing-fence-inside.md"))

    assert parsed.plan is None
    assert parsed.outline is not None
    assert parsed.outline.items[1].prompt == "First part.\n"
    assert all("rephrase" in item.message for item in parsed.diagnostics)


def test_closing_fence_missing_in_the_middle_swallows_text_up_to_the_next_delimiter() -> None:
    lines = valid_plan("minimal.md").split(b"\n")
    del lines[30]

    plan = _plan(b"\n".join(lines))

    assert [item.id for item in plan.items] == ["001"]
    assert "### 002 \N{EM DASH} Second item" in plan.items[0].prompt


# Encoding


@pytest.mark.parametrize("name", ["encoding-bom.md", "encoding-nul.md", "encoding-invalid-utf8.md"])
def test_undecodable_file_yields_one_diagnostic_and_no_outline(name: str) -> None:
    parsed = parse(invalid_plan(name))

    assert [item.code for item in parsed.diagnostics] == [codes.FILE_ENCODING]
    assert parsed.outline is None
    assert parsed.plan is None

"""The ``Stages`` section of a checked item: accepted, located and never interpreted."""

from dataclasses import replace

import pytest

from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.models import Plan
from tests.fixtures.plan_corpus import valid_plan
from tests.fixtures.plans import STAGES_LINES, ItemSpec, chained_items, parse, render_plan


def _items(stages: tuple[str, ...] | None = STAGES_LINES, *, index: int = 1) -> list[ItemSpec]:
    """Three chained items, the first two checked; item ``index`` holds ``stages``."""
    items = [replace(item, checked=number < 2) for number, item in enumerate(chained_items(3))]
    items[index] = replace(items[index], stages=stages)
    return items


def _plan(data: bytes) -> Plan:
    parsed = parse(data)
    assert parsed.diagnostics == (), parsed.diagnostics
    assert parsed.plan is not None
    return parsed.plan


def _summary(plan: Plan) -> list[tuple[object, ...]]:
    return [
        (
            item.id,
            item.title,
            item.checked,
            item.change_id,
            item.depends_on,
            item.criteria,
            item.prompt,
            item.line,
        )
        for item in plan.items
    ]


def _cut(data: bytes, plan: Plan) -> bytes:
    """``data`` without the recorded ``Stages`` ranges."""
    kept = bytearray()
    position = 0
    for item in plan.items:
        if item.stages_range is not None:
            start, end = item.stages_range
            kept += data[position:start]
            position = end
    return bytes(kept + data[position:])


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("index", [0, 1])
def test_section_of_a_checked_item_is_accepted_and_located(newline: str, index: int) -> None:
    without = render_plan("demo", _items(None, index=index), newline=newline)
    with_section = render_plan("demo", _items(index=index), newline=newline)

    plan = _plan(with_section)
    original = _plan(without)

    start, end = plan.items[index].stages_range or (0, 0)
    assert _cut(with_section, plan) == without
    assert [item.stages_range is not None for item in plan.items] == [
        number == index for number in range(3)
    ]
    # The range starts at the empty line above the heading and lies inside the item.
    assert with_section[start:end].startswith(newline.encode() + b"#### Stages")
    assert with_section[end - len(newline) : end] == newline.encode()
    following = plan.items[index + 1]
    assert end < with_section.index(f"### {following.id} ".encode())
    assert _summary(plan)[index + 1 :] != [] and [row[:7] for row in _summary(plan)] == [
        row[:7] for row in _summary(original)
    ]


def test_section_at_the_end_of_the_file() -> None:
    data = valid_plan("stages.md")

    plan = _plan(data)

    assert plan.items[0].stages_range is None
    start, end = plan.items[1].stages_range or (0, 0)
    assert end == len(data)
    assert data[:start] == valid_plan("minimal.md")


def test_crlf_fixture_matches_the_lf_fixture() -> None:
    lf = _plan(valid_plan("stages.md"))
    crlf = _plan(valid_plan("stages-crlf.md"))

    assert [row[:6] for row in _summary(lf)] == [row[:6] for row in _summary(crlf)]
    assert _cut(valid_plan("stages-crlf.md"), crlf) == valid_plan("minimal.md").replace(
        b"\n", b"\r\n"
    )


def test_mixed_line_endings_are_located_by_bytes() -> None:
    data = render_plan("demo", _items())
    start = data.index(b"\n#### Stages")
    end = data.index(b"\n", data.index(b"| explore |")) + 1
    before, section, after = data[:start], data[start:end], data[end:]
    mixed = before.replace(b"\n", b"\r\n") + section + after.replace(b"\n", b"\r\n")

    plan = _plan(mixed)

    assert _cut(mixed, plan) == before.replace(b"\n", b"\r\n") + after.replace(b"\n", b"\r\n")


def test_trailing_blank_lines_stay_outside_the_range() -> None:
    data = render_plan("demo", _items())
    marker = b"| explore |"
    line_end = data.index(b"\n", data.index(marker)) + 1
    padded = data[:line_end] + b"\n  \n" + data[line_end:]

    plan = _plan(padded)

    assert plan.items[1].stages_range == (data.index(b"\n#### Stages"), line_end)


def test_text_added_below_the_table_is_inside_the_range() -> None:
    stages = (*STAGES_LINES, "", "A paragraph somebody added.")
    data = render_plan("demo", _items(stages))

    plan = _plan(data)

    start, end = plan.items[1].stages_range or (0, 0)
    assert data[start:end].endswith(b"A paragraph somebody added.\n")


def test_checkbox_like_text_in_the_section_is_not_a_marker() -> None:
    stages = (*STAGES_LINES, "", "- [ ] Complete", "- Change ID: sv-other")
    data = render_plan("demo", _items(stages))

    plan = _plan(data)

    marker = plan.items[1].marker_offset
    assert data[marker - 3 : marker + 11] == b"- [x] Complete"
    assert marker < data.index(b"#### Stages")
    assert plan.items[1].change_id == "sv-demo-002-step"


def test_fence_in_the_section_is_not_the_prompt() -> None:
    stages = (*STAGES_LINES, "", "```text", "Not the prompt.", "```")
    data = render_plan("demo", _items(stages))

    plan = _plan(data)

    assert plan.items[1].prompt == "Implement step 2.\n"


def test_section_in_an_unchecked_item_is_refused() -> None:
    items = _items()
    items[1] = replace(items[1], checked=False)
    data = render_plan("demo", items)

    parsed = parse(data)

    heading = data[: data.index(b"#### Stages")].count(b"\n") + 1
    assert [(d.code, d.line) for d in parsed.diagnostics] == [
        (codes.ITEM_STAGES_UNCHECKED, heading)
    ]


def test_section_before_the_prompt_is_out_of_order() -> None:
    data = render_plan("demo", _items(None)).replace(
        b"#### Prompt\n\n```text\nImplement step 2.",
        b"#### Stages\n\nx\n\n#### Prompt\n\n```text\nImplement step 2.",
    )

    codes_found = [d.code for d in parse(data).diagnostics]

    assert codes_found == [codes.ITEM_SECTION_ORDER]


def test_section_twice_is_a_duplicate_at_the_second_heading() -> None:
    stages = (*STAGES_LINES, "", *STAGES_LINES)
    data = render_plan("demo", _items(stages))

    parsed = parse(data)

    second = data[: data.rindex(b"#### Stages")].count(b"\n") + 1
    assert [(d.code, d.line) for d in parsed.diagnostics] == [
        (codes.ITEM_SECTION_DUPLICATE, second)
    ]


def test_unknown_section_names_stages_among_the_expected() -> None:
    data = render_plan("demo", _items(("#### Notes", "", "x")))

    (diagnostic,) = parse(data).diagnostics

    assert diagnostic.code == codes.ITEM_SECTION_UNKNOWN
    assert "`Stages`" in diagnostic.message

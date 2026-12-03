"""Conversion of Markdown tokens into top-level blocks."""

from sinsekvo.plans.blocks import (
    Block,
    BulletList,
    Fence,
    Heading,
    ListEntry,
    Other,
    top_level_blocks,
)


def _headings(blocks: tuple[Block, ...]) -> list[Heading]:
    return [block for block in blocks if isinstance(block, Heading)]


def _lists(blocks: tuple[Block, ...]) -> list[BulletList]:
    return [block for block in blocks if isinstance(block, BulletList)]


def test_atx_headings_carry_level_text_and_line() -> None:
    blocks = top_level_blocks("# One\n\n## Two words ##\n\n###### Six\n")

    assert blocks == (
        Heading(1, "One", 0, 1),
        Heading(2, "Two words", 2, 3),
        Heading(6, "Six", 4, 5),
    )


def test_setext_headings_are_headings_like_any_other() -> None:
    blocks = top_level_blocks("Title\n=====\n\nSection\n-------\n")

    assert blocks == (Heading(1, "Title", 0, 2), Heading(2, "Section", 3, 5))


def test_heading_text_is_raw_inline_source() -> None:
    (heading,) = top_level_blocks("### 001 \N{EM DASH} Use `code` and *emphasis*\n")

    assert isinstance(heading, Heading)
    assert heading.text == "001 \N{EM DASH} Use `code` and *emphasis*"


def test_empty_heading_has_empty_text() -> None:
    assert top_level_blocks("#\n") == (Heading(1, "", 0, 1),)


def test_bullet_list_entries_carry_marker_line_and_text() -> None:
    (block,) = top_level_blocks("- [ ] Complete\n- Change ID: sv-demo-001-x\n- Depends on: none\n")

    assert block == BulletList(
        0,
        3,
        (
            ListEntry(0, "[ ] Complete", simple=True),
            ListEntry(1, "Change ID: sv-demo-001-x", simple=True),
            ListEntry(2, "Depends on: none", simple=True),
        ),
    )


def test_task_list_syntax_is_not_interpreted() -> None:
    (block,) = _lists(top_level_blocks("- [x] Complete\n"))

    assert block.entries == (ListEntry(0, "[x] Complete", simple=True),)


def test_entries_that_are_not_one_paragraph_on_one_line_are_not_simple() -> None:
    text = (
        "- continued\n  on the next line\n"
        "-\n  starts below the marker\n"
        "- first paragraph\n\n  second paragraph\n"
        "- parent\n  - nested\n"
        "-\n"
    )

    (block,) = _lists(top_level_blocks(text))

    assert block.entries == (
        ListEntry(0, "continued\non the next line", simple=False),
        ListEntry(2, "starts below the marker", simple=False),
        ListEntry(4, "first paragraph\nsecond paragraph", simple=False),
        ListEntry(7, "parent\nnested", simple=False),
        ListEntry(9, "", simple=False),
    )


def test_inline_markup_and_reference_definitions_do_not_change_entry_text() -> None:
    blocks = top_level_blocks("- Change ID: [x]\n\n[x]: https://example.invalid\n")

    (block,) = _lists(blocks)
    assert block.entries == (ListEntry(0, "Change ID: [x]", simple=True),)
    assert len(blocks) == 1


def test_each_bullet_character_starts_its_own_list() -> None:
    blocks = _lists(top_level_blocks("- dash\n* star\n* star again\n+ plus\n"))

    assert [[entry.text for entry in block.entries] for block in blocks] == [
        ["dash"],
        ["star", "star again"],
        ["plus"],
    ]
    assert [block.line for block in blocks] == [0, 1, 3]


def test_fence_carries_markup_info_and_the_range_of_both_delimiters() -> None:
    blocks = top_level_blocks("```text\nbody\n```\n\n~~~~ python\nbody\n~~~~\n")

    assert blocks == (Fence(0, 3, "```", "text"), Fence(4, 7, "~~~~", " python"))


def test_unclosed_fence_runs_to_the_end_of_the_document() -> None:
    assert top_level_blocks("```text\nbody\n\n# not a heading\n") == (Fence(0, 4, "```", "text"),)
    assert top_level_blocks("```text") == (Fence(0, 1, "```", "text"),)


def test_text_inside_a_fence_produces_no_heading_or_list_block() -> None:
    text = (
        "```text\n# Title\n## Items\n### 009 \N{EM DASH} Fake\n"
        "- [ ] Complete\n- Change ID: x\n```\n"
    )

    assert top_level_blocks(text) == (Fence(0, 7, "```", "text"),)


def test_heading_nested_in_a_list_item_is_not_a_top_level_heading() -> None:
    blocks = top_level_blocks("- item\n\n  # Nested title\n\n## Real section\n")

    assert _headings(blocks) == [Heading(2, "Real section", 4, 5)]
    (block,) = _lists(blocks)
    assert block.entries == (ListEntry(0, "item\nNested title", simple=False),)


def test_heading_nested_in_a_block_quote_is_not_a_top_level_heading() -> None:
    blocks = top_level_blocks("> # Quoted title\n> - quoted entry\n\n## Real section\n")

    assert blocks == (Other(0, 2), Heading(2, "Real section", 3, 4))


def test_every_other_block_is_reported_with_its_line() -> None:
    text = "paragraph\n\n1. ordered\n\n---\n\n    indented code\n\n<div>html</div>\n\n> quote\n"

    assert top_level_blocks(text) == (
        Other(0, 1),
        Other(2, 4),
        Other(4, 5),
        Other(6, 7),
        Other(8, 9),
        Other(10, 11),
    )


def test_a_paragraph_followed_by_dashes_is_a_level_two_heading() -> None:
    assert top_level_blocks("Some prose.\n---\n") == (Heading(2, "Some prose.", 0, 2),)


def test_an_empty_document_has_no_blocks() -> None:
    assert top_level_blocks("") == ()
    assert top_level_blocks("\n\n") == ()

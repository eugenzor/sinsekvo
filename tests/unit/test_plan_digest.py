"""The approval digest: framing, invariance under checkbox states, sensitivity to all else."""

import hashlib
import itertools
import struct

import pytest

from sinsekvo.plans.digest import ApprovalDigest, approval_digest, normalized_plan_bytes
from tests.fixtures.plan_corpus import valid_plan
from tests.fixtures.plans import STAGES_LINES, ItemSpec, document_for, parse, render_plan

SMALL_PLAN = render_plan(
    "demo",
    [
        ItemSpec("1", "a", criteria=("c",), prompt="p\n", title="t"),
        ItemSpec(
            "2", "b", depends_on=("1",), checked=True, criteria=("c",), prompt="p\n", title="t"
        ),
    ],
    title="T",
    goal="g",
    criteria=("c",),
)


def _digest(data: bytes, proposal: bytes | None = None) -> str:
    companions = {} if proposal is None else {"proposal.md": proposal}
    return approval_digest(document_for(data), companions).value


def _digest_or_none(data: bytes) -> str | None:
    parsed = parse(data)
    if parsed.plan is None:
        return None
    return _digest(data)


def _three_items(states: tuple[bool, ...], *, newline: str = "\n") -> bytes:
    items = [
        ItemSpec("001", "sv-demo-001-a", checked=states[0]),
        ItemSpec("002", "sv-demo-002-b", depends_on=("001",), checked=states[1]),
        ItemSpec("003", "sv-demo-003-c", depends_on=("001", "002"), checked=states[2]),
    ]
    return render_plan("demo", items, newline=newline)


# Framing


def test_known_answer_matches_the_documented_framing() -> None:
    plan = valid_plan("minimal.md")
    proposal = b"# Proposal\n\nWhy this plan exists.\n"
    normalized = plan.replace(b"- [x] Complete", b"- [ ] Complete")
    assert normalized != plan

    stream = b"sinsekvo plan digest v1\n" + struct.pack(">Q", 2)
    for name, content in ((b"plan.md", normalized), (b"proposal.md", proposal)):
        stream += struct.pack(">Q", len(name)) + name + struct.pack(">Q", len(content)) + content
    expected = "sha256:" + hashlib.sha256(stream).hexdigest()

    digest = approval_digest(document_for(plan), {"proposal.md": proposal}, version=1)

    assert digest == ApprovalDigest("sha256", 1, expected, ("plan.md", "proposal.md"))


def test_known_answer_without_a_proposal() -> None:
    plan = valid_plan("minimal.md")
    normalized = plan.replace(b"- [x] Complete", b"- [ ] Complete")
    stream = (
        b"sinsekvo plan digest v1\n"
        + struct.pack(">Q", 1)
        + struct.pack(">Q", 7)
        + b"plan.md"
        + struct.pack(">Q", len(normalized))
        + normalized
    )

    digest = approval_digest(document_for(plan), {}, version=1)

    assert digest.value == "sha256:" + hashlib.sha256(stream).hexdigest()
    assert digest.inputs == ("plan.md",)


def test_digest_reports_algorithm_version_value_and_inputs() -> None:
    digest = approval_digest(document_for(valid_plan("minimal.md")), {"proposal.md": b"x"})

    assert digest.to_json() == {
        "algorithm": "sha256",
        "version": 2,
        "value": digest.value,
        "inputs": ["plan.md", "proposal.md"],
    }
    assert digest.value.startswith("sha256:")
    assert len(digest.value) == len("sha256:") + 64
    assert set(digest.value.removeprefix("sha256:")) <= set("0123456789abcdef")


def test_only_marker_bytes_are_normalized() -> None:
    data = valid_plan("literal-prompt.md").replace(
        b"- [ ] Complete\n- Change ID: sv-demo-002", b"- [x] Complete\n- Change ID: sv-demo-002"
    )
    document = document_for(data)

    normalized = normalized_plan_bytes(document)

    differing = [
        index for index, (old, new) in enumerate(zip(data, normalized, strict=True)) if old != new
    ]
    assert differing == [document.plan.items[1].marker_offset]
    assert len(normalized) == len(data)


def test_proposal_changes_the_digest_and_the_inputs() -> None:
    plan = valid_plan("minimal.md")

    assert _digest(plan) != _digest(plan, b"proposal")


def test_empty_proposal_differs_from_no_proposal() -> None:
    plan = valid_plan("minimal.md")

    assert _digest(plan) != _digest(plan, b"")


def test_content_moved_from_the_plan_to_the_proposal_changes_the_digest() -> None:
    plan = valid_plan("minimal.md") + b"\n"
    proposal = b"Proposal text.\n"
    assert parse(plan).plan is not None
    assert parse(plan[:-1]).plan is not None

    assert _digest(plan, proposal) != _digest(plan[:-1], b"\n" + proposal)


def test_companions_are_ordered_by_name_and_plan_md_cannot_be_one() -> None:
    document = document_for(valid_plan("minimal.md"))

    digest = approval_digest(document, {"proposal.md": b"p", "appendix.md": b"a"})

    assert digest.inputs == ("plan.md", "appendix.md", "proposal.md")
    assert digest.value != approval_digest(document, {"proposal.md": b"p"}).value
    with pytest.raises(ValueError, match=r"plan\.md"):
        approval_digest(document, {"plan.md": b"again"})


# Checkbox states do not affect the digest


def test_all_eight_marker_combinations_give_one_digest() -> None:
    digests = {
        _digest(_three_items(states)) for states in itertools.product((False, True), repeat=3)
    }

    assert len(digests) == 1


def test_all_eight_marker_combinations_give_one_digest_with_crlf() -> None:
    digests = {
        _digest(_three_items(states, newline="\r\n"), b"proposal")
        for states in itertools.product((False, True), repeat=3)
    }

    assert len(digests) == 1
    assert digests != {_digest(_three_items((False, False, False)), b"proposal")}


def test_fully_checked_plan_has_the_digest_of_the_unchecked_plan() -> None:
    assert _digest(_three_items((True, True, True))) == _digest(_three_items((False, False, False)))


# Every other edit changes the digest


def test_every_single_byte_edit_outside_a_marker_invalidates_or_changes_the_digest() -> None:
    document = document_for(SMALL_PLAN)
    original = approval_digest(document, {}).value
    markers = {item.marker_offset for item in document.plan.items}
    assert len(markers) == 2
    replacements = [bytes([value]) for value in b" x#-`~[]:,.\n\r\t0aZ\x0c\xff"]
    undetected: list[tuple[int, bytes]] = []
    still_valid = 0

    for offset, byte in enumerate(SMALL_PLAN):
        if offset in markers:
            continue
        for replacement in replacements:
            if replacement[0] == byte:
                continue
            digest = _digest_or_none(SMALL_PLAN[:offset] + replacement + SMALL_PLAN[offset + 1 :])
            still_valid += digest is not None
            if digest == original:
                undetected.append((offset, replacement))

    assert undetected == []
    assert still_valid > len(SMALL_PLAN)


def test_marker_edits_are_the_only_single_byte_edits_that_keep_the_digest() -> None:
    document = document_for(SMALL_PLAN)
    original = approval_digest(document, {}).value

    for item in document.plan.items:
        flipped = b" " if item.checked else b"x"
        edited = SMALL_PLAN[: item.marker_offset] + flipped + SMALL_PLAN[item.marker_offset + 1 :]
        assert _digest_or_none(edited) == original


def test_checkbox_like_line_inside_a_prompt_changes_the_digest() -> None:
    plan = valid_plan("literal-prompt.md")
    prompt_line = b"- Depends on: 999\n- [ ] Complete\n"
    assert plan.count(prompt_line) == 1

    edited = plan.replace(prompt_line, b"- Depends on: 999\n- [x] Complete\n")

    assert parse(edited).plan is not None
    assert _digest(edited) != _digest(plan)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"# Demo plan\n", b"# Demo plan!\n"),
        (b"### 001 \xe2\x80\x94 First item\n", b"### 001 \xe2\x80\x94 First item.\n"),
        (b"- The demonstration works.\n", b"- The demonstration works!\n"),
        (b"- The first item is done.\n", b"- The first item is done!\n"),
        (b"Implement the first item.\n", b"Implement the first item!\n"),
        (b"- Depends on: 001\n", b"- Depends on: none\n"),
        (b"- Revision: 1\n", b"- Revision: 2\n"),
        (b"## Goal\n\n", b"## Goal\n\n\n"),
        (b"Deliver the demonstration.\n", b"Deliver the demonstration. \n"),
        (b"Implement the second item.\n", b"Implement the second item.\n\n"),
    ],
    ids=[
        "plan-title",
        "item-title",
        "plan-criterion",
        "item-criterion",
        "prompt",
        "dependencies",
        "revision",
        "blank-line",
        "trailing-whitespace",
        "blank-line-in-prompt",
    ],
)
def test_content_and_formatting_edits_change_the_digest(old: bytes, new: bytes) -> None:
    plan = valid_plan("minimal.md")
    assert plan.count(old) == 1

    edited = plan.replace(old, new)

    assert parse(edited).plan is not None
    assert _digest(edited) != _digest(plan)


def test_converting_lf_to_crlf_changes_the_digest() -> None:
    plan = valid_plan("minimal.md")

    assert _digest(plan.replace(b"\n", b"\r\n")) != _digest(plan)


def test_removing_the_final_newline_changes_the_digest() -> None:
    assert _digest(valid_plan("no-final-newline.md")) != _digest(valid_plan("minimal.md"))


@pytest.mark.parametrize(
    "edited",
    [b"Proposal texT.\n", b"Proposal text.\n ", b"Proposal text.", b"", b"proposal text.\n"],
    ids=["changed", "appended", "removed", "emptied", "first-byte"],
)
def test_any_edit_of_the_proposal_changes_the_digest(edited: bytes) -> None:
    plan = valid_plan("minimal.md")

    assert _digest(plan, edited) != _digest(plan, b"Proposal text.\n")


def test_every_single_byte_edit_of_the_proposal_changes_the_digest() -> None:
    plan = valid_plan("minimal.md")
    proposal = b"# Proposal\n\n- [ ] Complete\n"
    original = _digest(plan, proposal)

    for offset, byte in enumerate(proposal):
        replacement = b"x" if byte != ord("x") else b" "
        assert _digest(plan, proposal[:offset] + replacement + proposal[offset + 1 :]) != original


# Version 2: the Stages sections are left out

STAGED = render_plan(
    "demo",
    [
        ItemSpec("001", "sv-demo-001-a", checked=True, stages=STAGES_LINES),
        ItemSpec("002", "sv-demo-002-b", depends_on=("001",), checked=True, stages=STAGES_LINES),
        ItemSpec("003", "sv-demo-003-c", depends_on=("002",)),
    ],
)
UNSTAGED = render_plan(
    "demo",
    [
        ItemSpec("001", "sv-demo-001-a", checked=True),
        ItemSpec("002", "sv-demo-002-b", depends_on=("001",), checked=True),
        ItemSpec("003", "sv-demo-003-c", depends_on=("002",)),
    ],
)


def test_known_answer_for_version_2() -> None:
    plan = valid_plan("stages.md")
    proposal = b"# Proposal\n\nWhy this plan exists.\n"
    without = valid_plan("minimal.md").replace(b"- [x] Complete", b"- [ ] Complete")
    stream = b"sinsekvo plan digest v2\n" + struct.pack(">Q", 2)
    for name, content in ((b"plan.md", without), (b"proposal.md", proposal)):
        stream += struct.pack(">Q", len(name)) + name + struct.pack(">Q", len(content)) + content
    expected = "sha256:" + hashlib.sha256(stream).hexdigest()

    digest = approval_digest(document_for(plan), {"proposal.md": proposal})

    assert digest == ApprovalDigest("sha256", 2, expected, ("plan.md", "proposal.md"))


def test_versions_1_and_2_of_the_same_content_differ() -> None:
    document = document_for(valid_plan("minimal.md"))

    first = approval_digest(document, {}, version=1)
    second = approval_digest(document, {}, version=2)

    assert (first.version, second.version) == (1, 2)
    assert first.value != second.value
    assert normalized_plan_bytes(document, 1) == normalized_plan_bytes(document, 2)


def test_unsupported_version_is_refused() -> None:
    with pytest.raises(ValueError, match="version 3"):
        approval_digest(document_for(valid_plan("minimal.md")), {}, version=3)


def test_a_written_section_keeps_the_version_2_digest() -> None:
    assert _digest(STAGED) == _digest(UNSTAGED)
    assert _digest(valid_plan("stages.md")) == _digest(valid_plan("minimal.md"))
    crlf = valid_plan("stages-crlf.md")
    assert _digest(crlf) == _digest(valid_plan("minimal.md").replace(b"\n", b"\r\n"))


def test_a_section_changes_the_version_1_digest() -> None:
    def first(data: bytes) -> str:
        return approval_digest(document_for(data), {}, version=1).value

    assert first(STAGED) != first(UNSTAGED)


def test_edits_inside_a_section_keep_the_version_2_digest() -> None:
    original = _digest(STAGED)
    edited_cell = STAGED.replace(b"| 210k   |", b"| 999k   |", 1)
    added_text = STAGED.replace(
        b"| 4m       |\n\n### 002", b"| 4m       |\n\nA note somebody added.\n\n### 002", 1
    )
    assert edited_cell != STAGED
    assert added_text != STAGED

    assert _digest(edited_cell) == original
    assert _digest(added_text) == original


def test_every_single_byte_edit_outside_markers_and_sections_changes_the_digest() -> None:
    document = document_for(STAGED)
    original = approval_digest(document, {}).value
    markers = {item.marker_offset for item in document.plan.items}
    inside = {
        offset
        for item in document.plan.items
        if item.stages_range is not None
        for offset in range(*item.stages_range)
    }
    assert len(inside) > 0
    replacements = [bytes([value]) for value in b" x#-`|\n0Z"]
    undetected: list[tuple[int, bytes]] = []

    for offset, byte in enumerate(STAGED):
        if offset in markers or offset in inside:
            continue
        for replacement in replacements:
            if replacement[0] == byte:
                continue
            digest = _digest_or_none(STAGED[:offset] + replacement + STAGED[offset + 1 :])
            if digest == original:
                undetected.append((offset, replacement))

    assert undetected == []

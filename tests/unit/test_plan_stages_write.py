"""Writing the marker and the ``Stages`` section of an item: one replacement, nothing else."""

from dataclasses import replace
from pathlib import Path

import pytest

from sinsekvo.errors import BlockedError
from sinsekvo.plans.completion import (
    PLAN_CHANGED_ON_DISK,
    StagesNotWritableError,
    completion_line_ending,
    marker_and_stages_update,
    stages_update,
    write_marker_and_stages,
    write_stages,
)
from sinsekvo.plans.digest import approval_digest
from sinsekvo.plans.models import PlanDocument
from tests.fixtures.plans import chained_items, document_for, render_plan


def _section(newline: bytes) -> bytes:
    lines = ["", "#### Stages", "", "| Action | X |", "| ------ | - |", "| apply  | y |"]
    return b"".join(line.encode() + newline for line in lines)


def _plan(newline: str = "\n", *, final_newline: bool = True) -> bytes:
    return render_plan("demo", chained_items(3), newline=newline, final_newline=final_newline)


def _mixed() -> bytes:
    """Item 001 in LF, item 002 in CRLF, item 003 in CR."""
    data = _plan()
    second = data.index(b"### 002")
    third = data.index(b"### 003")
    return (
        data[:second]
        + data[second:third].replace(b"\n", b"\r\n")
        + data[third:].replace(b"\n", b"\r")
    )


PLANS = {"lf": _plan(), "crlf": _plan("\r\n"), "mixed": _mixed()}
ENDINGS = {
    ("lf", "001"): b"\n",
    ("lf", "002"): b"\n",
    ("lf", "003"): b"\n",
    ("crlf", "001"): b"\r\n",
    ("crlf", "002"): b"\r\n",
    ("crlf", "003"): b"\r\n",
    ("mixed", "001"): b"\n",
    ("mixed", "002"): b"\r\n",
    ("mixed", "003"): b"\r",
}


@pytest.mark.parametrize(("name", "item_id"), sorted(ENDINGS))
def test_only_the_marker_and_the_inserted_run_differ(name: str, item_id: str) -> None:
    data = PLANS[name]
    document = document_for(data)
    item = document.plan.item(item_id)
    assert item is not None and item.end_offset is not None
    newline = completion_line_ending(document, item_id)
    section = _section(newline)

    updated = marker_and_stages_update(document, item_id, section)

    assert newline == ENDINGS[(name, item_id)]
    end = item.end_offset
    assert updated[end : end + len(section)] == section
    without = updated[:end] + updated[end + len(section) :]
    differing = [offset for offset, (a, b) in enumerate(zip(data, without, strict=True)) if a != b]
    assert differing == [item.marker_offset]
    assert without[item.marker_offset : item.marker_offset + 1] == b"x"
    # The section ends the item: what follows is the blank line before the next item, or nothing.
    following = updated[end + len(section) :]
    assert following == b"" or following.startswith(newline + b"### ")
    after = document_for(updated)
    written = after.plan.item(item_id)
    assert written is not None
    assert written.stages_range == (end, end + len(section))
    assert approval_digest(after, {}) == approval_digest(document, {})


def test_the_last_item_keeps_the_final_line_ending() -> None:
    data = _plan()
    document = document_for(data)

    updated = marker_and_stages_update(document, "003", _section(b"\n"))

    assert updated.endswith(b"| apply  | y |\n")
    assert updated.startswith(data[: document.plan.items[2].marker_offset])


def test_a_last_line_without_a_line_ending_takes_no_section() -> None:
    document = document_for(_plan(final_newline=False))

    with pytest.raises(StagesNotWritableError):
        marker_and_stages_update(document, "003", _section(b"\n"))


def test_an_item_that_holds_a_section_takes_no_second_one() -> None:
    document = document_for(marker_and_stages_update(document_for(_plan()), "001", _section(b"\n")))

    with pytest.raises(StagesNotWritableError):
        marker_and_stages_update(document, "001", _section(b"\n"))


def _on_disk(tmp_path: Path, data: bytes) -> PlanDocument:
    path = tmp_path / "plan.md"
    path.write_bytes(data)
    return replace(document_for(data), path=path)


def test_the_combined_write_replaces_the_file_once(tmp_path: Path) -> None:
    document = _on_disk(tmp_path, _plan())

    assert write_marker_and_stages(document, "002", _section(b"\n"))

    assert document.path.read_bytes() == marker_and_stages_update(document, "002", _section(b"\n"))


def test_a_plan_changed_on_disk_is_never_overwritten(tmp_path: Path) -> None:
    document = _on_disk(tmp_path, _plan())
    foreign = _plan().replace(b"Deliver", b"Edited: deliver")
    document.path.write_bytes(foreign)

    with pytest.raises(BlockedError) as caught:
        write_marker_and_stages(document, "002", _section(b"\n"))

    assert caught.value.code == PLAN_CHANGED_ON_DISK
    assert document.path.read_bytes() == foreign


def test_replacing_a_section_keeps_every_other_byte(tmp_path: Path) -> None:
    written = marker_and_stages_update(document_for(_plan()), "002", _section(b"\n"))
    edited = written.replace(b"| apply  | y |", b"| apply  | z |")
    document = _on_disk(tmp_path, edited)

    assert write_stages(document, "002", _section(b"\n"))

    assert document.path.read_bytes() == written
    assert stages_update(document, "002", _section(b"\n")) == written


def test_an_item_without_a_section_has_none_to_replace() -> None:
    with pytest.raises(StagesNotWritableError):
        stages_update(document_for(_plan()), "001", _section(b"\n"))

"""The completion-marker primitive: one byte changes, nothing else."""

import os
from pathlib import Path

import pytest

from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.completion import marker_update, write_marker
from sinsekvo.plans.digest import approval_digest
from sinsekvo.plans.models import PlanDocument
from tests.fixtures.plan_corpus import valid_plan
from tests.fixtures.plans import ItemSpec, document_for, parse, render_plan


def _three_items(*, newline: str = "\n", final_newline: bool = True) -> bytes:
    items = [
        ItemSpec("001", "sv-demo-001-a"),
        ItemSpec("002", "sv-demo-002-b", depends_on=("001",)),
        ItemSpec("003", "sv-demo-003-c", depends_on=("002",)),
    ]
    return render_plan("demo", items, newline=newline, final_newline=final_newline)


def _mixed_endings(data: bytes) -> bytes:
    lines = data.split(b"\n")
    return (
        b"".join(line + (b"\r\n" if index % 2 else b"\n") for index, line in enumerate(lines[:-1]))
        + lines[-1]
    )


def _differences(old: bytes, new: bytes) -> list[int]:
    assert len(old) == len(new)
    return [offset for offset in range(len(old)) if old[offset] != new[offset]]


def _written(tmp_path: Path, data: bytes) -> PlanDocument:
    path = tmp_path / "plan.md"
    path.write_bytes(data)
    return document_for(data, path=path)


def _leftovers(directory: Path) -> list[str]:
    return sorted(entry.name for entry in directory.iterdir() if entry.name != "plan.md")


# marker_update


@pytest.mark.parametrize(
    "data",
    [
        _three_items(),
        _three_items(newline="\r\n"),
        _three_items(newline="\r"),
        _mixed_endings(_three_items()),
        _three_items(final_newline=False),
        _mixed_endings(_three_items(final_newline=False)),
    ],
    ids=["lf", "crlf", "cr", "mixed", "no-final-newline", "mixed-no-final-newline"],
)
def test_checking_one_item_changes_exactly_its_marker_byte(data: bytes) -> None:
    document = document_for(data)

    updated = marker_update(document, "002", checked=True)

    assert _differences(data, updated) == [document.plan.items[1].marker_offset]
    assert updated[document.plan.items[1].marker_offset] == ord("x")
    assert updated.count(b"\r\n") == data.count(b"\r\n")
    assert updated.count(b"\r") == data.count(b"\r")
    assert updated.endswith(b"\n") == data.endswith(b"\n")


def test_mixed_fixture_really_mixes_endings_without_a_final_one() -> None:
    data = _mixed_endings(_three_items(final_newline=False))

    assert data.count(b"\r\n") > 0
    assert data.count(b"\n") > data.count(b"\r\n")
    assert not data.endswith((b"\n", b"\r"))


def test_unchecking_restores_the_original_bytes() -> None:
    data = _three_items(newline="\r\n")
    document = document_for(data)

    checked = marker_update(document, "003", checked=True)
    restored = marker_update(document_for(checked), "003", checked=False)

    assert _differences(checked, restored) == [document.plan.items[2].marker_offset]
    assert restored[document.plan.items[2].marker_offset] == ord(" ")
    assert restored == data


def test_setting_the_state_an_item_already_has_changes_nothing() -> None:
    data = valid_plan("minimal.md")
    document = document_for(data)

    assert marker_update(document, "001", checked=False) == data
    assert marker_update(document, "002", checked=True) == data


def test_prompt_with_checkbox_like_text_is_untouched() -> None:
    data = valid_plan("literal-prompt.md")
    document = document_for(data)
    prompt = document.plan.items[0].prompt.encode()

    updated = marker_update(document, "001", checked=True)

    assert _differences(data, updated) == [document.plan.items[0].marker_offset]
    assert prompt in updated
    lines = updated.split(b"\n")
    assert lines[18] == b"- [x] Complete"
    assert lines[33] == b"- [ ] Complete"
    assert document_for(updated).plan.items[0].prompt.encode() == prompt


def test_updated_bytes_validate_with_unchanged_digest_and_revision() -> None:
    data = _three_items()
    document = document_for(data)

    updated = document_for(marker_update(document, "002", checked=True))

    assert [(item.id, item.checked) for item in updated.plan.items] == [
        ("001", False),
        ("002", True),
        ("003", False),
    ]
    assert updated.plan.revision == document.plan.revision
    assert updated.plan.model_dump(exclude={"items"}) == document.plan.model_dump(exclude={"items"})
    assert [item.model_dump(exclude={"checked"}) for item in updated.plan.items] == [
        item.model_dump(exclude={"checked"}) for item in document.plan.items
    ]
    assert approval_digest(updated, {}) == approval_digest(document, {})


def test_unknown_item_is_invalid_input() -> None:
    document = document_for(valid_plan("minimal.md"))

    with pytest.raises(InvalidInputError) as raised:
        marker_update(document, "999", checked=True)

    assert raised.value.code == "plan.item.not_found"
    assert raised.value.exit_code == 2


# write_marker


def test_write_stores_the_updated_bytes_and_keeps_the_mode(tmp_path: Path) -> None:
    data = _three_items(newline="\r\n")
    document = _written(tmp_path, data)
    document.path.chmod(0o640)

    assert write_marker(document, "002", checked=True) is True

    stored = document.path.read_bytes()
    assert stored == marker_update(document, "002", checked=True)
    assert _differences(data, stored) == [document.plan.items[1].marker_offset]
    assert document.path.stat().st_mode & 0o777 == 0o640
    assert _leftovers(tmp_path) == []


def test_write_is_skipped_when_the_marker_already_matches(tmp_path: Path) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))
    os.utime(document.path, ns=(1_000_000_000, 1_000_000_000))
    before = document.path.stat()

    assert write_marker(document, "002", checked=True) is False
    assert write_marker(document, "001", checked=False) is False

    after = document.path.stat()
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)
    assert document.path.read_bytes() == document.source


def test_file_edited_after_validation_is_not_overwritten(tmp_path: Path) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))
    foreign = document.source.replace(b"Deliver the demonstration.", b"Deliver something else.")
    document.path.write_bytes(foreign)

    with pytest.raises(BlockedError) as raised:
        write_marker(document, "001", checked=True)

    assert raised.value.code == "plan.changed_on_disk"
    assert raised.value.exit_code == 3
    assert document.path.read_bytes() == foreign
    assert _leftovers(tmp_path) == []


def test_foreign_edit_blocks_even_when_the_marker_already_matches(tmp_path: Path) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))
    document.path.write_bytes(document.source + b"\n")

    with pytest.raises(BlockedError) as raised:
        write_marker(document, "002", checked=True)

    assert raised.value.code == "plan.changed_on_disk"


def test_removed_file_blocks_the_write(tmp_path: Path) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))
    document.path.unlink()

    with pytest.raises(BlockedError) as raised:
        write_marker(document, "001", checked=True)

    assert raised.value.code == "plan.changed_on_disk"
    assert not document.path.exists()


def test_unknown_item_writes_nothing(tmp_path: Path) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))

    with pytest.raises(InvalidInputError):
        write_marker(document, "999", checked=True)

    assert document.path.read_bytes() == document.source
    assert _leftovers(tmp_path) == []


def test_failed_replacement_leaves_the_original_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _written(tmp_path, valid_plan("minimal.md"))

    def fail(self: Path, target: Path) -> Path:
        raise OSError("replacement failed")

    monkeypatch.setattr(Path, "replace", fail)

    with pytest.raises(OSError, match="replacement failed"):
        write_marker(document, "001", checked=True)

    monkeypatch.undo()
    assert document.path.read_bytes() == document.source
    assert _leftovers(tmp_path) == []


def test_link_inside_the_directory_stays_a_link(tmp_path: Path) -> None:
    data = valid_plan("minimal.md")
    (tmp_path / "current.md").write_bytes(data)
    link = tmp_path / "plan.md"
    link.symlink_to("current.md")
    document = document_for(data, path=link)

    assert write_marker(document, "001", checked=True) is True

    assert link.is_symlink()
    assert (tmp_path / "current.md").read_bytes() == marker_update(document, "001", checked=True)
    assert parse(link.read_bytes()).plan is not None

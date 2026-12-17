"""The two writers of ``plan.md``: the completion marker, and the marker with its section.

:func:`write_marker` changes the one marker byte of an item. Under a digest
version 2 approval, :func:`write_marker_and_stages` also inserts the item's
``Stages`` section directly after the line ending of its last non-blank line,
in the same atomic replacement, and :func:`write_stages` replaces the section
of a completed item. Locking, evidence gates, the comparison with the approved
digest and the rendering of the section belong to the caller. What belongs
here is the guarantee that nothing but the marker byte and the section bytes
changes, and that a file edited since validation is never overwritten with
stale bytes.
"""

from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.models import PlanDocument, PlanItem

ITEM_NOT_FOUND = "plan.item.not_found"
PLAN_CHANGED_ON_DISK = "plan.changed_on_disk"

_CHECKED = ord("x")
_UNCHECKED = ord(" ")
_CR = 0x0D
_LF = 0x0A


class StagesNotWritableError(ValueError):
    """The section cannot be placed in this plan; only the marker is written."""


def _item(document: PlanDocument, item_id: str) -> PlanItem:
    item = document.plan.item(item_id)
    if item is None:
        raise InvalidInputError(
            f"plan `{document.plan.plan_id}` has no item `{item_id}`", code=ITEM_NOT_FOUND
        )
    return item


def marker_update(document: PlanDocument, item_id: str, *, checked: bool) -> bytes:
    """The plan bytes with the completion marker of ``item_id`` set; every other byte kept."""
    item = _item(document, item_id)
    data = bytearray(document.source)
    data[item.marker_offset] = _CHECKED if checked else _UNCHECKED
    return bytes(data)


def completion_line_ending(document: PlanDocument, item_id: str) -> bytes:
    """The line ending of the item's completion line: CRLF, CR or LF."""
    data = document.source
    position = _item(document, item_id).marker_offset
    while position < len(data) and data[position] not in (_CR, _LF):
        position += 1
    if position == len(data):
        raise StagesNotWritableError("the completion line has no line ending")
    if data[position] == _CR and data[position + 1 : position + 2] == b"\n":
        return b"\r\n"
    return data[position : position + 1]


def marker_and_stages_update(document: PlanDocument, item_id: str, section: bytes) -> bytes:
    """The plan bytes with the marker of ``item_id`` checked and ``section`` ending the item.

    The section is inserted directly after the line ending of the item's last
    non-blank line; an item whose last line has no line ending, or that already
    holds a section, gets none.
    """
    item = _item(document, item_id)
    data = document.source
    end = item.end_offset
    if item.stages_range is not None:
        raise StagesNotWritableError("the item already holds a section")
    if end is None or end == 0 or data[end - 1] not in (_CR, _LF):
        raise StagesNotWritableError("the item's last line has no line ending")
    checked = bytearray(data)
    checked[item.marker_offset] = _CHECKED
    return bytes(checked[:end]) + section + bytes(checked[end:])


def stages_update(document: PlanDocument, item_id: str, section: bytes) -> bytes:
    """The plan bytes with the recorded section of ``item_id`` replaced by ``section``."""
    item = _item(document, item_id)
    if item.stages_range is None:
        raise StagesNotWritableError("the item holds no section to replace")
    start, end = item.stages_range
    data = document.source
    return data[:start] + section + data[end:]


def _replace(document: PlanDocument, updated: bytes) -> bool:
    """Replace the plan file with ``updated`` if it still holds the validated bytes."""
    try:
        current = document.path.read_bytes()
    except OSError as error:
        raise BlockedError(
            f"{document.path} can no longer be read: {error}", code=PLAN_CHANGED_ON_DISK
        ) from error
    if current != document.source:
        raise BlockedError(
            f"{document.path} changed on disk after it was validated; it was not overwritten",
            code=PLAN_CHANGED_ON_DISK,
            remediation="review the edit, validate the plan again and repeat the operation",
        )
    if updated == current:
        return False
    # Replacing the resolved file keeps a link inside the plan directory a link.
    atomic_write_bytes(document.path.resolve(), updated)
    return True


def write_marker(document: PlanDocument, item_id: str, *, checked: bool) -> bool:
    """Write the marker of ``item_id`` to the plan file; ``False`` if it already had that state.

    The file must still hold exactly the validated bytes. Otherwise the write
    is refused and the file is left as it was found.
    """
    return _replace(document, marker_update(document, item_id, checked=checked))


def write_marker_and_stages(document: PlanDocument, item_id: str, section: bytes) -> bool:
    """Check the marker of ``item_id`` and insert its section, in one replacement.

    Raises :class:`StagesNotWritableError` before anything is read when the section
    cannot be placed; the same guard as :func:`write_marker` applies otherwise.
    """
    return _replace(document, marker_and_stages_update(document, item_id, section))


def write_stages(document: PlanDocument, item_id: str, section: bytes) -> bool:
    """Replace the recorded section of ``item_id`` with ``section``, in one replacement."""
    return _replace(document, stages_update(document, item_id, section))

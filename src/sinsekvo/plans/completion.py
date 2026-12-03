"""The completion marker of one item: a one-byte change of a validated plan.

Locking, evidence gates and the comparison with the approved digest belong
to the caller. What belongs here is the guarantee that nothing but the one
marker byte changes and that a file edited since validation is never
overwritten with stale bytes.
"""

from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.models import PlanDocument

ITEM_NOT_FOUND = "plan.item.not_found"
PLAN_CHANGED_ON_DISK = "plan.changed_on_disk"

_CHECKED = ord("x")
_UNCHECKED = ord(" ")


def marker_update(document: PlanDocument, item_id: str, *, checked: bool) -> bytes:
    """The plan bytes with the completion marker of ``item_id`` set; every other byte kept."""
    item = document.plan.item(item_id)
    if item is None:
        raise InvalidInputError(
            f"plan `{document.plan.plan_id}` has no item `{item_id}`", code=ITEM_NOT_FOUND
        )
    data = bytearray(document.source)
    data[item.marker_offset] = _CHECKED if checked else _UNCHECKED
    return bytes(data)


def write_marker(document: PlanDocument, item_id: str, *, checked: bool) -> bool:
    """Write the marker of ``item_id`` to the plan file; ``False`` if it already had that state.

    The file must still hold exactly the validated bytes. Otherwise the write
    is refused and the file is left as it was found.
    """
    updated = marker_update(document, item_id, checked=checked)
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

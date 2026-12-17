"""The adaptive repair policy: which files outside an item may be repaired, and how often.

An item's Apply stage may repair a failure that the item did not cause, in a
file outside its change, when the project configuration allows that file and
the plan has a repair left. Everything about that rule lives here: the
pattern matcher, the protected roots, the count of a plan's repairs and the
admission check. The transitions, ``run start``, ``run context`` and
``status`` call it and hold no rule of their own.

A pattern is split at ``/`` and compared segment by segment: ``**`` matches
any number of whole segments, including none, ``*`` any characters within
one segment, and every other character itself, case included. No regular
expression is involved.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final

from sinsekvo.config import AdaptiveRepairSettings
from sinsekvo.core.paths import SINSEKVO_DIRECTORY
from sinsekvo.persistence.state import PlanState

REPAIR_OUTSIDE_POLICY: Final = "repair.outside_policy"
REPAIR_LIMIT_REACHED: Final = "repair.limit_reached"
REPAIR_CODES: Final = frozenset({REPAIR_OUTSIDE_POLICY, REPAIR_LIMIT_REACHED})

_ANY_SEGMENTS: Final = "**"
_ANY_CHARACTERS: Final = "*"
# The OpenSpec content an OpenSpec root at the repository root would hold.
_OPENSPEC_CONTENT: Final = ("changes", "specs")


def _segment_matches(pattern: str, segment: str) -> bool:
    """``*`` matches any characters within the segment; everything else matches itself."""
    pieces = pattern.split(_ANY_CHARACTERS)
    if len(pieces) == 1:
        return pattern == segment
    first, *middle, last = pieces
    if len(segment) < len(first) + len(last):
        return False
    if not segment.startswith(first) or not segment.endswith(last):
        return False
    position = len(first)
    end = len(segment) - len(last)
    for piece in middle:
        found = segment.find(piece, position, end)
        if found < 0:
            return False
        position = found + len(piece)
    return True


def _segments_match(pattern: Sequence[str], path: Sequence[str]) -> bool:
    if not pattern:
        return not path
    head, rest = pattern[0], pattern[1:]
    if head == _ANY_SEGMENTS:
        return any(_segments_match(rest, path[start:]) for start in range(len(path) + 1))
    return bool(path) and _segment_matches(head, path[0]) and _segments_match(rest, path[1:])


def matches(pattern: str, path: str) -> bool:
    """Whether the repository-relative ``path`` matches ``pattern``."""
    return _segments_match(pattern.split("/"), path.split("/"))


def _is_relative(path: str) -> bool:
    segments = path.split("/")
    return (
        bool(path)
        and not path.startswith("/")
        and "\\" not in path
        and "\0" not in path
        and all(segment not in ("", ".", "..") for segment in segments)
    )


def _protected_roots(openspec_root: str) -> tuple[tuple[str, ...], ...]:
    """``sinsekvo/`` and the OpenSpec root, as path segments."""
    openspec = PurePosixPath(openspec_root).parts
    roots: list[tuple[str, ...]] = [(SINSEKVO_DIRECTORY,)]
    roots += [openspec] if openspec else [(name,) for name in _OPENSPEC_CONTENT]
    return tuple(roots)


def is_protected(path: str, openspec_root: str) -> bool:
    """Whether ``path`` is or lies under ``sinsekvo/`` or the OpenSpec root."""
    segments = tuple(path.split("/"))
    return any(segments[: len(root)] == root for root in _protected_roots(openspec_root))


def is_repairable(path: str, settings: AdaptiveRepairSettings, openspec_root: str) -> bool:
    """Whether a pattern allows ``path`` and it lies outside the protected roots."""
    if not _is_relative(path) or is_protected(path, openspec_root):
        return False
    return any(matches(pattern, path) for pattern in settings.paths)


@dataclass(frozen=True)
class RecordedRepair:
    """The files one Apply attempt of an item repaired outside the item."""

    item_id: str
    attempt: int
    files: tuple[str, ...]

    def to_json(self) -> dict[str, object]:
        return {"itemId": self.item_id, "attempt": self.attempt, "files": list(self.files)}


def recorded_repairs(state: PlanState | None, item_id: str | None = None) -> list[RecordedRepair]:
    """Every Apply attempt that recorded repaired files, in plan and attempt order."""
    if state is None:
        return []
    return [
        RecordedRepair(name, attempt.number, tuple(attempt.adaptive_repair))
        for name, item in state.items.items()
        if item_id is None or name == item_id
        for attempt in item.attempts
        if attempt.stage == "apply" and attempt.adaptive_repair
    ]


def repair_count(state: PlanState | None) -> int:
    """The plan's adaptive repairs: one per Apply attempt that recorded a repaired file."""
    return len(recorded_repairs(state))


def repairs_left(state: PlanState | None, settings: AdaptiveRepairSettings) -> int:
    return max(0, settings.max_per_plan - repair_count(state))


@dataclass(frozen=True)
class Refusal:
    """Why a repair is not admitted, and the files it concerns."""

    code: str
    files: tuple[str, ...]
    message: str


def admit(
    state: PlanState,
    files: Iterable[str],
    settings: AdaptiveRepairSettings,
    openspec_root: str,
) -> Refusal | None:
    """Admit the repair of ``files`` as one more repair of the plan, or say why not.

    Every file must be repairable, and the plan must have a repair left: the
    repair being admitted is not yet counted in ``state``.
    """
    named = tuple(dict.fromkeys(files))
    outside = tuple(path for path in named if not is_repairable(path, settings, openspec_root))
    if outside:
        allowed = ", ".join(f"`{pattern}`" for pattern in settings.paths) or "none"
        return Refusal(
            REPAIR_OUTSIDE_POLICY,
            outside,
            "the repair of "
            + ", ".join(outside)
            + " lies outside the item and outside the repair policy "
            + f"(execution.adaptive_repair.paths: {allowed})",
        )
    if named and repairs_left(state, settings) == 0:
        return Refusal(
            REPAIR_LIMIT_REACHED,
            named,
            "the repair of "
            + ", ".join(named)
            + f" would exceed the plan's limit of {settings.max_per_plan} adaptive repair(s) "
            + "(execution.adaptive_repair.max_per_plan)",
        )
    return None

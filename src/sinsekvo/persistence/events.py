"""``events.jsonl``: one appended line per persisted state transition.

A line is written with one ``write`` call of the complete JSON text and its
newline, then flushed and synced. Existing lines are never changed.
"""

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import Field, ValidationError

from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.fields import Timestamp
from sinsekvo.persistence.records import RuntimeRecord

EVENT_SCHEMA_VERSION: Final = 1

TransitionType = Literal[
    "plan.approved",
    "approval.invalidated",
    "run.started",
    "run.paused",
    "run.released",
    "run.interrupted",
    "stage.started",
    "stage.passed",
    "stage.failed",
    "stage.blocked",
    "stage.returned",
    "verification.stale",
    "item.completed",
    "plan.completed",
    "state.reconstructed",
    "plan.archived",
]


class Transition(RuntimeRecord):
    """A persisted state change: what its event records, beside the revision."""

    id: str
    type: TransitionType
    at: Timestamp
    run_id: str | None
    item_id: str | None
    data: dict[str, Any]


class Event(RuntimeRecord):
    """One line of ``events.jsonl``."""

    schema_version: Literal[1]
    event_id: str
    type: TransitionType
    plan_id: str
    state_revision: int = Field(ge=1)
    transition_id: str
    at: Timestamp
    run_id: str | None
    item_id: str | None
    data: dict[str, Any]


def new_transition(
    transition_type: TransitionType,
    at: datetime,
    *,
    run_id: str | None,
    item_id: str | None,
    data: dict[str, Any] | None = None,
) -> Transition:
    """A transition with a fresh unique ID."""
    return Transition(
        id=str(uuid.uuid4()),
        type=transition_type,
        at=format_timestamp(at),
        run_id=run_id,
        item_id=item_id,
        data=dict(data or {}),
    )


def event_for(plan_id: str, state_revision: int, transition: Transition) -> Event:
    """The event that records ``transition`` at ``state_revision``, with a fresh event ID."""
    return Event(
        schema_version=EVENT_SCHEMA_VERSION,
        event_id=str(uuid.uuid4()),
        type=transition.type,
        plan_id=plan_id,
        state_revision=state_revision,
        transition_id=transition.id,
        at=transition.at,
        run_id=transition.run_id,
        item_id=transition.item_id,
        data=transition.data,
    )


def serialize_event(event: Event) -> bytes:
    """One line of compact JSON with its newline."""
    document = event.model_dump(mode="json", by_alias=True)
    return (json.dumps(document, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def append_event(path: Path, event: Event) -> None:
    """Append ``event`` as one complete line and sync it to disk."""
    line = serialize_event(event)
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        written = os.write(descriptor, line)
        if written != len(line):
            raise OSError(f"only {written} of {len(line)} bytes of an event reached {path}")
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def read_events(path: Path) -> list[Event]:
    """Every event of the log, oldest first."""
    if not path.exists():
        return []
    return [
        Event.model_validate_json(line) for line in path.read_bytes().splitlines() if line.strip()
    ]


_TAIL_CHUNK = 4096


def _last_line(path: Path) -> bytes | None:
    """The last non-blank line of ``path``, read backwards from its end; ``None`` if none."""
    try:
        handle = path.open("rb")
    except FileNotFoundError:
        return None
    with handle:
        position = handle.seek(0, os.SEEK_END)
        buffer = b""
        while position > 0:
            size = min(_TAIL_CHUNK, position)
            position -= size
            handle.seek(position)
            buffer = handle.read(size) + buffer
            stripped = buffer.rstrip()
            index = stripped.rfind(b"\n")
            if index >= 0:
                return stripped[index + 1 :]
        stripped = buffer.strip()
        return stripped or None


@dataclass(frozen=True)
class LastEvent:
    """The last line of the log: nothing, an event, or a line that does not parse."""

    event: Event | None
    readable: bool

    @property
    def empty(self) -> bool:
        return self.readable and self.event is None


def last_event(path: Path) -> LastEvent:
    """The last event of the log without reading the whole file. Nothing is written."""
    line = _last_line(path)
    if line is None:
        return LastEvent(None, True)
    try:
        return LastEvent(Event.model_validate_json(line), True)
    except ValidationError:
        return LastEvent(None, False)

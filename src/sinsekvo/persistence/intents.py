"""Intent records: written once, before a mutating upstream operation or a completion write.

An intent states what is about to happen and what the repository looked like
before, so that reconciliation can tell whether the operation took place. A
record is created exclusively and is never overwritten.
"""

import json
import uuid
from datetime import datetime
from typing import Any, Final, Literal

from pydantic import Field

from sinsekvo.core.atomic import create_exclusive_bytes
from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.fields import Sha256Value, Timestamp
from sinsekvo.errors import BlockedError
from sinsekvo.persistence.records import RuntimeRecord
from sinsekvo.persistence.runtime import RuntimePaths, target_prefix

INTENT_SCHEMA_VERSION: Final = 1
INTENT_EXISTS = "intent.exists"

Operation = Literal[
    "create-change",
    "implement-change",
    "archive-change",
    "complete-item",
    "record-completion",
]


class IntentRecord(RuntimeRecord):
    """One intent record."""

    schema_version: Literal[1]
    intent_id: str
    operation: Operation
    plan_id: str
    plan_digest: Sha256Value
    item_id: str | None
    change_id: str | None
    stage: str | None
    attempt: int | None = Field(ge=1)
    run_id: str
    recorded_at: Timestamp
    pre_operation: dict[str, Any]


def stage_intent_name(item_id: str, stage: str, attempt: int) -> str:
    """The record written before a stage attempt's upstream work."""
    return f"{target_prefix(item_id)}-{stage}-{attempt}.json"


def completion_intent_name(item_id: str | None) -> str:
    """The record written before an item's or the plan's completion is persisted."""
    return f"{target_prefix(item_id)}-complete.json"


def write_intent(
    paths: RuntimePaths,
    name: str,
    *,
    operation: Operation,
    plan_digest: str,
    item_id: str | None,
    change_id: str | None,
    stage: str | None,
    attempt: int | None,
    run_id: str,
    at: datetime,
    pre_operation: dict[str, Any],
) -> str:
    """Create ``intents/<name>`` and return its repository-relative path."""
    record = IntentRecord(
        schema_version=INTENT_SCHEMA_VERSION,
        intent_id=str(uuid.uuid4()),
        operation=operation,
        plan_id=paths.plan_id,
        plan_digest=plan_digest,
        item_id=item_id,
        change_id=change_id,
        stage=stage,
        attempt=attempt,
        run_id=run_id,
        recorded_at=format_timestamp(at),
        pre_operation=pre_operation,
    )
    path = paths.intents_dir / name
    data = json.dumps(record.model_dump(mode="json", by_alias=True), indent=2) + "\n"
    try:
        create_exclusive_bytes(path, data.encode("utf-8"))
    except FileExistsError as error:
        raise BlockedError(
            f"intent record {paths.relative(path)} already exists; an earlier operation was "
            "interrupted and must be reconciled first",
            code=INTENT_EXISTS,
            remediation="inspect the intent record and the repository before continuing",
        ) from error
    return paths.relative(path)


def read_intent(paths: RuntimePaths, relative: str) -> IntentRecord:
    """Read an intent record by the repository-relative path stored in the state."""
    return IntentRecord.model_validate_json((paths.layout.root / relative).read_bytes())

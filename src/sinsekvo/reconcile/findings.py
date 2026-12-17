"""Findings: every difference between a plan's records and the repository, with its action.

A finding has a stable code and exactly one action: ``repair`` (applied by
``run recover`` and ``run start`` under the lock), ``confirm`` (needs the
explicit option the finding names), ``review`` (the plan must be reviewed and
approved) or ``resolve`` (a human must change the repository). A code is
never reused for another meaning, and a finding with a code that is not
listed here cannot be built.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal

Action = Literal["repair", "confirm", "review", "resolve"]

PLAN_INVALID: Final = "plan.invalid"
APPROVAL_MISSING: Final = "approval.missing"
APPROVAL_DIGEST_MISMATCH: Final = "approval.digest_mismatch"
STATE_MISSING: Final = "state.missing"
STATE_INVALID: Final = "state.invalid"
EVENTS_MISSING: Final = "events.missing"
EVENTS_INCONSISTENT: Final = "events.inconsistent"
RUN_INTERRUPTED: Final = "run.interrupted"
LOCK_ABANDONED: Final = "lock.abandoned"
LOCK_OWNERSHIP_AMBIGUOUS: Final = "lock.ownership_ambiguous"
PROVENANCE_CHANGED: Final = "provenance.changed"
ITEM_ARCHIVED_UNRECORDED: Final = "item.archived_unrecorded"
ITEM_ARCHIVE_UNVERIFIED: Final = "item.archive_unverified"
ITEM_ACTIVE_AND_ARCHIVED: Final = "item.active_and_archived"
ITEM_CHANGE_MISSING: Final = "item.change_missing"
ITEM_ARCHIVE_AMBIGUOUS: Final = "item.archive_ambiguous"
ITEM_COMPLETION_CONTRADICTED: Final = "item.completion_contradicted"
CHECKBOX_MISSING: Final = "plan.checkbox_missing"
CHECKBOX_WITHOUT_COMPLETION: Final = "plan.checkbox_without_completion"
STAGES_MISMATCH: Final = "plan.stages_mismatch"
VERIFICATION_STALE: Final = "verification.stale"
ACCEPTANCE_UNRECORDED: Final = "plan.acceptance_unrecorded"
COMPLETION_RECORD_MISSING: Final = "metadata.completion_missing"
COMPLETION_RECORD_MISMATCH: Final = "metadata.completion_mismatch"
METADATA_INVALID: Final = "metadata.invalid"
ARCHIVE_PENDING: Final = "archive.pending"
ARCHIVE_POLICY_PENDING: Final = "archive.policy_pending"

ALL_CODES: Final = frozenset(
    {
        PLAN_INVALID,
        APPROVAL_MISSING,
        APPROVAL_DIGEST_MISMATCH,
        STATE_MISSING,
        STATE_INVALID,
        EVENTS_MISSING,
        EVENTS_INCONSISTENT,
        RUN_INTERRUPTED,
        LOCK_ABANDONED,
        LOCK_OWNERSHIP_AMBIGUOUS,
        PROVENANCE_CHANGED,
        ITEM_ARCHIVED_UNRECORDED,
        ITEM_ARCHIVE_UNVERIFIED,
        ITEM_ACTIVE_AND_ARCHIVED,
        ITEM_CHANGE_MISSING,
        ITEM_ARCHIVE_AMBIGUOUS,
        ITEM_COMPLETION_CONTRADICTED,
        CHECKBOX_MISSING,
        CHECKBOX_WITHOUT_COMPLETION,
        STAGES_MISMATCH,
        VERIFICATION_STALE,
        ACCEPTANCE_UNRECORDED,
        COMPLETION_RECORD_MISSING,
        COMPLETION_RECORD_MISMATCH,
        METADATA_INVALID,
        ARCHIVE_PENDING,
        ARCHIVE_POLICY_PENDING,
    }
)

# Findings about the items, their checkboxes and the completion record: `list` calls them
# a discrepancy.
DISCREPANCIES: Final = frozenset(
    {
        ITEM_ARCHIVED_UNRECORDED,
        ITEM_ARCHIVE_UNVERIFIED,
        ITEM_ACTIVE_AND_ARCHIVED,
        ITEM_CHANGE_MISSING,
        ITEM_ARCHIVE_AMBIGUOUS,
        ITEM_COMPLETION_CONTRADICTED,
        CHECKBOX_MISSING,
        CHECKBOX_WITHOUT_COMPLETION,
        COMPLETION_RECORD_MISSING,
        COMPLETION_RECORD_MISMATCH,
        METADATA_INVALID,
    }
)


@dataclass(frozen=True)
class Finding:
    """One difference and the action it requires."""

    code: str
    action: Action
    item_id: str | None
    message: str
    remediation: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.code not in ALL_CODES:
            raise ValueError(f"finding code {self.code!r} is not a known code")

    def to_json(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "action": self.action,
            "itemId": self.item_id,
            "message": self.message,
            "remediation": self.remediation,
            "details": dict(self.details),
        }

    def to_text(self) -> str:
        target = "plan" if self.item_id is None else f"item {self.item_id}"
        return f"[{self.code}] {self.action} {target}: {self.message}"

"""Attempt budgets and the bounded failure policy.

A target's budget for a stage counts the attempts made under the current
approval. Re-invoking Apply never resets it; a revised and re-approved plan
is a human decision about the blocker and opens a new budget, while every
earlier attempt stays recorded. An attempt closed as ``interrupted`` (its
routing changed under it, or its outcome could not be proven) keeps its
number but uses no budget.
"""

from collections.abc import Sequence

from sinsekvo.execution.provenance import PROVENANCE_MISMATCH
from sinsekvo.persistence.state import Attempt, Blocker, FinalState, ItemState

ATTEMPTS_EXHAUSTED = "attempts.exhausted"
# Archive gate failures after the upstream archive happened; retrying Archive cannot fix them.
_ARCHIVED_ALREADY = frozenset(
    {
        "gate.archive_ambiguous",
        "gate.archive_content_changed",
        "gate.unrelated_change_touched",
        "gate.specs_unconfirmed",
        "gate.inputs_changed",
    }
)
# Blockers that only a human decision, recorded as a new approval, can resolve.
NEEDS_DECISION = frozenset({PROVENANCE_MISMATCH}) | _ARCHIVED_ALREADY
STAGE_BLOCKED = "stage.blocked"
STAGE_FAILED = "stage.failed"

Target = ItemState | FinalState


def open_attempt(attempts: Sequence[Attempt], stage: str | None = None) -> Attempt | None:
    """The attempt that is still open, of ``stage`` if given."""
    for attempt in attempts:
        if attempt.result == "open" and (stage is None or attempt.stage == stage):
            return attempt
    return None


def next_attempt_number(attempts: Sequence[Attempt], stage: str) -> int:
    """Attempt numbers count every attempt of the stage, under any approval."""
    return sum(1 for attempt in attempts if attempt.stage == stage) + 1


def used_budget(attempts: Sequence[Attempt], stage: str, approval_digest: str) -> int:
    """Attempts of ``stage`` under the approval; an ``interrupted`` attempt is not counted."""
    return sum(
        1
        for attempt in attempts
        if attempt.stage == stage
        and attempt.approval_digest == approval_digest
        and attempt.result != "interrupted"
    )


def has_budget(target: Target, stage: str, approval_digest: str, max_attempts: int) -> bool:
    """Whether another attempt of ``stage`` may be started under the current approval."""
    return used_budget(target.attempts, stage, approval_digest) < max_attempts


def is_resumable(target: Target, approval_digest: str, max_attempts: int) -> bool:
    """Whether a blocked target may continue under the current approval.

    A Verify block from exhausted repairs also needs Apply budget, because
    continuing it means repairing again. A provenance mismatch and an Archive
    gate failure after the archive happened are never resumed under the
    approval they occurred under: they need a human decision, which a revised
    and re-approved plan records.
    """
    blocker = target.blocker
    if blocker is None:
        return True
    if blocker.code in NEEDS_DECISION and blocker.approval_digest == approval_digest:
        return False
    if not has_budget(target, blocker.stage, approval_digest, max_attempts):
        return False
    if blocker.stage == "verify" and blocker.code == ATTEMPTS_EXHAUSTED:
        return has_budget(target, "apply", approval_digest, max_attempts)
    return True


def block(target: Target, blocker: Blocker) -> None:
    """Block ``target`` at its current stage."""
    target.status = "blocked"
    target.blocker = blocker

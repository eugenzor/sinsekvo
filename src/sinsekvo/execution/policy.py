"""Attempt budgets and the bounded failure policy.

A target's budget for a stage counts the attempts made under the current
approval. Re-invoking Apply never resets it; a revised and re-approved plan
is a human decision about the blocker and opens a new budget, while every
earlier attempt stays recorded. An attempt closed as ``interrupted`` (its
routing changed under it, or its outcome could not be proven) keeps its
number but uses no budget.

Apply is counted per round. A round begins each time an item enters
``apply``, and :func:`enter_apply` is the only way it does: when Propose
passed, when a failed verification returned it, when Verify could not start
because the change has open tasks, and when ``run start`` resumed it after a
failed verification. The Apply budget counts only the attempts of the
current round, so a failed verification always leaves room for its repair;
the Verify budget counts across rounds and so bounds the number of rounds.
Every budget is measured against the limit of the current configuration.
"""

from collections.abc import Sequence

from sinsekvo.execution.provenance import PROVENANCE_MISMATCH
from sinsekvo.execution.repair_policy import REPAIR_CODES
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
# Blockers that only a human decision can resolve: a new approval, or for a repair blocker
# also a configuration that admits the repair.
NEEDS_DECISION = frozenset({PROVENANCE_MISMATCH}) | _ARCHIVED_ALREADY | REPAIR_CODES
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


def _round_start(target: Target, stage: str) -> int:
    """The first attempt number that counts: the current round for Apply, else 1."""
    if stage == "apply" and isinstance(target, ItemState):
        return target.apply_round_start
    return 1


def used_budget(target: Target, stage: str, approval_digest: str) -> int:
    """Counted attempts of ``stage`` under the approval, of the current round for Apply.

    An ``interrupted`` attempt is not counted.
    """
    first = _round_start(target, stage)
    return sum(
        1
        for attempt in target.attempts
        if attempt.stage == stage
        and attempt.number >= first
        and attempt.approval_digest == approval_digest
        and attempt.result != "interrupted"
    )


def has_budget(target: Target, stage: str, approval_digest: str, max_attempts: int) -> bool:
    """Whether another attempt of ``stage`` may be started under the current approval."""
    return used_budget(target, stage, approval_digest) < max_attempts


def exhausted_message(
    target: Target, stage: str, approval_digest: str, max_attempts: int, last: str | None = None
) -> str:
    """`` `<stage>` used <n> of <m> attempts under the current approval``, with the last failure."""
    used = used_budget(target, stage, approval_digest)
    message = f"`{stage}` used {used} of {max_attempts} attempts under the current approval"
    return message if last is None else f"{message}; last: {last}"


def enter_apply(item: ItemState) -> None:
    """Set the item to ``apply`` in a new round, without a current verification."""
    item.stage = "apply"
    item.verification = None
    item.apply_round_start = next_attempt_number(item.attempts, "apply")


def is_resumable(target: Target, approval_digest: str, max_attempts: int) -> bool:
    """Whether a blocked target may continue under the current approval.

    A Verify block from exhausted repairs needs only Verify budget: the item
    then resumes at Apply in a new round. A provenance mismatch, an Archive
    gate failure after the archive happened and a repair blocker are never
    resumed by this rule under the approval they occurred under: they need a
    human decision, which a revised and re-approved plan records (a repair
    blocker may also be resolved by the configuration, which ``run start``
    asks the repair policy about).
    """
    blocker = target.blocker
    if blocker is None:
        return True
    if blocker.code in NEEDS_DECISION and blocker.approval_digest == approval_digest:
        return False
    return has_budget(target, blocker.stage, approval_digest, max_attempts)


def remedies(codes: set[str]) -> str:
    """What resolves blockers with ``codes``: a plan revision always, and what else helps."""
    found = ["resolve the blocker, revise the plan and approve it again"]
    if ATTEMPTS_EXHAUSTED in codes:
        found.append(
            "raise `execution.max_attempts_per_stage` in sinsekvo/config.yaml and start again "
            "with the provenance acknowledgement"
        )
    if codes & REPAIR_CODES:
        found.append(
            "widen `execution.adaptive_repair.paths` or raise "
            "`execution.adaptive_repair.max_per_plan` in sinsekvo/config.yaml so that the repair "
            "is admitted, and start again with the provenance acknowledgement"
        )
    return "; or ".join(found)


def block(target: Target, blocker: Blocker) -> None:
    """Block ``target`` at its current stage."""
    target.status = "blocked"
    target.blocker = blocker

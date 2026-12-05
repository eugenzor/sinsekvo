"""Archive matching: whether an unrecorded archive directory is the item's verified archive.

A directory with the right name is never enough. It counts only when the
plan owns the change and sanctioned the archive (an open Archive attempt with
its intent), the passed verification and its evidence still stand, and the
Archive gate holds: one new directory whose content is the verified change,
no unrelated change touched, the base specifications reflecting the delta and
the other verified inputs unchanged.
"""

from dataclasses import dataclass

from sinsekvo.execution.completion import archive_exit
from sinsekvo.execution.gates import GateFailure
from sinsekvo.execution.policy import open_attempt
from sinsekvo.persistence.intents import IntentRecord, read_intent
from sinsekvo.persistence.state import ItemState
from sinsekvo.reconcile.observe import Observation
from sinsekvo.verification.evidence import current_digest


@dataclass(frozen=True)
class ArchiveMatch:
    """The verdict on one archive directory: its path, or why it is not the item's."""

    path: str
    matched: bool
    reasons: tuple[str, ...]


def sanctioned_intent(
    observation: Observation, item_id: str, record: ItemState
) -> IntentRecord | None:
    """The intent of the item's open Archive attempt, if it names this plan, item and change."""
    if record.stage != "archive":
        return None
    attempt = open_attempt(record.attempts, "archive")
    if attempt is None or attempt.intent is None:
        return None
    try:
        intent = read_intent(observation.paths, attempt.intent)
    except (OSError, ValueError):
        return None
    expected = ("archive-change", observation.plan_id, item_id, record.change_id)
    if (intent.operation, intent.plan_id, intent.item_id, intent.change_id) != expected:
        return None
    return intent


def match_archive(
    observation: Observation, item_id: str, record: ItemState, *, full: bool
) -> ArchiveMatch:
    """Judge the single archive of a not completed item whose change is no longer active.

    At light depth the Archive gate itself is not run, because it reads and
    hashes files; ownership, the intent and the evidence file are still checked.
    """
    archive = observation.archives_of(record.change_id)[0]
    path = observation.relative(archive)
    reasons: list[str] = []
    intent = sanctioned_intent(observation, item_id, record)
    if intent is None:
        reasons.append("no open Archive attempt with its intent sanctioned this archive")
    verification = record.verification
    if verification is None:
        reasons.append("no passed verification is recorded")
    elif current_digest(observation.paths, verification.evidence) != verification.evidence.digest:
        reasons.append(f"verification evidence {verification.evidence.path} changed or is gone")
    if reasons or not full or intent is None or verification is None:
        return ArchiveMatch(path, not reasons, tuple(reasons))
    outcome = archive_exit(
        observation.workspace,
        intent,
        record.change_id,
        verification.fingerprint,
        active=observation.active,
    )
    if isinstance(outcome, GateFailure):
        return ArchiveMatch(path, False, (f"[{outcome.code}] {outcome.message}",))
    return ArchiveMatch(outcome.path, True, ())

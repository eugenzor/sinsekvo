"""The entry and exit gates of the stages, against OpenSpec and the repository.

A gate returns ``None`` when it holds and a :class:`GateFailure` naming the
code otherwise. Gates only read: the adapter's read-only queries, the disk
and the evidence document.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.verification.evidence import (
    Evidence,
    ExplorationEvidence,
    VerificationEvidence,
)
from sinsekvo.verification.fingerprint import Fingerprint, differing_parts

CHANGE_MISSING = "gate.change_missing"
SCOPE_CONFLICT = "gate.scope_conflict"
BLOCKING_FINDINGS = "gate.blocking_findings"
ARTIFACTS_INCOMPLETE = "gate.artifacts_incomplete"
VALIDATION_FAILED = "gate.validation_failed"
TASKS_INCOMPLETE = "gate.tasks_incomplete"
CHECKS_MISSING = "gate.checks_missing"
CHECKS_FAILED = "gate.checks_failed"
CRITERIA_UNMAPPED = "gate.criteria_unmapped"
CRITERIA_UNMET = "gate.criteria_unmet"
FINGERPRINT_STALE = "gate.fingerprint_stale"
REPORT_MISSING = "gate.report_missing"

_READY = frozenset({"done", "skipped"})


@dataclass(frozen=True)
class GateFailure:
    code: str
    message: str


def change_active(adapter: OpenSpecAdapter, change_id: str) -> bool:
    return change_id in adapter.list_changes().names()


def require_active(adapter: OpenSpecAdapter, change_id: str) -> GateFailure | None:
    if change_active(adapter, change_id):
        return None
    return GateFailure(CHANGE_MISSING, f"OpenSpec change `{change_id}` is not active")


def _blocking_findings(evidence: Evidence) -> GateFailure | None:
    blocking = evidence.blocking_findings()
    if not blocking:
        return None
    return GateFailure(
        BLOCKING_FINDINGS,
        "the evidence reports unresolved findings: "
        + "; ".join(f"{finding.severity}: {finding.message}" for finding in blocking),
    )


def explore_exit(evidence: Evidence) -> GateFailure | None:
    if isinstance(evidence, ExplorationEvidence) and evidence.scope_conflicts:
        return GateFailure(
            SCOPE_CONFLICT,
            "exploration found scope conflicts: " + "; ".join(evidence.scope_conflicts),
        )
    return _blocking_findings(evidence)


def _strictly_valid(adapter: OpenSpecAdapter, change_id: str) -> GateFailure | None:
    validation = adapter.validate_change(change_id)
    if validation.valid:
        return None
    issues = "; ".join(f"{issue.level}: {issue.message}" for issue in validation.issues)
    return GateFailure(VALIDATION_FAILED, f"strict validation of `{change_id}` failed: {issues}")


def _tasks_complete(adapter: OpenSpecAdapter, change_id: str) -> GateFailure | None:
    progress = adapter.apply_progress(change_id).progress
    if progress.total >= 1 and progress.remaining == 0:
        return None
    return GateFailure(
        TASKS_INCOMPLETE,
        f"`{change_id}` has {progress.remaining} of {progress.total} task(s) remaining"
        + ("; a change needs at least one task" if progress.total == 0 else ""),
    )


def propose_exit(
    adapter: OpenSpecAdapter, change_id: str, evidence: Evidence
) -> GateFailure | None:
    missing = require_active(adapter, change_id)
    if missing is not None:
        return missing
    status = adapter.change_status(change_id)
    states = {artifact.id: artifact.status for artifact in status.artifacts}
    unready = [
        f"{artifact} ({states.get(artifact, 'absent')})"
        for artifact in status.apply_requires
        if states.get(artifact) not in _READY
    ]
    if unready:
        return GateFailure(
            ARTIFACTS_INCOMPLETE,
            "artifacts required before implementation are not ready: " + ", ".join(unready),
        )
    return _strictly_valid(adapter, change_id) or _blocking_findings(evidence)


def apply_exit(adapter: OpenSpecAdapter, change_id: str, evidence: Evidence) -> GateFailure | None:
    return (
        require_active(adapter, change_id)
        or _tasks_complete(adapter, change_id)
        or _blocking_findings(evidence)
    )


def _checks(
    evidence: VerificationEvidence, configured: Sequence[Sequence[str]]
) -> GateFailure | None:
    if not evidence.checks:
        return GateFailure(CHECKS_MISSING, "the verification lists no executed check")
    executed = [list(check.argv) for check in evidence.checks]
    missing = [list(check) for check in configured if list(check) not in executed]
    if missing:
        return GateFailure(
            CHECKS_MISSING,
            "configured checks were not run: " + "; ".join(repr(check) for check in missing),
        )
    failed = [check for check in evidence.checks if check.result != "passed"]
    if failed:
        return GateFailure(
            CHECKS_FAILED,
            "checks failed: "
            + "; ".join(f"{check.argv!r} exited with {check.exit_code}" for check in failed),
        )
    return None


def _criteria(evidence: VerificationEvidence, criteria: Sequence[str]) -> GateFailure | None:
    reported = Counter(result.criterion for result in evidence.criteria)
    expected = Counter(criteria)
    if reported != expected:
        missing = sorted((expected - reported).elements())
        extra = sorted((reported - expected).elements())
        details = []
        if missing:
            details.append("not mapped: " + "; ".join(missing))
        if extra:
            details.append("not criteria of the target or mapped twice: " + "; ".join(extra))
        return GateFailure(
            CRITERIA_UNMAPPED,
            "the evidence must map every acceptance criterion exactly once; " + ", ".join(details),
        )
    unmet = [result.criterion for result in evidence.criteria if result.result != "met"]
    if unmet:
        return GateFailure(CRITERIA_UNMET, "criteria not met: " + "; ".join(unmet))
    return None


def verification_exit(
    evidence: Evidence,
    *,
    checks: Sequence[Sequence[str]],
    criteria: Sequence[str],
    current: Fingerprint,
) -> GateFailure | None:
    """The rules every passed verification meets, for an item or the final stage."""
    if not isinstance(evidence, VerificationEvidence):
        raise TypeError("verification gates need verification evidence")
    failure = (
        _blocking_findings(evidence) or _checks(evidence, checks) or _criteria(evidence, criteria)
    )
    if failure is not None:
        return failure
    stale = differing_parts(evidence.fingerprint, current)
    if stale:
        return GateFailure(
            FINGERPRINT_STALE,
            "the inputs changed since the verifier's fingerprint: " + ", ".join(stale),
        )
    return None


def verify_item_exit(adapter: OpenSpecAdapter, change_id: str) -> GateFailure | None:
    """The OpenSpec part of an item's Verify gate: still active, valid and complete."""
    return (
        require_active(adapter, change_id)
        or _strictly_valid(adapter, change_id)
        or _tasks_complete(adapter, change_id)
    )

"""Final acceptance that was decided but not recorded: the final intent without its state.

The final intent is written before the state records ``plan.completed``. A
crash in between leaves the final attempt open and the intent on disk. The
acceptance is finished from the recorded evidence only if the evidence file
and ``report.md`` still have the recorded digests and the final gate holds.
"""

from dataclasses import dataclass

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.errors import SinsekvoError
from sinsekvo.execution import gates
from sinsekvo.execution.completion import report_problem
from sinsekvo.execution.policy import open_attempt
from sinsekvo.persistence.intents import IntentRecord, completion_intent_name, read_intent
from sinsekvo.persistence.state import EvidenceRef, PlanState
from sinsekvo.plans.directory import REPORT_FILE
from sinsekvo.plans.models import PlanDocument
from sinsekvo.reconcile.observe import Observation
from sinsekvo.verification.evidence import (
    AcceptedEvidence,
    current_digest,
    load_evidence,
    require_match,
)
from sinsekvo.verification.fingerprint import compute_fingerprint

FINAL_INTENT = completion_intent_name(None)


@dataclass(frozen=True)
class PendingAcceptance:
    """Whether a decided acceptance is pending, and the evidence to finish it with."""

    intent: IntentRecord
    evidence: AcceptedEvidence | None
    reasons: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return self.evidence is not None and not self.reasons


def pending_acceptance(
    observation: Observation, state: PlanState, document: PlanDocument
) -> PendingAcceptance | None:
    """The pending acceptance of the open final attempt; ``None`` if there is none."""
    attempt = open_attempt(state.final.attempts, "verify")
    approval = state.approval
    if attempt is None or approval is None or FINAL_INTENT not in observation.intents:
        return None
    try:
        intent = read_intent(
            observation.paths, observation.relative(observation.paths.intents_dir / FINAL_INTENT)
        )
    except (OSError, ValueError):
        return None
    if intent.operation != "record-completion" or intent.plan_digest != approval.digest:
        return None
    reasons: list[str] = []
    evidence: AcceptedEvidence | None = None
    try:
        ref = EvidenceRef.model_validate(intent.pre_operation.get("finalEvidence"))
    except ValueError:
        return PendingAcceptance(intent, None, ("the intent names no final evidence",))
    if current_digest(observation.paths, ref) != ref.digest:
        reasons.append(f"final evidence {ref.path} changed or is gone")
    else:
        try:
            evidence = load_evidence(observation.paths, ref.path)
            require_match(
                evidence.document,
                plan_id=observation.plan_id,
                item_id=None,
                stage="verify",
                attempt=attempt.number,
                outcome="passed",
            )
        except SinsekvoError as error:
            reasons.append(error.message)
            evidence = None
    workspace = observation.workspace
    report = workspace.layout.plans_dir / observation.plan_id / REPORT_FILE
    problem = report_problem(workspace, observation.plan_id)
    if problem is not None:
        reasons.append(problem.message)
    elif sha256_digest(report.read_bytes()) != intent.pre_operation.get("reportDigest"):
        reasons.append(f"{workspace.layout.relative(report)} changed after the acceptance")
    if any(record.status != "completed" for record in state.items.values()):
        reasons.append("not every item is completed")
    if evidence is not None and not reasons:
        failure = gates.verification_exit(
            evidence.document,
            checks=workspace.loaded.config.verification.final_checks,
            criteria=document.plan.criteria,
            current=compute_fingerprint(workspace.layout.root, workspace.openspec_dir, None),
        )
        if failure is not None:
            reasons.append(f"[{failure.code}] {failure.message}")
    return PendingAcceptance(intent, evidence, tuple(reasons))

"""Building evidence documents for tests and for the simulated agent."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sinsekvo.verification.evidence import EVIDENCE_SCHEMA_VERSION, KIND_OF_STAGE

RECORDED_AT = "2026-12-03T10:00:00Z"


def evidence_document(
    *,
    plan_id: str,
    item_id: str | None,
    stage: str,
    attempt: int,
    outcome: str = "passed",
    findings: Sequence[dict[str, Any]] = (),
    summary: str = "The stage did its work.",
    schema_version: int = EVIDENCE_SCHEMA_VERSION,
    **members: Any,
) -> dict[str, Any]:
    """An evidence document of the kind that belongs to ``stage``, with defaults for its kind.

    Version 2 by default; ``schema_version=1`` writes a document of the
    earlier version, as a release before adaptive repair wrote it.
    """
    kind = KIND_OF_STAGE[stage]
    document: dict[str, Any] = {
        "schemaVersion": schema_version,
        "kind": kind,
        "planId": plan_id,
        "itemId": item_id,
        "stage": stage,
        "attempt": attempt,
        "outcome": outcome,
        "summary": summary,
        "findings": list(findings),
        "recordedAt": RECORDED_AT,
    }
    if kind == "exploration":
        document.update(scopeConflicts=[], references=[])
    if kind == "verification":
        document.update(checks=[], criteria=[], fingerprint=None, review="Reviewed.")
    if members.get("kind", kind) == "implementation" and schema_version >= 2:
        document.update(adaptiveRepairs=[])
    document.update(members)
    return document


def version_1_document(**arguments: Any) -> dict[str, Any]:
    """An evidence document of schema version 1."""
    return evidence_document(schema_version=1, **arguments)


def adaptive_repair(
    file: str, reason: str = "The test failed for a reason outside the item."
) -> dict[str, str]:
    """One entry of ``adaptiveRepairs``."""
    return {"file": file, "reason": reason}


def outside_finding(
    file: str, message: str = "The test fails for a reason the item did not cause."
) -> dict[str, Any]:
    """A major finding of origin ``outside`` that names the file to repair."""
    return {"severity": "major", "message": message, "file": file, "origin": "outside"}


def check_run(argv: Sequence[str], exit_code: int = 0) -> dict[str, Any]:
    return {
        "argv": list(argv),
        "exitCode": exit_code,
        "result": "passed" if exit_code == 0 else "failed",
        "startedAt": RECORDED_AT,
        "finishedAt": RECORDED_AT,
    }


def criteria_met(criteria: Sequence[str]) -> list[dict[str, Any]]:
    return [
        {"criterion": criterion, "result": "met", "evidence": [f"shown for: {criterion}"]}
        for criterion in criteria
    ]


def write_evidence(repo: Path, plan_id: str, name: str, document: dict[str, Any]) -> str:
    """Write ``document`` into the plan's evidence directory; return its repository path."""
    relative = f"sinsekvo/.runtime/{plan_id}/evidence/{name}"
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return relative

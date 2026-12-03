"""Building evidence documents for tests and for the simulated agent."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sinsekvo.verification.evidence import KIND_OF_STAGE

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
    **members: Any,
) -> dict[str, Any]:
    """An evidence document of the kind that belongs to ``stage``, with defaults for its kind."""
    kind = KIND_OF_STAGE[stage]
    document: dict[str, Any] = {
        "schemaVersion": 1,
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
    document.update(members)
    return document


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

"""Evidence files, schema version 1: what a stage worker hands to ``run transition``.

An evidence file must lie, with links resolved, inside the plan's
``evidence/`` directory, be a regular file of at most 1 MiB and hold one JSON
object of the kind that belongs to its stage. Sinsekvo reads it, records its
path and digest, and never changes or deletes it.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, Self

from pydantic import Field, ValidationError, model_validator

from sinsekvo.core.fields import NonBlankText, RelativePathText, Timestamp
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.errors import InvalidInputError
from sinsekvo.persistence.records import RuntimeRecord, describe_validation_error
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import EvidenceRef, StageName
from sinsekvo.verification.fingerprint import Fingerprint

EVIDENCE_SCHEMA_VERSION: Final = 1
MAX_EVIDENCE_BYTES: Final = 1024 * 1024

EVIDENCE_OUTSIDE_RUNTIME = "evidence.outside_runtime"
EVIDENCE_INVALID = "evidence.invalid"
EVIDENCE_MISMATCH = "evidence.mismatch"

Outcome = Literal["passed", "failed", "blocked"]
Severity = Literal["critical", "major", "minor", "info"]
EvidenceKind = Literal["exploration", "proposal", "implementation", "verification", "archive"]

BLOCKING_SEVERITIES: Final = frozenset({"critical", "major"})
KIND_OF_STAGE: Final[dict[str, EvidenceKind]] = {
    "explore": "exploration",
    "propose": "proposal",
    "apply": "implementation",
    "verify": "verification",
    "archive": "archive",
}


class EvidenceFinding(RuntimeRecord):
    """One observation of the worker; ``file`` and ``line`` are optional."""

    severity: Severity
    message: NonBlankText
    file: RelativePathText | None = None
    line: int | None = Field(default=None, ge=1)


class _Evidence(RuntimeRecord):
    schema_version: Literal[1]
    plan_id: str
    item_id: str | None
    stage: StageName
    attempt: int = Field(ge=1)
    outcome: Outcome
    summary: NonBlankText
    findings: list[EvidenceFinding]
    recorded_at: Timestamp

    def blocking_findings(self) -> list[EvidenceFinding]:
        return [finding for finding in self.findings if finding.severity in BLOCKING_SEVERITIES]


class ExplorationEvidence(_Evidence):
    kind: Literal["exploration"]
    scope_conflicts: list[NonBlankText]
    references: list[str]


class ProposalEvidence(_Evidence):
    kind: Literal["proposal"]


class ImplementationEvidence(_Evidence):
    kind: Literal["implementation"]


class ArchiveEvidence(_Evidence):
    kind: Literal["archive"]


class CheckRun(RuntimeRecord):
    """One executed check: its exact argument array and exit code."""

    argv: list[NonBlankText] = Field(min_length=1)
    exit_code: int
    result: Literal["passed", "failed"]
    started_at: Timestamp
    finished_at: Timestamp

    @model_validator(mode="after")
    def _result_matches_exit_code(self) -> Self:
        if (self.result == "passed") != (self.exit_code == 0):
            raise ValueError("result must be `passed` exactly when exitCode is 0")
        return self


class CriterionResult(RuntimeRecord):
    """How one acceptance criterion was judged and what shows it."""

    criterion: NonBlankText
    result: Literal["met", "unmet"]
    evidence: list[NonBlankText] = Field(min_length=1)


class VerificationEvidence(_Evidence):
    kind: Literal["verification"]
    checks: list[CheckRun]
    criteria: list[CriterionResult]
    fingerprint: Fingerprint
    review: NonBlankText

    @model_validator(mode="after")
    def _failure_has_findings(self) -> Self:
        if self.outcome == "failed" and not self.findings:
            raise ValueError("a failed verification must report at least one finding")
        return self


Evidence = (
    ExplorationEvidence
    | ProposalEvidence
    | ImplementationEvidence
    | VerificationEvidence
    | ArchiveEvidence
)

_MODELS: Final[dict[str, type[Evidence]]] = {
    "exploration": ExplorationEvidence,
    "proposal": ProposalEvidence,
    "implementation": ImplementationEvidence,
    "verification": VerificationEvidence,
    "archive": ArchiveEvidence,
}


@dataclass(frozen=True)
class AcceptedEvidence:
    """A validated evidence document with the reference recorded in the state."""

    document: Evidence
    ref: EvidenceRef


def _invalid(label: str, detail: str) -> InvalidInputError:
    return InvalidInputError(
        f"evidence {label} is invalid: {detail}",
        code=EVIDENCE_INVALID,
        remediation="write evidence that follows the schema of its stage",
    )


def _contained_path(paths: RuntimePaths, argument: str) -> tuple[Path, str]:
    """The resolved file and its repository-relative path inside the evidence directory."""
    candidate = Path(argument)
    if not candidate.is_absolute():
        candidate = paths.layout.root / candidate
    evidence_root = paths.evidence_dir.resolve()
    resolved = candidate.resolve()
    if resolved == evidence_root or not resolved.is_relative_to(evidence_root):
        raise InvalidInputError(
            f"evidence {argument} does not lie inside {paths.relative(paths.evidence_dir)}/",
            code=EVIDENCE_OUTSIDE_RUNTIME,
            remediation=f"write the evidence file under {paths.relative(paths.evidence_dir)}/",
        )
    inside = resolved.relative_to(evidence_root).as_posix()
    return resolved, f"{paths.relative(paths.evidence_dir)}/{inside}"


def parse_evidence(raw: bytes, label: str) -> Evidence:
    """Validate the bytes of one evidence document; ``label`` names it in the error.

    This is the whole schema: one JSON object, the schema version, the kind
    and the model of that kind. Whoever needs to know whether a document is
    evidence, including the examples in the bundled skills, asks here.
    """
    try:
        document = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise _invalid(label, f"it is not JSON ({error})") from error
    if not isinstance(document, dict):
        raise _invalid(label, "it must be one JSON object")
    version = document.get("schemaVersion")
    if type(version) is not int or version != EVIDENCE_SCHEMA_VERSION:
        raise _invalid(label, f"schemaVersion must be {EVIDENCE_SCHEMA_VERSION}")
    kind = document.get("kind")
    model = _MODELS.get(kind) if isinstance(kind, str) else None
    if model is None:
        raise _invalid(label, f"kind {kind!r} is not one of {', '.join(_MODELS)}")
    try:
        return model.model_validate_json(raw)
    except ValidationError as error:
        raise _invalid(label, describe_validation_error(error)) from error


def load_evidence(paths: RuntimePaths, argument: str) -> AcceptedEvidence:
    """Read and validate the evidence file named by ``argument``. The file is never changed."""
    resolved, relative = _contained_path(paths, argument)
    if not resolved.is_file():
        raise _invalid(relative, "it is not an existing regular file")
    if resolved.stat().st_size > MAX_EVIDENCE_BYTES:
        raise _invalid(relative, f"it is larger than {MAX_EVIDENCE_BYTES} bytes")
    raw = resolved.read_bytes()
    parsed = parse_evidence(raw, relative)
    return AcceptedEvidence(parsed, EvidenceRef(path=relative, digest=sha256_digest(raw)))


def require_match(
    evidence: Evidence,
    *,
    plan_id: str,
    item_id: str | None,
    stage: str,
    attempt: int,
    outcome: Outcome,
) -> None:
    """Fail with ``evidence.mismatch`` unless the evidence describes exactly this transition."""
    expected = {
        "planId": plan_id,
        "itemId": item_id,
        "stage": stage,
        "attempt": attempt,
        "outcome": outcome,
        "kind": KIND_OF_STAGE[stage],
    }
    actual = {
        "planId": evidence.plan_id,
        "itemId": evidence.item_id,
        "stage": evidence.stage,
        "attempt": evidence.attempt,
        "outcome": evidence.outcome,
        "kind": evidence.kind,
    }
    differences = [
        f"{member} is {actual[member]!r}, expected {value!r}"
        for member, value in expected.items()
        if actual[member] != value
    ]
    if differences:
        raise InvalidInputError(
            "the evidence describes another transition: " + "; ".join(differences),
            code=EVIDENCE_MISMATCH,
            remediation="submit the evidence written for this target, stage, attempt and outcome",
        )


def current_digest(paths: RuntimePaths, ref: EvidenceRef) -> str | None:
    """The digest of a recorded evidence file now; ``None`` if it can no longer be read."""
    try:
        return sha256_digest((paths.layout.root / ref.path).read_bytes())
    except OSError:
        return None

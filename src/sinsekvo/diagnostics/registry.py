"""The registry of diagnostic checks and the report they produce.

A check inspects one aspect of the environment and returns findings. Checks
run in registration order; a check is skipped, without findings, when a check
it requires failed or was itself skipped. Later components register further
checks, and execution preflight reuses the same report.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sinsekvo.agents.overrides import HostEnvironment
from sinsekvo.config import LoadedConfig
from sinsekvo.errors import SinsekvoError
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.sync import SyncPlan
from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.output import diagnostic

Severity = Literal["error", "warning", "info"]
Purpose = Literal["doctor", "execution"]
CheckStatus = Literal["passed", "warning", "failed", "skipped"]

FALLBACK_REMEDIATION = "resolve the reported problem, then run `sinsekvo doctor` again"

_STATUS_LABELS: dict[CheckStatus, str] = {
    "passed": "ok",
    "warning": "warning",
    "failed": "FAILED",
    "skipped": "skipped",
}


@dataclass(frozen=True)
class Finding:
    """One observation of a check."""

    check: str
    severity: Severity
    message: str
    remediation: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "severity": self.severity,
            "message": self.message,
            "remediation": self.remediation,
        }


@dataclass
class DoctorContext:
    """What checks share: inputs, values earlier checks established, and facts."""

    start: Path
    home: Path
    purpose: Purpose = "doctor"
    root: Path | None = None
    loaded: LoadedConfig | None = None
    adapter: OpenSpecAdapter | None = None
    bundle: Bundle | None = None
    host: HostEnvironment | None = None
    sync: SyncPlan | None = None
    facts: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Check:
    """A named diagnostic and the checks it depends on."""

    id: str
    run: Callable[[DoctorContext], list[Finding]]
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckResult:
    id: str
    status: CheckStatus


@dataclass(frozen=True)
class Report:
    """The outcome of a diagnostic run."""

    results: tuple[CheckResult, ...]
    findings: tuple[Finding, ...]
    facts: dict[str, Any]

    @property
    def blocking(self) -> tuple[Finding, ...]:
        """Findings that must be resolved before Sinsekvo can run."""
        return tuple(finding for finding in self.findings if finding.severity == "error")

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.severity == "warning")

    def to_json(self) -> dict[str, Any]:
        return {
            "ok": not self.blocking,
            "checks": [{"id": result.id, "status": result.status} for result in self.results],
            "findings": [finding.to_json() for finding in self.findings],
            **self.facts,
        }

    def to_text(self) -> list[str]:
        """Human-readable lines: one per check, with its findings beneath."""
        lines = []
        for result in self.results:
            lines.append(f"  {_STATUS_LABELS[result.status]:<8} {result.id}")
            for finding in self.findings:
                if finding.check != result.id:
                    continue
                lines.append(f"           {finding.severity}: {finding.message}")
                if finding.remediation is not None:
                    lines.append(f"           fix: {finding.remediation}")
        lines.append(
            f"Result: {len(self.blocking)} blocking problem(s), {len(self.warnings)} warning(s)"
        )
        return lines


def _status(findings: Sequence[Finding]) -> CheckStatus:
    severities = {finding.severity for finding in findings}
    if "error" in severities:
        return "failed"
    if "warning" in severities:
        return "warning"
    return "passed"


def run_checks(context: DoctorContext, checks: Sequence[Check]) -> Report:
    """Run ``checks`` in order and collect their results.

    A classified error raised by a check becomes an error finding of that
    check, so a check only needs to return what it observes. Every such
    finding carries a remediation, the error's own when it has one.
    """
    statuses: dict[str, CheckStatus] = {}
    findings: list[Finding] = []
    for check in checks:
        unknown = [required for required in check.requires if required not in statuses]
        if unknown:
            raise ValueError(f"check {check.id!r} requires checks that ran no earlier: {unknown}")
        if any(statuses[required] in ("failed", "skipped") for required in check.requires):
            statuses[check.id] = "skipped"
            continue
        try:
            observed = check.run(context)
        except SinsekvoError as error:
            if error.detail is not None:
                diagnostic(f"{check.id}: output: {error.detail}")
            remediation = error.remediation or FALLBACK_REMEDIATION
            observed = [Finding(check.id, "error", error.message, remediation)]
        findings.extend(observed)
        statuses[check.id] = _status(observed)
    return Report(
        results=tuple(CheckResult(check_id, status) for check_id, status in statuses.items()),
        findings=tuple(findings),
        facts=context.facts,
    )

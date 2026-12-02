"""The diagnostic check registry."""

from pathlib import Path

import pytest

from sinsekvo.diagnostics.registry import (
    FALLBACK_REMEDIATION,
    Check,
    DoctorContext,
    Finding,
    run_checks,
)
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError


def _context(tmp_path: Path) -> DoctorContext:
    return DoctorContext(start=tmp_path, home=tmp_path, facts={"root": "somewhere"})


def _returns(*findings: Finding) -> Check:
    check_id = findings[0].check if findings else "clean"
    return Check(check_id, lambda context: list(findings))


def test_checks_run_in_registration_order(tmp_path: Path) -> None:
    order: list[str] = []

    def record(name: str) -> Check:
        def run(context: DoctorContext) -> list[Finding]:
            order.append(name)
            return []

        return Check(name, run)

    report = run_checks(_context(tmp_path), [record("b"), record("a"), record("c")])

    assert order == ["b", "a", "c"]
    assert [result.id for result in report.results] == ["b", "a", "c"]
    assert all(result.status == "passed" for result in report.results)


def test_severities_map_to_check_statuses(tmp_path: Path) -> None:
    checks = [
        _returns(),
        _returns(Finding("informed", "info", "fyi")),
        _returns(Finding("warned", "warning", "hmm", "do this")),
        _returns(Finding("mixed", "warning", "hmm"), Finding("mixed", "error", "bad", "fix it")),
    ]

    report = run_checks(_context(tmp_path), checks)

    assert {result.id: result.status for result in report.results} == {
        "clean": "passed",
        "informed": "passed",
        "warned": "warning",
        "mixed": "failed",
    }
    assert [finding.message for finding in report.blocking] == ["bad"]
    assert [finding.message for finding in report.warnings] == ["hmm", "hmm"]


def test_dependents_of_a_failed_check_are_skipped_without_findings(tmp_path: Path) -> None:
    ran: list[str] = []

    def never(context: DoctorContext) -> list[Finding]:
        ran.append("dependent")
        return [Finding("dependent", "error", "should not appear")]

    checks = [
        _returns(Finding("first", "error", "broken", "repair")),
        Check("dependent", never, ("first",)),
        Check("transitive", never, ("dependent",)),
        Check("independent", lambda context: []),
    ]

    report = run_checks(_context(tmp_path), checks)

    assert ran == []
    assert {result.id: result.status for result in report.results} == {
        "first": "failed",
        "dependent": "skipped",
        "transitive": "skipped",
        "independent": "passed",
    }
    assert [finding.check for finding in report.findings] == ["first"]


def test_dependents_of_a_warning_still_run(tmp_path: Path) -> None:
    checks = [
        _returns(Finding("first", "warning", "careful")),
        Check("dependent", lambda context: [], ("first",)),
    ]

    report = run_checks(_context(tmp_path), checks)

    assert report.results[1].status == "passed"


def test_classified_error_becomes_an_error_finding(tmp_path: Path) -> None:
    def raises(context: DoctorContext) -> list[Finding]:
        raise IncompatibleEnvironmentError("tool is missing", remediation="install the tool")

    report = run_checks(_context(tmp_path), [Check("tool", raises)])

    assert report.findings == (Finding("tool", "error", "tool is missing", "install the tool"),)
    assert report.results[0].status == "failed"


def test_classified_error_without_remediation_gets_the_fallback(tmp_path: Path) -> None:
    def raises(context: DoctorContext) -> list[Finding]:
        raise InvalidInputError("path escapes the root")

    report = run_checks(_context(tmp_path), [Check("paths", raises)])

    assert report.findings[0].remediation == FALLBACK_REMEDIATION


def test_requiring_a_check_that_has_not_run_is_a_programming_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="requires checks that ran no earlier"):
        run_checks(_context(tmp_path), [Check("late", lambda context: [], ("missing",))])


def test_report_json_and_text(tmp_path: Path) -> None:
    checks = [
        _returns(Finding("first", "error", "broken", "repair it")),
        Check("second", lambda context: [], ("first",)),
        _returns(Finding("third", "warning", "careful", "be careful")),
    ]

    report = run_checks(_context(tmp_path), checks)

    assert report.to_json() == {
        "ok": False,
        "root": "somewhere",
        "checks": [
            {"id": "first", "status": "failed"},
            {"id": "second", "status": "skipped"},
            {"id": "third", "status": "warning"},
        ],
        "findings": [
            {
                "check": "first",
                "severity": "error",
                "message": "broken",
                "remediation": "repair it",
            },
            {
                "check": "third",
                "severity": "warning",
                "message": "careful",
                "remediation": "be careful",
            },
        ],
    }
    assert report.to_text() == [
        "  FAILED   first",
        "           error: broken",
        "           fix: repair it",
        "  skipped  second",
        "  warning  third",
        "           warning: careful",
        "           fix: be careful",
        "Result: 1 blocking problem(s), 1 warning(s)",
    ]


def test_report_without_errors_is_ok(tmp_path: Path) -> None:
    report = run_checks(_context(tmp_path), [_returns()])

    assert report.to_json()["ok"] is True
    assert report.blocking == ()

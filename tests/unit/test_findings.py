"""Finding codes and the finding model."""

import pytest

from sinsekvo.reconcile import findings
from sinsekvo.reconcile.findings import ALL_CODES, DISCREPANCIES, Finding


def test_codes_are_unique_and_listed() -> None:
    constants = [
        value
        for name, value in vars(findings).items()
        if name.isupper() and isinstance(value, str) and "." in value
    ]
    assert len(constants) == len(set(constants))
    assert set(constants) == ALL_CODES
    assert DISCREPANCIES <= ALL_CODES


def test_unlisted_code_cannot_be_built() -> None:
    with pytest.raises(ValueError):
        Finding("item.something_else", "repair", None, "message")


def test_json_and_text() -> None:
    finding = Finding(findings.CHECKBOX_MISSING, "repair", "001", "unchecked", "recover", {"k": 1})
    assert finding.to_json() == {
        "code": "plan.checkbox_missing",
        "action": "repair",
        "itemId": "001",
        "message": "unchecked",
        "remediation": "recover",
        "details": {"k": 1},
    }
    assert finding.to_text() == "[plan.checkbox_missing] repair item 001: unchecked"

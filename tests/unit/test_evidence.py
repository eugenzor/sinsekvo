"""Evidence location, containment and schema."""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.errors import InvalidInputError
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.verification.evidence import (
    ExplorationEvidence,
    VerificationEvidence,
    current_digest,
    load_evidence,
    parse_evidence,
    require_match,
)
from tests.fixtures.evidence import check_run, criteria_met, evidence_document, write_evidence
from tests.fixtures.runtime import runtime_paths

FINGERPRINT = {"version": 1, "source": "sha256:" + "b" * 64, "change": None, "specs": {}}


@pytest.fixture
def paths(tmp_path: Path) -> RuntimePaths:
    return runtime_paths(tmp_path)


def _verification(**members: Any) -> dict[str, Any]:
    document = evidence_document(
        plan_id="demo",
        item_id="001",
        stage="verify",
        attempt=1,
        checks=[check_run(["uv", "run", "pytest"])],
        criteria=criteria_met(["The item is done."]),
        fingerprint=FINGERPRINT,
    )
    document.update(members)
    return document


def _load(paths: RuntimePaths, document: Any, name: str = "item-001-verify-1.json") -> Any:
    relative = write_evidence(paths.layout.root, "demo", name, document)
    return load_evidence(paths, relative)


def _error(paths: RuntimePaths, argument: str) -> InvalidInputError:
    with pytest.raises(InvalidInputError) as caught:
        load_evidence(paths, argument)
    return caught.value


def test_valid_verification_evidence_is_recorded_with_its_digest(paths: RuntimePaths) -> None:
    accepted = _load(paths, _verification())
    file = paths.layout.root / accepted.ref.path

    assert isinstance(accepted.document, VerificationEvidence)
    assert accepted.ref.path == "sinsekvo/.runtime/demo/evidence/item-001-verify-1.json"
    assert accepted.ref.digest.startswith("sha256:")
    assert current_digest(paths, accepted.ref) == accepted.ref.digest
    before = file.read_bytes()
    _load(paths, _verification(), name="other.json")
    assert file.read_bytes() == before


def test_absolute_path_inside_the_evidence_directory(paths: RuntimePaths) -> None:
    relative = write_evidence(paths.layout.root, "demo", "e.json", _verification())

    accepted = load_evidence(paths, str(paths.layout.root / relative))

    assert accepted.ref.path == relative


def test_file_outside_the_evidence_directory(paths: RuntimePaths) -> None:
    notes = paths.layout.root / "notes" / "evidence.json"
    notes.parent.mkdir()
    notes.write_text(json.dumps(_verification()))

    assert _error(paths, "notes/evidence.json").code == "evidence.outside_runtime"
    assert _error(paths, "sinsekvo/.runtime/demo/evidence/../state.json").code == (
        "evidence.outside_runtime"
    )
    assert _error(paths, "sinsekvo/.runtime/demo/evidence").code == "evidence.outside_runtime"


def test_link_inside_pointing_outside(paths: RuntimePaths) -> None:
    outside = paths.layout.root / "outside.json"
    outside.write_text(json.dumps(_verification()))
    (paths.evidence_dir / "link.json").symlink_to(outside)

    error = _error(paths, "sinsekvo/.runtime/demo/evidence/link.json")

    assert error.code == "evidence.outside_runtime"
    assert error.exit_code == 2


def test_link_inside_pointing_inside_is_accepted(paths: RuntimePaths) -> None:
    write_evidence(paths.layout.root, "demo", "real.json", _verification())
    (paths.evidence_dir / "link.json").symlink_to("real.json")

    accepted = load_evidence(paths, "sinsekvo/.runtime/demo/evidence/link.json")

    assert accepted.ref.path == "sinsekvo/.runtime/demo/evidence/real.json"


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        (b"[1, 2]", "one JSON object"),
        (b"{not json", "not JSON"),
        (b"", "not JSON"),
    ],
)
def test_not_a_json_object(paths: RuntimePaths, content: bytes, fragment: str) -> None:
    (paths.evidence_dir / "bad.json").write_bytes(content)

    error = _error(paths, "sinsekvo/.runtime/demo/evidence/bad.json")

    assert error.code == "evidence.invalid"
    assert fragment in error.message


def test_missing_and_oversized_files(paths: RuntimePaths) -> None:
    assert _error(paths, "sinsekvo/.runtime/demo/evidence/none.json").code == "evidence.invalid"
    (paths.evidence_dir / "big.json").write_bytes(b" " * (1024 * 1024 + 1))
    error = _error(paths, "sinsekvo/.runtime/demo/evidence/big.json")
    assert error.code == "evidence.invalid"
    assert "larger than" in error.message


def test_unknown_member_is_named(paths: RuntimePaths) -> None:
    with pytest.raises(InvalidInputError) as caught:
        _load(paths, _verification(surprise=True))

    assert caught.value.code == "evidence.invalid"
    assert "surprise: unknown member" in caught.value.message


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"schemaVersion": 2}, "schemaVersion"),
        ({"kind": "notes"}, "kind"),
        ({"summary": "  "}, "summary"),
        ({"recordedAt": "today"}, "recordedAt"),
        ({"findings": [{"severity": "fatal", "message": "x"}]}, "findings.0.severity"),
        ({"findings": [{"severity": "minor", "message": "x", "line": 0}]}, "line"),
        ({"findings": [{"severity": "minor", "message": "x", "file": "/etc/x"}]}, "file"),
        ({"attempt": 0}, "attempt"),
    ],
)
def test_common_schema_violations(
    paths: RuntimePaths, change: dict[str, Any], fragment: str
) -> None:
    with pytest.raises(InvalidInputError) as caught:
        _load(paths, _verification(**change))

    assert caught.value.code == "evidence.invalid"
    assert fragment in caught.value.message


def test_findings_with_file_and_line(paths: RuntimePaths) -> None:
    finding = {"severity": "minor", "message": "Style.", "file": "src/app.py", "line": 3}

    accepted = _load(paths, _verification(findings=[finding]))

    assert accepted.document.findings[0].line == 3


def test_valid_exploration_evidence(paths: RuntimePaths) -> None:
    document = evidence_document(plan_id="demo", item_id="001", stage="explore", attempt=1)

    accepted = _load(paths, document, name="item-001-explore-1.json")

    assert isinstance(accepted.document, ExplorationEvidence)
    assert accepted.document.scope_conflicts == []


def test_exploration_requires_its_members(paths: RuntimePaths) -> None:
    document = evidence_document(plan_id="demo", item_id="001", stage="explore", attempt=1)
    del document["references"]

    with pytest.raises(InvalidInputError) as caught:
        _load(paths, document)

    assert "references" in caught.value.message


def test_inconsistent_check_result(paths: RuntimePaths) -> None:
    bad = {**check_run(["uv", "run", "pytest"]), "exitCode": 1}

    with pytest.raises(InvalidInputError) as caught:
        _load(paths, _verification(checks=[bad]))

    assert caught.value.code == "evidence.invalid"
    assert "exitCode" in caught.value.message


@pytest.mark.parametrize(
    "criterion",
    [
        {"criterion": "x", "result": "met", "evidence": []},
        {"criterion": "x", "result": "maybe", "evidence": ["y"]},
        {"criterion": " ", "result": "met", "evidence": ["y"]},
    ],
)
def test_criterion_rules(paths: RuntimePaths, criterion: dict[str, Any]) -> None:
    with pytest.raises(InvalidInputError):
        _load(paths, _verification(criteria=[criterion]))


def test_check_argv_must_not_be_empty(paths: RuntimePaths) -> None:
    with pytest.raises(InvalidInputError):
        _load(paths, _verification(checks=[{**check_run(["x"]), "argv": []}]))


def test_failed_verification_needs_findings(paths: RuntimePaths) -> None:
    with pytest.raises(InvalidInputError) as caught:
        _load(paths, _verification(outcome="failed"))

    assert "at least one finding" in caught.value.message
    finding = {"severity": "major", "message": "Broken."}
    assert _load(paths, _verification(outcome="failed", findings=[finding]))


def test_evidence_for_another_attempt(paths: RuntimePaths) -> None:
    document = _load(paths, _verification()).document
    arguments: dict[str, Any] = {
        "plan_id": "demo",
        "item_id": "001",
        "stage": "verify",
        "attempt": 1,
        "outcome": "passed",
    }
    require_match(document, **arguments)

    for member, value in [
        ("plan_id", "other"),
        ("item_id", "002"),
        ("item_id", None),
        ("attempt", 2),
        ("outcome", "failed"),
    ]:
        with pytest.raises(InvalidInputError) as caught:
            require_match(document, **{**arguments, member: value})
        assert caught.value.code == "evidence.mismatch"


def test_kind_of_the_stage(paths: RuntimePaths) -> None:
    document = evidence_document(
        plan_id="demo",
        item_id="001",
        stage="apply",
        attempt=1,
        kind="verification",
        checks=[],
        criteria=[],
        fingerprint=FINGERPRINT,
        review="Reviewed.",
    )
    loaded = _load(paths, document).document

    with pytest.raises(InvalidInputError) as caught:
        require_match(
            loaded, plan_id="demo", item_id="001", stage="apply", attempt=1, outcome="passed"
        )

    assert caught.value.code == "evidence.mismatch"
    assert "kind" in caught.value.message


def test_edited_evidence_changes_its_digest(paths: RuntimePaths) -> None:
    accepted = _load(paths, _verification())
    (paths.layout.root / accepted.ref.path).write_text("{}")

    assert current_digest(paths, accepted.ref) != accepted.ref.digest
    (paths.layout.root / accepted.ref.path).unlink()
    assert current_digest(paths, accepted.ref) is None


# parse_evidence: the schema alone, without a file.


def _document(stage: str, **members: Any) -> dict[str, Any]:
    if stage == "verify":
        return _verification(**members)
    document = evidence_document(plan_id="demo", item_id="001", stage=stage, attempt=1)
    document.update(members)
    return document


@pytest.mark.parametrize(
    ("stage", "kind"),
    [
        ("explore", "exploration"),
        ("propose", "proposal"),
        ("apply", "implementation"),
        ("verify", "verification"),
        ("archive", "archive"),
    ],
)
def test_parse_evidence_accepts_each_kind(stage: str, kind: str) -> None:
    parsed = parse_evidence(json.dumps(_document(stage)).encode(), "example")

    assert parsed.kind == kind
    assert parsed.stage == stage


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"schemaVersion": 2}, "schemaVersion must be 1"),
        ({"schemaVersion": "1"}, "schemaVersion must be 1"),
        ({"kind": "deployment"}, "kind 'deployment' is not one of"),
        ({"kind": None}, "kind None is not one of"),
    ],
)
def test_parse_evidence_rejects_version_and_kind(change: dict[str, Any], fragment: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        parse_evidence(json.dumps(_document("apply", **change)).encode(), "skill example 3")

    assert caught.value.code == "evidence.invalid"
    assert "skill example 3" in caught.value.message
    assert fragment in caught.value.message


@pytest.mark.parametrize("member", ["summary", "recordedAt", "findings", "attempt"])
def test_parse_evidence_rejects_a_missing_member(member: str) -> None:
    document = _document("propose")
    del document[member]

    with pytest.raises(InvalidInputError) as caught:
        parse_evidence(json.dumps(document).encode(), "example")

    assert caught.value.code == "evidence.invalid"
    assert member in caught.value.message


def test_parse_evidence_rejects_what_is_not_one_object() -> None:
    for raw in (b"[]", b"{", b'"text"'):
        with pytest.raises(InvalidInputError) as caught:
            parse_evidence(raw, "example")
        assert caught.value.code == "evidence.invalid"

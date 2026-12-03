"""``metadata.json``: the document, its loading and its transitions."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.digest import ApprovalDigest
from sinsekvo.plans.metadata import (
    PlanMetadata,
    load_metadata,
    metadata_document,
    record_completion,
    record_exploration,
    record_proposal,
    save_metadata,
    serialize_metadata,
)

T0 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(minutes=30)
T2 = T0 + timedelta(hours=2)
SHA_A = "sha256:" + "a" * 64
SHA_B = "sha256:" + "b" * 64
SHA_C = "sha256:" + "c" * 64


def _digest(value: str = SHA_A, version: int = 1) -> ApprovalDigest:
    return ApprovalDigest("sha256", version, value, ("plan.md",))


def _document(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schemaVersion": 1,
        "planId": "demo",
        "createdAt": "2026-12-03T10:00:00Z",
        "updatedAt": "2026-12-03T10:30:00Z",
        "exploration": {"digest": SHA_A, "recordedAt": "2026-12-03T10:00:00Z"},
        "proposalRevisions": [
            {
                "revision": 1,
                "digest": SHA_B,
                "digestVersion": 1,
                "recordedAt": "2026-12-03T10:30:00Z",
            }
        ],
        "completion": None,
    }
    document.update(changes)
    return document


def _write(tmp_path: Path, content: bytes | dict[str, Any]) -> Path:
    path = tmp_path / "metadata.json"
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
    return path


def _rejected(tmp_path: Path, content: bytes | dict[str, Any]) -> InvalidInputError:
    path = _write(tmp_path, content)
    before = path.read_bytes()
    with pytest.raises(InvalidInputError) as raised:
        load_metadata(path, plan_id="demo")
    assert path.read_bytes() == before
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["metadata.json"]
    return raised.value


# The document


def test_first_record_creates_the_document_with_equal_timestamps() -> None:
    metadata = record_exploration(None, "demo", SHA_A, T0)

    assert metadata_document(metadata) == {
        "schemaVersion": 1,
        "planId": "demo",
        "createdAt": "2026-12-03T10:00:00Z",
        "updatedAt": "2026-12-03T10:00:00Z",
        "exploration": {"digest": SHA_A, "recordedAt": "2026-12-03T10:00:00Z"},
        "proposalRevisions": [],
        "completion": None,
    }


def test_serialized_members_keep_their_names_and_order(tmp_path: Path) -> None:
    metadata = record_completion(
        record_proposal(record_exploration(None, "demo", SHA_A, T0), "demo", 1, _digest(SHA_B), T1),
        _digest(SHA_B),
        "report.md",
        T2,
    )

    text = serialize_metadata(metadata).decode("utf-8")
    document = json.loads(text)

    assert text.endswith("}\n")
    assert text.startswith('{\n  "schemaVersion": 1,\n  "planId": "demo",\n')
    assert list(document) == [
        "schemaVersion",
        "planId",
        "createdAt",
        "updatedAt",
        "exploration",
        "proposalRevisions",
        "completion",
    ]
    assert list(document["exploration"]) == ["digest", "recordedAt"]
    assert list(document["proposalRevisions"][0]) == [
        "revision",
        "digest",
        "digestVersion",
        "recordedAt",
    ]
    assert list(document["completion"]) == ["completedAt", "digest", "digestVersion", "report"]


def test_saved_metadata_loads_back_unchanged(tmp_path: Path) -> None:
    metadata = record_proposal(None, "demo", 3, _digest(), T0)
    path = tmp_path / "metadata.json"

    save_metadata(path, metadata)

    assert path.read_bytes() == serialize_metadata(metadata)
    assert load_metadata(path, plan_id="demo") == metadata
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["metadata.json"]


def test_timestamps_of_other_zones_are_stored_in_utc() -> None:
    local = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))

    metadata = record_exploration(None, "demo", SHA_A, local)

    assert metadata.created_at == "2026-12-03T10:00:00Z"


def test_naive_time_cannot_be_recorded() -> None:
    with pytest.raises(InvalidInputError):
        record_exploration(None, "demo", SHA_A, datetime(2026, 12, 3, 10, 0, 0))


def test_missing_file_loads_as_none(tmp_path: Path) -> None:
    assert load_metadata(tmp_path / "metadata.json", plan_id="demo") is None


def test_valid_document_loads(tmp_path: Path) -> None:
    metadata = load_metadata(_write(tmp_path, _document()), plan_id="demo")

    assert metadata is not None
    assert metadata.plan_id == "demo"
    assert metadata.proposal_revisions[0].digest_version == 1
    assert metadata_document(metadata) == _document()


# Rejections


@pytest.mark.parametrize("version", [2, 0, "1", 1.5, None, True])
def test_unsupported_schema_version_is_rejected(tmp_path: Path, version: object) -> None:
    error = _rejected(tmp_path, _document(schemaVersion=version))

    assert error.code == "metadata.unsupported_schema_version"
    assert error.exit_code == 2


def test_schema_version_is_checked_before_the_other_members(tmp_path: Path) -> None:
    error = _rejected(tmp_path, {"schemaVersion": 2, "somethingNew": True})

    assert error.code == "metadata.unsupported_schema_version"


@pytest.mark.parametrize(
    "content",
    [b"not json", b"", b"\xff\xfe", b"[]", b'"text"', b"{"],
    ids=["text", "empty", "not-utf8", "array", "string", "truncated"],
)
def test_content_that_is_not_a_json_object_is_rejected(tmp_path: Path, content: bytes) -> None:
    assert _rejected(tmp_path, content).code == "metadata.invalid"


def test_deeply_nested_json_is_rejected_as_invalid_metadata(tmp_path: Path) -> None:
    assert _rejected(tmp_path, b"[" * 200_000).code == "metadata.invalid"


def _without(member: str) -> dict[str, Any]:
    document = _document()
    del document[member]
    return document


@pytest.mark.parametrize(
    ("document", "member"),
    [
        (_document(extra=1), "extra"),
        (_without("completion"), "completion"),
        (_without("exploration"), "exploration"),
        (_without("updatedAt"), "updatedAt"),
        (_without("schemaVersion"), "schemaVersion"),
        (_document(createdAt="2026-12-03T10:00:00"), "createdAt"),
        (_document(updatedAt="2026-12-03T10:30:00+00:00"), "updatedAt"),
        (_document(updatedAt="2026-12-03 10:30:00Z"), "updatedAt"),
        (_document(createdAt="yesterday"), "createdAt"),
        (_document(createdAt=1764756000), "createdAt"),
        (_document(planId="other"), "planId"),
        (_document(planId="../demo"), "planId"),
        (_document(updatedAt="2026-12-03T09:59:59Z"), "updatedAt is earlier than createdAt"),
        (
            _document(exploration={"digest": "sha256:abc", "recordedAt": "2026-12-03T10:00:00Z"}),
            "exploration.digest",
        ),
        (
            _document(exploration={"digest": SHA_A.upper(), "recordedAt": "2026-12-03T10:00:00Z"}),
            "exploration.digest",
        ),
        (
            _document(
                exploration={"digest": SHA_A, "recordedAt": "2026-12-03T10:00:00Z", "by": "x"}
            ),
            "exploration.by",
        ),
        (
            _document(
                proposalRevisions=[
                    {
                        "revision": 0,
                        "digest": SHA_B,
                        "digestVersion": 1,
                        "recordedAt": "2026-12-03T10:30:00Z",
                    }
                ]
            ),
            "proposalRevisions.0.revision",
        ),
        (
            _document(
                proposalRevisions=[
                    {
                        "revision": 2,
                        "digest": SHA_B,
                        "digestVersion": 1,
                        "recordedAt": "2026-12-03T10:30:00Z",
                    },
                    {
                        "revision": 1,
                        "digest": SHA_C,
                        "digestVersion": 1,
                        "recordedAt": "2026-12-03T10:30:00Z",
                    },
                ]
            ),
            "proposalRevisions must not decrease",
        ),
        (
            _document(
                completion={
                    "completedAt": "2026-12-03T10:30:00Z",
                    "digest": SHA_B,
                    "digestVersion": 1,
                    "report": "../report.md",
                }
            ),
            "completion.report",
        ),
    ],
    ids=[
        "unknown-member",
        "missing-completion",
        "missing-exploration",
        "missing-updated-at",
        "missing-schema-version",
        "naive-timestamp",
        "offset-timestamp",
        "space-timestamp",
        "word-timestamp",
        "numeric-timestamp",
        "foreign-plan-id",
        "unsafe-plan-id",
        "updated-before-created",
        "short-digest",
        "uppercase-digest",
        "unknown-nested-member",
        "revision-zero",
        "decreasing-revisions",
        "report-outside",
    ],
)
def test_malformed_metadata_is_rejected_naming_the_member(
    tmp_path: Path, document: dict[str, Any], member: str
) -> None:
    error = _rejected(tmp_path, document)

    assert error.code == "metadata.invalid"
    assert error.exit_code == 2
    assert member in error.message


def test_model_rejects_unknown_members_when_built_directly() -> None:
    with pytest.raises(ValidationError):
        PlanMetadata.model_validate({**_document(), "extra": 1})


# Creation time is immutable and activity time only advances


def test_later_activity_keeps_created_at_and_advances_updated_at() -> None:
    first = record_exploration(None, "demo", SHA_A, T0)

    second = record_proposal(first, "demo", 1, _digest(SHA_B), T1)

    assert second.created_at == first.created_at == "2026-12-03T10:00:00Z"
    assert second.updated_at == "2026-12-03T10:30:00Z"
    assert second.exploration == first.exploration


def test_repeated_identical_record_returns_the_same_object() -> None:
    first = record_proposal(record_exploration(None, "demo", SHA_A, T0), "demo", 1, _digest(), T1)

    assert record_exploration(first, "demo", SHA_A, T2) is first
    assert record_proposal(first, "demo", 1, _digest(), T2) is first


def test_clock_moved_backwards_keeps_updated_at() -> None:
    first = record_exploration(None, "demo", SHA_A, T1)

    second = record_exploration(first, "demo", SHA_B, T0)

    assert second.updated_at == first.updated_at == "2026-12-03T10:30:00Z"
    assert second.created_at == first.created_at
    assert second.exploration is not None
    assert second.exploration.digest == SHA_B
    assert second.exploration.recorded_at == "2026-12-03T10:00:00Z"


def test_revised_exploration_replaces_the_entry_and_advances_the_time() -> None:
    first = record_exploration(None, "demo", SHA_A, T0)

    second = record_exploration(first, "demo", SHA_B, T1)

    assert metadata_document(second)["exploration"] == {
        "digest": SHA_B,
        "recordedAt": "2026-12-03T10:30:00Z",
    }
    assert second.updated_at == "2026-12-03T10:30:00Z"
    assert second.proposal_revisions == ()


def test_metadata_of_another_plan_is_not_touched() -> None:
    first = record_exploration(None, "demo", SHA_A, T0)

    with pytest.raises(InvalidInputError):
        record_exploration(first, "other", SHA_B, T1)


# Proposal revision activity


def test_first_proposal_is_recorded() -> None:
    metadata = record_proposal(None, "demo", 1, _digest(SHA_B), T0)

    assert metadata_document(metadata)["proposalRevisions"] == [
        {"revision": 1, "digest": SHA_B, "digestVersion": 1, "recordedAt": "2026-12-03T10:00:00Z"}
    ]
    assert metadata.exploration is None
    assert metadata.created_at == metadata.updated_at


def test_revised_proposal_is_appended_and_the_first_entry_kept() -> None:
    first = record_proposal(None, "demo", 1, _digest(SHA_A), T0)

    second = record_proposal(first, "demo", 2, _digest(SHA_B), T1)

    assert second.proposal_revisions[0] == first.proposal_revisions[0]
    assert [(entry.revision, entry.digest) for entry in second.proposal_revisions] == [
        (1, SHA_A),
        (2, SHA_B),
    ]
    assert second.proposal_revisions[1].recorded_at == "2026-12-03T10:30:00Z"


def test_changed_content_under_the_same_revision_is_a_new_entry() -> None:
    first = record_proposal(None, "demo", 1, _digest(SHA_A), T0)

    second = record_proposal(first, "demo", 1, _digest(SHA_B), T1)

    assert [(entry.revision, entry.digest) for entry in second.proposal_revisions] == [
        (1, SHA_A),
        (1, SHA_B),
    ]


def test_raised_revision_with_the_same_digest_is_a_new_entry() -> None:
    first = record_proposal(None, "demo", 1, _digest(SHA_A), T0)

    second = record_proposal(first, "demo", 2, _digest(SHA_A), T1)

    assert [entry.revision for entry in second.proposal_revisions] == [1, 2]


def test_new_digest_version_is_a_new_entry() -> None:
    first = record_proposal(None, "demo", 1, _digest(SHA_A), T0)

    second = record_proposal(first, "demo", 1, _digest(SHA_A, version=2), T1)

    assert [entry.digest_version for entry in second.proposal_revisions] == [1, 2]


def test_lowered_revision_is_rejected() -> None:
    first = record_proposal(None, "demo", 3, _digest(SHA_A), T0)

    with pytest.raises(InvalidInputError) as raised:
        record_proposal(first, "demo", 2, _digest(SHA_B), T1)

    assert raised.value.code == "metadata.revision_regressed"
    assert raised.value.exit_code == 2


# Completion record


def test_completion_is_recorded_once() -> None:
    before = record_proposal(
        record_exploration(None, "demo", SHA_A, T0), "demo", 1, _digest(SHA_B), T1
    )

    after = record_completion(before, _digest(SHA_B), "report.md", T2)

    assert metadata_document(after)["completion"] == {
        "completedAt": "2026-12-03T12:00:00Z",
        "digest": SHA_B,
        "digestVersion": 1,
        "report": "report.md",
    }
    assert after.updated_at == "2026-12-03T12:00:00Z"
    assert after.created_at == before.created_at
    assert after.exploration == before.exploration
    assert after.proposal_revisions == before.proposal_revisions
    assert before.completion is None


def test_completion_cannot_be_recorded_twice() -> None:
    completed = record_completion(
        record_proposal(None, "demo", 1, _digest(), T0), _digest(), "report.md", T1
    )

    with pytest.raises(BlockedError) as raised:
        record_completion(completed, _digest(SHA_C), "other.md", T2)

    assert raised.value.code == "metadata.completed"
    assert raised.value.exit_code == 3
    assert completed.completion is not None
    assert completed.completion.report == "report.md"


def test_no_activity_is_recorded_after_completion() -> None:
    completed = record_completion(
        record_proposal(record_exploration(None, "demo", SHA_A, T0), "demo", 1, _digest(), T0),
        _digest(),
        "report.md",
        T1,
    )

    attempts: list[Callable[[], PlanMetadata]] = [
        lambda: record_exploration(completed, "demo", SHA_C, T2),
        lambda: record_exploration(completed, "demo", SHA_A, T2),
        lambda: record_proposal(completed, "demo", 2, _digest(SHA_C), T2),
        lambda: record_proposal(completed, "demo", 1, _digest(), T2),
    ]
    for attempt in attempts:
        with pytest.raises(BlockedError) as raised:
            attempt()
        assert raised.value.code == "metadata.completed"


@pytest.mark.parametrize("report", ["../report.md", "/srv/report.md", "a/../../report.md", ""])
def test_report_path_must_stay_inside_the_plan_directory(report: str) -> None:
    before = record_proposal(None, "demo", 1, _digest(), T0)

    with pytest.raises(InvalidInputError) as raised:
        record_completion(before, _digest(), report, T1)

    assert raised.value.exit_code == 2
    assert before.completion is None

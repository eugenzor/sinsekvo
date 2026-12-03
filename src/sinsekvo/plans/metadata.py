"""``metadata.json``: when a plan was created, revised and finally accepted.

The record is durable and is kept beside the plan documents, but it is not an
approval input: it never affects the digest or the validity of the plan. The
transitions are pure and return the object they were given when nothing
changes, which is how a caller knows whether to write.
"""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)
from pydantic.alias_generators import to_camel

from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.clock import format_timestamp, parse_timestamp
from sinsekvo.core.hashing import DIGEST_PREFIX
from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.paths import validate_relative_path
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.digest import ApprovalDigest

METADATA_SCHEMA_VERSION: Final = 1

METADATA_INVALID = "metadata.invalid"
METADATA_UNSUPPORTED_SCHEMA_VERSION = "metadata.unsupported_schema_version"
METADATA_REVISION_REGRESSED = "metadata.revision_regressed"
METADATA_COMPLETED = "metadata.completed"

_SCHEMA_VERSION_MEMBER = "schemaVersion"
_PLAN_ID_MEMBER = "planId"
_HEX_DIGITS = frozenset("0123456789abcdef")
_SHA256_HEX_LENGTH = 64


def _from_input_error(check: Callable[[str], object], value: str) -> None:
    try:
        check(value)
    except InvalidInputError as error:
        raise ValueError(error.message) from error


def _canonical_timestamp(value: str) -> str:
    try:
        parsed = parse_timestamp(value)
    except InvalidInputError as error:
        raise ValueError(error.message) from error
    if format_timestamp(parsed) != value:
        raise ValueError("timestamp must be UTC in the form YYYY-MM-DDTHH:MM:SSZ")
    return value


def _sha256_value(value: str) -> str:
    digits = value.removeprefix(DIGEST_PREFIX)
    if (
        not value.startswith(DIGEST_PREFIX)
        or len(digits) != _SHA256_HEX_LENGTH
        or not _HEX_DIGITS.issuperset(digits)
    ):
        raise ValueError("digest must have the form sha256:<64 lowercase hexadecimal digits>")
    return value


def _plan_id(value: str) -> str:
    _from_input_error(validate_plan_id, value)
    return value


def _plan_relative_path(value: str) -> str:
    _from_input_error(validate_relative_path, value)
    return value


Timestamp = Annotated[str, AfterValidator(_canonical_timestamp)]
Sha256Value = Annotated[str, AfterValidator(_sha256_value)]


class _Record(BaseModel):
    model_config = ConfigDict(
        strict=True,
        frozen=True,
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
    )


class ExplorationRecord(_Record):
    """The exploration document as last recorded."""

    digest: Sha256Value
    recorded_at: Timestamp


class ProposalRevision(_Record):
    """One recorded state of the proposed plan: its revision and approval digest."""

    revision: int = Field(ge=1)
    digest: Sha256Value
    digest_version: int = Field(ge=1)
    recorded_at: Timestamp


class CompletionRecord(_Record):
    """Final acceptance: the accepted digest and the plan-relative path of the final report."""

    completed_at: Timestamp
    digest: Sha256Value
    digest_version: int = Field(ge=1)
    report: Annotated[str, AfterValidator(_plan_relative_path)]


class PlanMetadata(_Record):
    """The content of ``metadata.json``, members in the order they are written."""

    schema_version: Literal[1]
    plan_id: Annotated[str, AfterValidator(_plan_id)]
    created_at: Timestamp
    updated_at: Timestamp
    exploration: ExplorationRecord | None
    proposal_revisions: tuple[ProposalRevision, ...]
    completion: CompletionRecord | None

    @model_validator(mode="after")
    def _is_consistent(self) -> Self:
        # Canonical timestamps have a fixed width, so they order as text.
        if self.updated_at < self.created_at:
            raise ValueError("updatedAt is earlier than createdAt")
        revisions = [entry.revision for entry in self.proposal_revisions]
        if revisions != sorted(revisions):
            raise ValueError("proposalRevisions must not decrease in revision")
        return self


def metadata_document(metadata: PlanMetadata) -> dict[str, Any]:
    """The JSON document of ``metadata``, members in declaration order."""
    return metadata.model_dump(mode="json", by_alias=True)


def serialize_metadata(metadata: PlanMetadata) -> bytes:
    """The bytes of ``metadata.json``: indented JSON with a final newline."""
    return (json.dumps(metadata_document(metadata), indent=2) + "\n").encode("utf-8")


def _invalid(path: Path, detail: str) -> InvalidInputError:
    return InvalidInputError(
        f"{path} is not valid plan metadata: {detail}",
        code=METADATA_INVALID,
        remediation="repair the file by hand; Sinsekvo does not overwrite metadata it cannot read",
    )


def _describe(error: ValidationError) -> str:
    problems = []
    for detail in error.errors():
        member = ".".join(str(part) for part in detail["loc"])
        problems.append(f"{member}: {detail['msg']}" if member else str(detail["msg"]))
    return "; ".join(problems)


def load_metadata(path: Path, *, plan_id: str) -> PlanMetadata | None:
    """Read ``metadata.json``; ``None`` if it does not exist. The file is never written.

    The caller has already checked that ``path`` stays inside the plan
    directory.
    """
    if not path.exists():
        return None
    try:
        raw = path.read_bytes()
        document = json.loads(raw)
    except OSError as error:
        raise _invalid(path, f"it cannot be read ({error.strerror})") from error
    except (ValueError, RecursionError) as error:
        raise _invalid(path, f"it is not JSON ({error})") from error
    if not isinstance(document, dict):
        raise _invalid(path, "it must be one JSON object")
    version = document.get(_SCHEMA_VERSION_MEMBER)
    if _SCHEMA_VERSION_MEMBER in document and (
        type(version) is not int or version != METADATA_SCHEMA_VERSION
    ):
        raise InvalidInputError(
            f"{path} has {_SCHEMA_VERSION_MEMBER} {version!r}; this Sinsekvo reads "
            f"{_SCHEMA_VERSION_MEMBER} {METADATA_SCHEMA_VERSION}",
            code=METADATA_UNSUPPORTED_SCHEMA_VERSION,
            remediation="use the Sinsekvo release that wrote the file",
        )
    try:
        metadata = PlanMetadata.model_validate_json(raw)
    except ValidationError as error:
        raise _invalid(path, _describe(error)) from error
    if metadata.plan_id != plan_id:
        raise _invalid(
            path,
            f"{_PLAN_ID_MEMBER} `{metadata.plan_id}` differs from the directory name `{plan_id}`",
        )
    return metadata


def save_metadata(path: Path, metadata: PlanMetadata) -> None:
    """Replace ``metadata.json`` atomically."""
    atomic_write_bytes(path, serialize_metadata(metadata))


def _create(plan_id: str, stamp: str) -> PlanMetadata:
    return PlanMetadata(
        schema_version=METADATA_SCHEMA_VERSION,
        plan_id=plan_id,
        created_at=stamp,
        updated_at=stamp,
        exploration=None,
        proposal_revisions=(),
        completion=None,
    )


def _open(metadata: PlanMetadata | None, plan_id: str, stamp: str) -> PlanMetadata:
    """The metadata a transition starts from: the given one if it accepts changes, or a new one."""
    if metadata is None:
        return _create(plan_id, stamp)
    if metadata.plan_id != plan_id:
        raise InvalidInputError(
            f"metadata of plan `{metadata.plan_id}` cannot record activity of plan `{plan_id}`",
            code=METADATA_INVALID,
        )
    require_not_completed(metadata)
    return metadata


def require_not_completed(metadata: PlanMetadata) -> None:
    """Fail as blocked when ``metadata`` holds a completion record and is therefore final."""
    if metadata.completion is not None:
        raise BlockedError(
            f"plan `{metadata.plan_id}` was completed at {metadata.completion.completed_at}; "
            "its metadata is final and records no further activity",
            code=METADATA_COMPLETED,
        )


def _changed(metadata: PlanMetadata, stamp: str, **changes: Any) -> PlanMetadata:
    """A copy with ``changes`` applied and ``updated_at`` advanced, never moved back."""
    values: dict[str, Any] = {name: getattr(metadata, name) for name in PlanMetadata.model_fields}
    values.update(changes)
    values["updated_at"] = max(metadata.updated_at, stamp)
    return PlanMetadata(**values)


def record_exploration(
    metadata: PlanMetadata | None, plan_id: str, digest: str, at: datetime
) -> PlanMetadata:
    """Record the exploration document with ``digest``; unchanged when it is already recorded."""
    stamp = format_timestamp(at)
    current = _open(metadata, plan_id, stamp)
    if current.exploration is not None and current.exploration.digest == digest:
        return current
    return _changed(current, stamp, exploration=ExplorationRecord(digest=digest, recorded_at=stamp))


def record_proposal(
    metadata: PlanMetadata | None,
    plan_id: str,
    revision: int,
    digest: ApprovalDigest,
    at: datetime,
) -> PlanMetadata:
    """Append the proposed plan's revision and digest when either differs from the last entry.

    A changed digest under an unchanged revision is a new entry: the digest,
    not the revision number, is what an approval binds to.
    """
    stamp = format_timestamp(at)
    current = _open(metadata, plan_id, stamp)
    entry = ProposalRevision(
        revision=revision, digest=digest.value, digest_version=digest.version, recorded_at=stamp
    )
    if current.proposal_revisions:
        last = current.proposal_revisions[-1]
        if revision < last.revision:
            raise InvalidInputError(
                f"plan `{plan_id}` declares revision {revision}, lower than the last recorded "
                f"revision {last.revision}",
                code=METADATA_REVISION_REGRESSED,
                remediation="a plan revision only increases; restore or raise the revision",
            )
        if (last.revision, last.digest, last.digest_version) == (
            entry.revision,
            entry.digest,
            entry.digest_version,
        ):
            return current
    return _changed(current, stamp, proposal_revisions=(*current.proposal_revisions, entry))


def record_completion(
    metadata: PlanMetadata, digest: ApprovalDigest, report: str, at: datetime
) -> PlanMetadata:
    """Record final acceptance, once. ``report`` is the plan-relative path of the final report."""
    require_not_completed(metadata)
    validate_relative_path(report)
    stamp = format_timestamp(at)
    completion = CompletionRecord(
        completed_at=stamp, digest=digest.value, digest_version=digest.version, report=report
    )
    return _changed(metadata, stamp, completion=completion)

"""Typed decoders for the structured output of the OpenSpec command line.

Fields Sinsekvo does not consume are ignored, because upstream adds fields
between releases. A consumed field that is missing or mistyped is an error.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.openspec.compat import SUPPORTED_RANGE


class _Upstream(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True, populate_by_name=True)


class RootInfo(_Upstream):
    path: str


class ChangeSummary(_Upstream):
    name: str
    completed_tasks: int = Field(alias="completedTasks")
    total_tasks: int = Field(alias="totalTasks")
    status: str


class ChangeList(_Upstream):
    """``openspec list --json``."""

    changes: list[ChangeSummary]
    root: RootInfo | None


class ArtifactStatus(_Upstream):
    id: str
    status: Literal["done", "ready", "blocked", "skipped"]
    requires: list[str]


class ChangeStatus(_Upstream):
    """``openspec status --change <id> --json``."""

    change_name: str = Field(alias="changeName")
    schema_name: str = Field(alias="schemaName")
    change_root: str = Field(alias="changeRoot")
    is_complete: bool = Field(alias="isComplete")
    apply_requires: list[str] = Field(alias="applyRequires")
    artifacts: list[ArtifactStatus]


class TaskCounts(_Upstream):
    total: int
    complete: int
    remaining: int


class TaskItem(_Upstream):
    id: str
    description: str
    done: bool


class ApplyProgress(_Upstream):
    """``openspec instructions apply --change <id> --json``."""

    change_name: str = Field(alias="changeName")
    progress: TaskCounts
    tasks: list[TaskItem]
    state: str


class ValidationIssue(_Upstream):
    level: str
    message: str


class ValidationItem(_Upstream):
    id: str
    type: str
    valid: bool
    issues: list[ValidationIssue]


class ValidationReport(_Upstream):
    """``openspec validate <id> --type change --strict --json``."""

    items: list[ValidationItem]


def malformed_response(command: str, detail: str) -> IncompatibleEnvironmentError:
    """The error raised when OpenSpec answers in a form Sinsekvo cannot trust."""
    return IncompatibleEnvironmentError(
        f"`{command}` returned an unusable response: {detail}",
        code="openspec.malformed_response",
        remediation=f"install an OpenSpec release in the range {SUPPORTED_RANGE}",
    )


def decode[ModelT: _Upstream](model: type[ModelT], document: Any, *, command: str) -> ModelT:
    """Validate ``document`` against ``model``, naming the field on failure."""
    try:
        return model.model_validate(document)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"]) or "<root>"
        raise malformed_response(command, f"field `{field}`: {first['msg']}") from error

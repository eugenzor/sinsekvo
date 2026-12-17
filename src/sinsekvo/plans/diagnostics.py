"""Plan diagnostics: located findings with stable codes.

The codes are part of the contract of ``sinsekvo plan validate``. A code is
never reused for a different meaning.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

Severity = Literal["error", "warning"]

FILE_MISSING = "plan.file.missing"
FILE_ENCODING = "plan.file.encoding"
LEGACY_JSON_PLAN = "plan.legacy.json_plan"
LEGACY_NO_COMPLETION_MARKERS = "plan.legacy.no_completion_markers"
COMPANION_ESCAPES = "plan.companion.escapes"
COMPANION_NOT_A_FILE = "plan.companion.not_a_file"
TITLE_MISSING = "plan.title.missing"
TITLE_DUPLICATE = "plan.title.duplicate"
TITLE_EMPTY = "plan.title.empty"
METADATA_MISSING = "plan.metadata.missing"
METADATA_DUPLICATE = "plan.metadata.duplicate"
METADATA_UNKNOWN = "plan.metadata.unknown"
ID_INVALID = "plan.id.invalid"
ID_MISMATCH = "plan.id.mismatch"
SCHEMA_VERSION_UNSUPPORTED = "plan.schema_version.unsupported"
REVISION_INVALID = "plan.revision.invalid"
SECTION_MISSING = "plan.section.missing"
SECTION_DUPLICATE = "plan.section.duplicate"
SECTION_UNKNOWN = "plan.section.unknown"
SECTION_ORDER = "plan.section.order"
HEADING_UNEXPECTED = "plan.heading.unexpected"
CONTENT_UNEXPECTED = "plan.content.unexpected"
GOAL_EMPTY = "plan.goal.empty"
CRITERIA_EMPTY = "plan.criteria.empty"
ITEMS_EMPTY = "plan.items.empty"
ITEM_HEADING_FORMAT = "plan.item.heading_format"
ITEM_ID_INVALID = "plan.item.id_invalid"
ITEM_ID_DUPLICATE = "plan.item.id_duplicate"
ITEM_COMPLETION_MISSING = "plan.item.completion_missing"
ITEM_COMPLETION_DUPLICATE = "plan.item.completion_duplicate"
ITEM_COMPLETION_UNSUPPORTED = "plan.item.completion_unsupported"
ITEM_COMPLETION_POSITION = "plan.item.completion_position"
ITEM_FIELD_MISSING = "plan.item.field_missing"
ITEM_FIELD_DUPLICATE = "plan.item.field_duplicate"
ITEM_FIELD_UNKNOWN = "plan.item.field_unknown"
ITEM_SECTION_MISSING = "plan.item.section_missing"
ITEM_SECTION_DUPLICATE = "plan.item.section_duplicate"
ITEM_SECTION_UNKNOWN = "plan.item.section_unknown"
ITEM_SECTION_ORDER = "plan.item.section_order"
ITEM_CRITERIA_EMPTY = "plan.item.criteria_empty"
ITEM_STAGES_UNCHECKED = "plan.item.stages_unchecked"
CHANGE_ID_INVALID = "plan.change_id.invalid"
CHANGE_ID_DUPLICATE = "plan.change_id.duplicate"
CHANGE_ID_PLAN_COLLISION = "plan.change_id.plan_collision"
CHANGE_ID_OPENSPEC_COLLISION = "plan.change_id.openspec_collision"
DEPENDENCY_FORMAT = "plan.dependency.format"
DEPENDENCY_DUPLICATE = "plan.dependency.duplicate"
DEPENDENCY_UNKNOWN = "plan.dependency.unknown"
DEPENDENCY_FORWARD = "plan.dependency.forward"
DEPENDENCY_CYCLE = "plan.dependency.cycle"
PROMPT_MISSING = "plan.prompt.missing"
PROMPT_MULTIPLE = "plan.prompt.multiple"
PROMPT_EXTRA_CONTENT = "plan.prompt.extra_content"
PROMPT_FENCE_FORMAT = "plan.prompt.fence_format"
PROMPT_UNCLOSED = "plan.prompt.unclosed"
PROMPT_EMPTY = "plan.prompt.empty"
COLLISION_UNVERIFIED = "plan.collision.unverified"

ALL_CODES: tuple[str, ...] = (
    FILE_MISSING,
    FILE_ENCODING,
    LEGACY_JSON_PLAN,
    LEGACY_NO_COMPLETION_MARKERS,
    COMPANION_ESCAPES,
    COMPANION_NOT_A_FILE,
    TITLE_MISSING,
    TITLE_DUPLICATE,
    TITLE_EMPTY,
    METADATA_MISSING,
    METADATA_DUPLICATE,
    METADATA_UNKNOWN,
    ID_INVALID,
    ID_MISMATCH,
    SCHEMA_VERSION_UNSUPPORTED,
    REVISION_INVALID,
    SECTION_MISSING,
    SECTION_DUPLICATE,
    SECTION_UNKNOWN,
    SECTION_ORDER,
    HEADING_UNEXPECTED,
    CONTENT_UNEXPECTED,
    GOAL_EMPTY,
    CRITERIA_EMPTY,
    ITEMS_EMPTY,
    ITEM_HEADING_FORMAT,
    ITEM_ID_INVALID,
    ITEM_ID_DUPLICATE,
    ITEM_COMPLETION_MISSING,
    ITEM_COMPLETION_DUPLICATE,
    ITEM_COMPLETION_UNSUPPORTED,
    ITEM_COMPLETION_POSITION,
    ITEM_FIELD_MISSING,
    ITEM_FIELD_DUPLICATE,
    ITEM_FIELD_UNKNOWN,
    ITEM_SECTION_MISSING,
    ITEM_SECTION_DUPLICATE,
    ITEM_SECTION_UNKNOWN,
    ITEM_SECTION_ORDER,
    ITEM_CRITERIA_EMPTY,
    ITEM_STAGES_UNCHECKED,
    CHANGE_ID_INVALID,
    CHANGE_ID_DUPLICATE,
    CHANGE_ID_PLAN_COLLISION,
    CHANGE_ID_OPENSPEC_COLLISION,
    DEPENDENCY_FORMAT,
    DEPENDENCY_DUPLICATE,
    DEPENDENCY_UNKNOWN,
    DEPENDENCY_FORWARD,
    DEPENDENCY_CYCLE,
    PROMPT_MISSING,
    PROMPT_MULTIPLE,
    PROMPT_EXTRA_CONTENT,
    PROMPT_FENCE_FORMAT,
    PROMPT_UNCLOSED,
    PROMPT_EMPTY,
    COLLISION_UNVERIFIED,
)
"""Every diagnostic code, in the order of the design's table."""


@dataclass(frozen=True)
class Diagnostic:
    """One finding about a plan.

    ``path`` is relative to the repository root with forward slashes and
    ``line`` is one-based, or ``None`` when the finding has no position.
    """

    code: str
    severity: Severity
    message: str
    path: str
    line: int | None = None

    @property
    def location(self) -> str:
        return self.path if self.line is None else f"{self.path}:{self.line}"

    def to_json(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "path": self.path,
            "line": self.line,
        }

    def to_text(self) -> str:
        """The line shown in the report of ``plan validate``."""
        return f"  {self.severity:<7}  {self.location}  {self.code}  {self.message}"

    def to_stderr(self) -> str:
        """The line written to stderr beside structured output."""
        return f"{self.severity}: [{self.code}] {self.location}: {self.message}"


def _sort_key(diagnostic: Diagnostic) -> tuple[int, str, str, str]:
    return (diagnostic.line or 0, diagnostic.code, diagnostic.path, diagnostic.message)


def sort_diagnostics(diagnostics: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """Order diagnostics by line, then code, path and message."""
    return tuple(sorted(diagnostics, key=_sort_key))


def has_errors(diagnostics: Iterable[Diagnostic]) -> bool:
    """Whether any diagnostic makes the plan invalid. Warnings do not."""
    return any(diagnostic.severity == "error" for diagnostic in diagnostics)


class DiagnosticCollector:
    """Gathers the diagnostics of one file. Checks append; nothing raises."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._diagnostics: list[Diagnostic] = []

    def error(self, code: str, message: str, line: int | None = None) -> None:
        self._diagnostics.append(Diagnostic(code, "error", message, self.path, line))

    def warning(self, code: str, message: str, line: int | None = None) -> None:
        self._diagnostics.append(Diagnostic(code, "warning", message, self.path, line))

    def extend(self, diagnostics: Iterable[Diagnostic]) -> None:
        self._diagnostics.extend(diagnostics)

    @property
    def has_errors(self) -> bool:
        return has_errors(self._diagnostics)

    def sorted(self) -> tuple[Diagnostic, ...]:
        return sort_diagnostics(self._diagnostics)

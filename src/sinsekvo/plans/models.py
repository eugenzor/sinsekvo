"""The validated plan and its construction from the bytes of ``plan.md``.

The models make an invalid plan unrepresentable for the code that consumes a
plan. They carry no source lines for their own errors, which is why the
diagnostics pass runs first; a model error after a clean pass is a defect in
Sinsekvo, not a finding about the plan.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from sinsekvo.core.identifiers import validate_change_id, validate_item_id, validate_plan_id
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import Diagnostic, DiagnosticCollector
from sinsekvo.plans.parser import ItemOutline, Outline, parse_outline
from sinsekvo.plans.rules import (
    SUPPORTED_SCHEMA_VERSION,
    check_outline,
    dependency_problems,
    identifier_problem,
    later_duplicates,
)
from sinsekvo.plans.source import SourceEncodingError, read_source


def _safe(validator: Callable[[str], str]) -> Callable[[str], str]:
    def check(value: str) -> str:
        problem = identifier_problem(value, validator)
        if problem is not None:
            raise ValueError(problem)
        return value

    return check


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain a character that is not whitespace")
    return value


PlanId = Annotated[str, AfterValidator(_safe(validate_plan_id))]
ItemId = Annotated[str, AfterValidator(_safe(validate_item_id))]
ChangeId = Annotated[str, AfterValidator(_safe(validate_change_id))]
NonBlank = Annotated[str, AfterValidator(_non_blank)]


class _Model(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class PlanItem(_Model):
    """One executable item of a plan.

    ``line`` is the one-based line of the item heading and ``marker_offset``
    the byte offset of the completion marker in the plan file. ``prompt`` is
    the exact text between the delimiter lines of the prompt fence.
    ``stages_range`` is the byte range of the item's ``Stages`` section, which
    only a checked item holds; its content is not part of the item.
    ``end_offset`` is the offset just after the line ending of the item's last
    non-blank line, or the end of the file when that line has none.
    """

    id: ItemId
    title: NonBlank
    line: int = Field(ge=1)
    checked: bool
    marker_offset: int = Field(ge=0)
    change_id: ChangeId
    depends_on: tuple[ItemId, ...]
    criteria: tuple[NonBlank, ...] = Field(min_length=1)
    prompt: NonBlank
    stages_range: tuple[int, int] | None = None
    end_offset: int | None = Field(default=None, ge=0)


class Plan(_Model):
    """A plan that satisfies the grammar and the rules of schema version 2."""

    plan_id: PlanId
    title: NonBlank
    schema_version: Literal[2]
    revision: int = Field(ge=1)
    goal: NonBlank
    criteria: tuple[NonBlank, ...] = Field(min_length=1)
    items: tuple[PlanItem, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _items_are_consistent(self) -> Self:
        if later_duplicates([item.id for item in self.items]):
            raise ValueError("item identifiers must be unique")
        if later_duplicates([item.change_id for item in self.items]):
            raise ValueError("change identifiers must be unique")
        if dependency_problems(
            [item.id for item in self.items], [item.depends_on for item in self.items]
        ):
            raise ValueError("every dependency must name an earlier item, once")
        return self

    def item(self, item_id: str) -> PlanItem | None:
        """The item with ``item_id``, or ``None``."""
        return next((item for item in self.items if item.id == item_id), None)


@dataclass(frozen=True)
class PlanDocument:
    """A validated plan together with the exact bytes it was read from."""

    path: Path
    source: bytes
    plan: Plan


@dataclass(frozen=True)
class ParsedPlan:
    """What one plan file yields: its diagnostics and, without errors, the plan.

    ``outline`` is ``None`` only when the file could not be decoded.
    """

    diagnostics: tuple[Diagnostic, ...]
    outline: Outline | None
    plan: Plan | None

    @property
    def lacks_completion_markers(self) -> bool:
        return self.outline is not None and self.outline.lacks_completion_markers


def _present[T](value: T | None, member: str) -> T:
    if value is None:
        raise RuntimeError(f"plan outline passed validation without its {member}")
    return value


def _build_item(item: ItemOutline) -> PlanItem:
    return PlanItem(
        id=_present(item.item_id, "item identifier"),
        title=_present(item.title, "item title"),
        line=item.line,
        checked=_present(item.checked, "completion state"),
        marker_offset=_present(item.marker_offset, "marker offset"),
        change_id=_present(item.change_id, "change ID").value,
        depends_on=_present(_present(item.depends_on, "dependencies").item_ids, "dependencies"),
        criteria=item.criteria,
        prompt=_present(item.prompt, "prompt"),
        stages_range=item.stages_range,
        end_offset=item.end_offset,
    )


def _build_plan(outline: Outline) -> Plan:
    return Plan(
        plan_id=_present(outline.plan_id, "plan ID").value,
        title=_present(outline.title, "title"),
        schema_version=SUPPORTED_SCHEMA_VERSION,
        revision=int(_present(outline.revision, "revision").value),
        goal=_present(outline.goal, "goal"),
        criteria=outline.criteria,
        items=tuple(_build_item(item) for item in outline.items),
    )


def parse_plan(data: bytes, *, plan_id: str | None, path: str) -> ParsedPlan:
    """Parse and check the bytes of one ``plan.md``. Nothing is read from disk.

    ``plan_id`` is the name of the plan's directory, or ``None`` when the
    declared ``Plan ID`` is not to be compared with one. ``path`` is the
    repository-relative path reported in the diagnostics.
    """
    collector = DiagnosticCollector(path)
    try:
        source = read_source(data)
    except SourceEncodingError as error:
        collector.error(
            codes.FILE_ENCODING,
            f"{error}; a plan is UTF-8 text without a byte order mark and without NUL bytes",
        )
        return ParsedPlan(collector.sorted(), None, None)
    outline = parse_outline(source, collector)
    check_outline(outline, plan_id=plan_id, collector=collector)
    plan = None if collector.has_errors else _build_plan(outline)
    return ParsedPlan(collector.sorted(), outline, plan)

"""Change identifiers that a plan must not reuse.

A change ID collides when another known plan uses it, active or archived, or
when an OpenSpec change with that identifier exists, active or archived, that
the plan does not own. Both are read from the directory tree; the OpenSpec
executable is not started.
"""

from collections.abc import Iterator
from pathlib import Path

from sinsekvo.core.identifiers import validate_change_id
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.openspec.inspect import active_changes, archived_changes
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import Diagnostic, DiagnosticCollector, has_errors
from sinsekvo.plans.directory import (
    PLAN_FILE,
    PlanDirectory,
    companion_problem,
    has_json_plan,
    is_present,
)
from sinsekvo.plans.models import parse_plan
from sinsekvo.plans.parser import Outline
from sinsekvo.plans.rules import identifier_problem

OtherPlanReading = tuple[frozenset[str], str | None]


def _safe_change_ids(outline: Outline) -> Iterator[tuple[str, int]]:
    """Every well-formed change ID of the outline with the line of its entry."""
    for item in outline.items:
        entry = item.change_id
        if entry is not None and identifier_problem(entry.value, validate_change_id) is None:
            yield entry.value, entry.line


def _subdirectories(parent: Path) -> list[Path]:
    if not parent.is_dir():
        return []
    return sorted(entry for entry in parent.iterdir() if entry.is_dir())


def _read_other_plan(
    layout: ProjectLayout, directory: Path, expected_plan_id: str | None
) -> tuple[frozenset[str], str | None]:
    """The change IDs of the plan in ``directory`` and why they may be incomplete, if so."""
    if not directory.resolve().is_relative_to(layout.root.resolve()):
        return frozenset(), "its directory leads outside the repository"
    legacy_json = has_json_plan(directory)
    if not is_present(directory / PLAN_FILE):
        return frozenset(), "it is a legacy JSON plan" if legacy_json else None
    if companion_problem(directory, PLAN_FILE) is not None:
        return frozenset(), f"its {PLAN_FILE} is not a regular file inside its directory"
    relative = f"{layout.relative(directory)}/{PLAN_FILE}"
    try:
        data = (directory / PLAN_FILE).read_bytes()
    except OSError as error:
        return frozenset(), f"its {PLAN_FILE} cannot be read ({error.strerror})"
    parsed = parse_plan(data, plan_id=expected_plan_id, path=relative)
    change_ids = (
        frozenset(change_id for change_id, _ in _safe_change_ids(parsed.outline))
        if parsed.outline is not None
        else frozenset()
    )
    if legacy_json:
        return change_ids, "it is a legacy JSON plan"
    if parsed.lacks_completion_markers:
        return change_ids, "it is a legacy Markdown plan"
    if has_errors(parsed.diagnostics):
        return change_ids, "it is not a valid plan"
    return change_ids, None


class CollisionCache:
    """The change IDs read from other plans, shared by the validations of one invocation.

    ``list`` validates every plan, and each validation reads every other plan;
    with the cache each plan file is parsed once as "other plan". A reading is
    keyed by the resolved directory and the plan ID its location implies.
    """

    def __init__(self) -> None:
        self._readings: dict[tuple[Path, str | None], OtherPlanReading] = {}

    def reading(
        self, layout: ProjectLayout, directory: Path, expected_plan_id: str | None
    ) -> OtherPlanReading:
        key = (directory.resolve(), expected_plan_id)
        if key not in self._readings:
            self._readings[key] = _read_other_plan(layout, directory, expected_plan_id)
        return self._readings[key]


def _other_plans(layout: ProjectLayout, own: Path) -> Iterator[tuple[Path, str | None]]:
    """Every other plan directory with the plan ID its name implies, if it implies one.

    An archived plan lives in a directory with a date prefix, so its declared
    plan ID is not compared with the directory name.
    """
    own_resolved = own.resolve()
    for directory in _subdirectories(layout.plans_dir):
        if directory.resolve() != own_resolved:
            yield directory, directory.name
    for directory in _subdirectories(layout.archive_dir):
        yield directory, None


def collision_diagnostics(
    layout: ProjectLayout,
    directory: PlanDirectory,
    outline: Outline,
    *,
    openspec_dir: Path,
    owned_change_ids: frozenset[str],
    cache: CollisionCache | None = None,
) -> tuple[Diagnostic, ...]:
    """Collisions of the outline's change IDs with other plans and with OpenSpec changes.

    A plan whose change IDs cannot be read completely yields a warning instead
    of being treated as known; its own validation finds the collision from the
    other side once it is repaired.
    """
    collector = DiagnosticCollector(directory.relative_file(PLAN_FILE))
    used_by: dict[str, list[str]] = {}
    for other, expected_plan_id in _other_plans(layout, directory.path):
        label = layout.relative(other)
        change_ids, uncertainty = (
            _read_other_plan(layout, other, expected_plan_id)
            if cache is None
            else cache.reading(layout, other, expected_plan_id)
        )
        for change_id in change_ids:
            used_by.setdefault(change_id, []).append(label)
        if uncertainty is not None:
            collector.warning(
                codes.COLLISION_UNVERIFIED,
                f"the plan in {label} could not be read completely ({uncertainty}), so "
                "collisions with its change IDs are not fully checked",
            )

    active = frozenset(active_changes(openspec_dir))
    archived: dict[str, list[str]] = {}
    for change in archived_changes(openspec_dir):
        archived.setdefault(change.change_id, []).append(layout.relative(change.directory))
    active_root = layout.relative(openspec_dir / "changes")

    for change_id, line in _safe_change_ids(outline):
        if change_id in used_by:
            collector.error(
                codes.CHANGE_ID_PLAN_COLLISION,
                f"change ID `{change_id}` is also used by the plan in "
                + ", ".join(used_by[change_id]),
                line,
            )
        if change_id in owned_change_ids:
            continue
        changes = [f"{active_root}/{change_id}"] if change_id in active else []
        changes += archived.get(change_id, [])
        if changes:
            collector.error(
                codes.CHANGE_ID_OPENSPEC_COLLISION,
                f"change ID `{change_id}` equals an OpenSpec change that this plan does not "
                "own: " + ", ".join(changes),
                line,
            )
    return collector.sorted()

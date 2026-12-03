"""Identity, identifier, uniqueness and dependency rules of a plan.

The checks run on the raw outline so that every finding carries a line. The
pure functions at the top are shared with the validated model, which applies
the same rules to plans that are built directly.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from sinsekvo.core.identifiers import validate_change_id, validate_item_id, validate_plan_id
from sinsekvo.errors import InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import DiagnosticCollector
from sinsekvo.plans.parser import ItemOutline, Outline

SUPPORTED_SCHEMA_VERSION: Final = 2
MAX_REVISION_DIGITS = 18
"""A revision fits a signed 64-bit integer, so every consumer of the JSON output can hold it."""

DependencyProblemKind = Literal["duplicate", "unknown", "forward", "cycle"]


@dataclass(frozen=True)
class DependencyProblem:
    """A broken dependency rule.

    ``index`` is the position of the item whose ``Depends on`` entry is at
    fault. ``item_ids`` holds the offending dependency, or for a cycle every
    item of the cycle in document order.
    """

    kind: DependencyProblemKind
    index: int
    item_ids: tuple[str, ...]


def identifier_problem(value: str, validator: Callable[[str], str]) -> str | None:
    """Why ``value`` is not a safe identifier, or ``None`` if it is one."""
    try:
        validator(value)
    except InvalidInputError as error:
        return error.message
    return None


def is_canonical_revision(text: str) -> bool:
    """Whether ``text`` is a positive decimal integer without sign, space or leading zero.

    At most ``MAX_REVISION_DIGITS`` digits are accepted.
    """
    return (
        text.isascii()
        and text.isdigit()
        and not text.startswith("0")
        and len(text) <= MAX_REVISION_DIGITS
    )


def later_duplicates(values: Sequence[str | None]) -> dict[int, int]:
    """Map the position of every repeated value to the position of its first occurrence."""
    first: dict[str, int] = {}
    repeated: dict[int, int] = {}
    for index, value in enumerate(values):
        if value is None:
            continue
        if value in first:
            repeated[index] = first[value]
        else:
            first[value] = index
    return repeated


def _cycles(edges: Mapping[int, Sequence[int]], count: int) -> list[tuple[int, ...]]:
    """Strongly connected components that hold a cycle, each sorted, in document order.

    Tarjan's algorithm with an explicit stack, so a long dependency chain
    cannot exhaust the interpreter's recursion limit.
    """
    order: dict[int, int] = {}
    low: dict[int, int] = {}
    stack: list[int] = []
    on_stack: set[int] = set()
    found: list[tuple[int, ...]] = []

    def enter(node: int) -> tuple[int, int]:
        order[node] = low[node] = len(order)
        stack.append(node)
        on_stack.add(node)
        return node, 0

    for root in range(count):
        if root in order:
            continue
        work = [enter(root)]
        while work:
            node, position = work[-1]
            successors = edges.get(node, ())
            if position < len(successors):
                work[-1] = (node, position + 1)
                successor = successors[position]
                if successor not in order:
                    work.append(enter(successor))
                elif successor in on_stack:
                    low[node] = min(low[node], order[successor])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] != order[node]:
                continue
            component: list[int] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or node in successors:
                found.append(tuple(sorted(component)))
    return sorted(found)


def dependency_problems(
    item_ids: Sequence[str | None], dependencies: Sequence[Sequence[str] | None]
) -> list[DependencyProblem]:
    """Check every dependency list against the items, in document order.

    A dependency must name an item, only once, and that item must appear
    earlier. A reference to the item itself is reported as a cycle only.
    """
    position_of: dict[str, int] = {}
    for index, item_id in enumerate(item_ids):
        if item_id is not None:
            position_of.setdefault(item_id, index)
    problems: list[DependencyProblem] = []
    edges: dict[int, list[int]] = {}
    for index, listed in enumerate(dependencies):
        seen: set[str] = set()
        repeated: set[str] = set()
        for dependency in listed or ():
            if dependency in seen:
                if dependency not in repeated:
                    problems.append(DependencyProblem("duplicate", index, (dependency,)))
                    repeated.add(dependency)
                continue
            seen.add(dependency)
            target = position_of.get(dependency)
            if target is None:
                problems.append(DependencyProblem("unknown", index, (dependency,)))
                continue
            edges.setdefault(index, []).append(target)
            if target > index:
                problems.append(DependencyProblem("forward", index, (dependency,)))
    for component in _cycles(edges, len(item_ids)):
        members = tuple(item_id for index in component if (item_id := item_ids[index]) is not None)
        problems.append(DependencyProblem("cycle", component[0], members))
    return problems


def _quoted(values: Sequence[str]) -> str:
    return ", ".join(f"`{value}`" for value in values)


def _check_identity(outline: Outline, plan_id: str | None, collector: DiagnosticCollector) -> None:
    declared = outline.plan_id
    if declared is not None:
        problem = identifier_problem(declared.value, validate_plan_id)
        if problem is not None:
            collector.error(codes.ID_INVALID, problem, declared.line)
        elif plan_id is not None and declared.value != plan_id:
            collector.error(
                codes.ID_MISMATCH,
                f"Plan ID `{declared.value}` differs from the name of its directory, `{plan_id}`",
                declared.line,
            )
    version = outline.schema_version
    if version is not None and version.value != str(SUPPORTED_SCHEMA_VERSION):
        collector.error(
            codes.SCHEMA_VERSION_UNSUPPORTED,
            f"schema version `{version.value}` is not supported; "
            f"the supported version is {SUPPORTED_SCHEMA_VERSION}",
            version.line,
        )
    revision = outline.revision
    if revision is not None and not is_canonical_revision(revision.value):
        collector.error(
            codes.REVISION_INVALID,
            "the revision must be a positive decimal integer without sign, whitespace or "
            f"leading zero, of at most {MAX_REVISION_DIGITS} digits",
            revision.line,
        )


def _check_identifiers(items: Sequence[ItemOutline], collector: DiagnosticCollector) -> None:
    safe_item_ids: list[str | None] = []
    safe_change_ids: list[str | None] = []
    for item in items:
        item_problem = (
            None if item.item_id is None else identifier_problem(item.item_id, validate_item_id)
        )
        if item_problem is not None:
            collector.error(codes.ITEM_ID_INVALID, item_problem, item.line)
        safe_item_ids.append(None if item_problem is not None else item.item_id)
        change_problem = (
            None
            if item.change_id is None
            else identifier_problem(item.change_id.value, validate_change_id)
        )
        if change_problem is not None and item.change_id is not None:
            collector.error(codes.CHANGE_ID_INVALID, change_problem, item.change_id.line)
        safe_change_ids.append(
            None if change_problem is not None or item.change_id is None else item.change_id.value
        )
    for index, first in later_duplicates(safe_item_ids).items():
        collector.error(
            codes.ITEM_ID_DUPLICATE,
            f"item identifier `{items[index].item_id}` is already used by the item on "
            f"line {items[first].line}",
            items[index].line,
        )
    for index, first in later_duplicates(safe_change_ids).items():
        change_id = items[index].change_id
        earlier = items[first]
        if change_id is not None:
            owner = f"item `{earlier.item_id}`" if earlier.item_id is not None else "the item"
            collector.error(
                codes.CHANGE_ID_DUPLICATE,
                f"change ID `{change_id.value}` is already used by {owner} on line {earlier.line}",
                change_id.line,
            )


def _check_dependencies(items: Sequence[ItemOutline], collector: DiagnosticCollector) -> None:
    item_ids = [item.item_id for item in items]
    listed = [None if item.depends_on is None else item.depends_on.item_ids for item in items]
    for problem in dependency_problems(item_ids, listed):
        entry = items[problem.index].depends_on
        if entry is None:
            continue
        names = _quoted(problem.item_ids)
        if problem.kind == "duplicate":
            collector.error(
                codes.DEPENDENCY_DUPLICATE,
                f"dependency {names} is listed more than once",
                entry.line,
            )
        elif problem.kind == "unknown":
            collector.error(
                codes.DEPENDENCY_UNKNOWN,
                f"dependency {names} names no item of this plan",
                entry.line,
            )
        elif problem.kind == "forward":
            collector.error(
                codes.DEPENDENCY_FORWARD,
                f"dependency {names} names an item that appears later in the plan; an item "
                "may depend only on items above it",
                entry.line,
            )
        elif len(problem.item_ids) == 1:
            collector.error(codes.DEPENDENCY_CYCLE, f"item {names} depends on itself", entry.line)
        else:
            collector.error(
                codes.DEPENDENCY_CYCLE, f"the items {names} form a dependency cycle", entry.line
            )


def check_outline(outline: Outline, *, plan_id: str | None, collector: DiagnosticCollector) -> None:
    """Report every violation of the plan rules that the grammar alone cannot express.

    ``plan_id`` is the name of the plan's directory; ``None`` skips the
    comparison with the declared ``Plan ID``.
    """
    _check_identity(outline, plan_id, collector)
    _check_identifiers(outline.items, collector)
    _check_dependencies(outline.items, collector)

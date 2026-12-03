"""Delta specifications of a change and confirmation that the base specifications reflect them.

A delta file ``specs/<capability>/spec.md`` holds up to four sections,
``## ADDED|MODIFIED|REMOVED|RENAMED Requirements``. Requirement blocks start
at ``### Requirement: <name>`` and run to the next ``### `` or ``## ``
header; lines inside fenced code blocks are content, never headers. RENAMED
pairs ``- FROM: `### Requirement: A` `` with ``- TO: `### Requirement: B` ``.

Confirmation compares the state of the base specifications, not archive's
counts, so a delta that was synced before archiving confirms like one that
archive merged. Bodies are compared after removing trailing whitespace from
each line and blank lines around the block, which tolerates editors that
trim lines but nothing else.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml

Operation = Literal["ADDED", "MODIFIED", "REMOVED", "RENAMED"]

CHANGE_METADATA_FILE = ".openspec.yaml"
SPEC_FILE = "spec.md"
SKIP_SPECS_KEY = "skip_specs"

_SECTIONS: dict[str, Operation] = {
    f"## {operation} Requirements": operation
    for operation in ("ADDED", "MODIFIED", "REMOVED", "RENAMED")
}
_REQUIREMENT_PREFIX = "### Requirement:"
_FROM_PREFIX = "- FROM:"
_TO_PREFIX = "- TO:"
_FENCE_CHARACTERS = "`~"
_MAX_FENCE_INDENT = 3


@dataclass(frozen=True)
class RequirementBlock:
    """A requirement's name and its normalized body, without the header line."""

    name: str
    body: str


@dataclass(frozen=True)
class Rename:
    source: str
    target: str


@dataclass(frozen=True)
class CapabilityDelta:
    """The operations a change declares for one capability."""

    capability: str
    added: tuple[RequirementBlock, ...] = ()
    modified: tuple[RequirementBlock, ...] = ()
    removed: tuple[str, ...] = ()
    renamed: tuple[Rename, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.modified or self.removed or self.renamed)


@dataclass(frozen=True)
class Unconfirmed:
    """A spec update the base specifications do not reflect."""

    capability: str
    requirement: str | None
    reason: str

    def describe(self) -> str:
        subject = self.capability or "<change>"
        if self.requirement is not None:
            subject += f": requirement `{self.requirement}`"
        return f"{subject}: {self.reason}"


@dataclass(frozen=True)
class SpecConfirmation:
    """Whether every spec update of an archived change is reflected in the base specifications."""

    not_applicable: bool
    capabilities: tuple[str, ...]
    problems: tuple[Unconfirmed, ...] = field(default=())

    @property
    def confirmed(self) -> bool:
        return not self.problems


@dataclass
class _Fence:
    character: str
    length: int


def _fence_marker(line: str) -> tuple[str, int, str] | None:
    """The fence character, run length and remainder of a fence line, if it is one."""
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > _MAX_FENCE_INDENT or not stripped:
        return None
    character = stripped[0]
    if character not in _FENCE_CHARACTERS:
        return None
    length = len(stripped) - len(stripped.lstrip(character))
    if length < 3:
        return None
    return character, length, stripped[length:]


def _outside_fences(lines: Iterable[str]) -> Iterator[tuple[str, bool]]:
    """Each line with whether it may be a header, that is whether it lies outside a fence."""
    fence: _Fence | None = None
    for line in lines:
        marker = _fence_marker(line)
        if fence is None:
            if marker is not None:
                character, length, rest = marker
                if not (character == "`" and "`" in rest):
                    fence = _Fence(character, length)
                yield line, False
                continue
            yield line, True
            continue
        if marker is not None:
            character, length, rest = marker
            if character == fence.character and length >= fence.length and not rest.strip():
                fence = None
        yield line, False


def normalize_body(lines: Iterable[str]) -> str:
    """Trailing whitespace removed from each line, blank lines around the block dropped."""
    trimmed = [line.rstrip() for line in lines]
    while trimmed and not trimmed[0]:
        trimmed.pop(0)
    while trimmed and not trimmed[-1]:
        trimmed.pop()
    return "\n".join(trimmed)


def _requirement_name(header: str) -> str:
    return header.removeprefix(_REQUIREMENT_PREFIX).strip()


def _is_section_header(line: str) -> bool:
    return line.startswith("## ")


def _is_block_header(line: str) -> bool:
    return line.startswith("### ")


def _quoted_requirement(text: str) -> str:
    value = text.strip().strip("`").strip()
    return _requirement_name(value) if value.startswith(_REQUIREMENT_PREFIX) else value


@dataclass
class _Collector:
    section: Operation | None = None
    name: str | None = None
    lines: list[str] = field(default_factory=list)
    blocks: dict[Operation, list[RequirementBlock]] = field(
        default_factory=lambda: {"ADDED": [], "MODIFIED": [], "REMOVED": []}
    )
    renames: list[Rename] = field(default_factory=list)
    pending_from: str | None = None

    def close(self) -> None:
        if self.section is not None and self.name is not None:
            self.blocks[self.section].append(
                RequirementBlock(self.name, normalize_body(self.lines))
            )
        self.name = None
        self.lines = []


def parse_delta(text: str, capability: str) -> CapabilityDelta:
    """The operations of one delta file."""
    collector = _Collector()
    for line, header_allowed in _outside_fences(text.splitlines()):
        if header_allowed and _is_section_header(line):
            collector.close()
            collector.section = _SECTIONS.get(line.rstrip())
            continue
        if header_allowed and _is_block_header(line):
            collector.close()
            if collector.section in ("ADDED", "MODIFIED", "REMOVED") and line.startswith(
                _REQUIREMENT_PREFIX
            ):
                collector.name = _requirement_name(line)
            continue
        if collector.section == "RENAMED" and header_allowed:
            stripped = line.strip()
            if stripped.startswith(_FROM_PREFIX):
                collector.pending_from = _quoted_requirement(stripped.removeprefix(_FROM_PREFIX))
            elif stripped.startswith(_TO_PREFIX) and collector.pending_from is not None:
                target = _quoted_requirement(stripped.removeprefix(_TO_PREFIX))
                collector.renames.append(Rename(collector.pending_from, target))
                collector.pending_from = None
            continue
        if collector.name is not None:
            collector.lines.append(line)
    collector.close()
    return CapabilityDelta(
        capability=capability,
        added=tuple(collector.blocks["ADDED"]),
        modified=tuple(collector.blocks["MODIFIED"]),
        removed=tuple(block.name for block in collector.blocks["REMOVED"]),
        renamed=tuple(collector.renames),
    )


def base_requirements(text: str) -> list[RequirementBlock]:
    """Every requirement block of a base specification, in document order."""
    blocks: list[RequirementBlock] = []
    name: str | None = None
    lines: list[str] = []
    for line, header_allowed in _outside_fences(text.splitlines()):
        if header_allowed and (_is_section_header(line) or _is_block_header(line)):
            if name is not None:
                blocks.append(RequirementBlock(name, normalize_body(lines)))
            name = _requirement_name(line) if line.startswith(_REQUIREMENT_PREFIX) else None
            lines = []
            continue
        if name is not None:
            lines.append(line)
    if name is not None:
        blocks.append(RequirementBlock(name, normalize_body(lines)))
    return blocks


def read_change_deltas(change_dir: Path) -> list[CapabilityDelta]:
    """The delta of every capability under ``<change>/specs/``, sorted by capability."""
    specs = change_dir / "specs"
    if not specs.is_dir():
        return []
    deltas = []
    for path in sorted(specs.rglob(SPEC_FILE)):
        if not path.is_file() or path.parent == specs:
            continue
        capability = path.parent.relative_to(specs).as_posix()
        deltas.append(parse_delta(path.read_text(encoding="utf-8"), capability))
    return deltas


def declares_skip_specs(change_dir: Path) -> bool:
    """Whether ``.openspec.yaml`` declares ``skip_specs: true``, the upstream spec-free marker."""
    path = change_dir / CHANGE_METADATA_FILE
    if not path.is_file():
        return False
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False
    return isinstance(data, dict) and data.get(SKIP_SPECS_KEY) is True


def _check_capability(delta: CapabilityDelta, specs_dir: Path) -> list[Unconfirmed]:
    capability = delta.capability
    path = specs_dir / capability / SPEC_FILE
    if not path.is_file():
        needs_file = delta.added or delta.modified or delta.renamed
        if needs_file:
            return [Unconfirmed(capability, None, f"{SPEC_FILE} does not exist")]
        return []
    try:
        blocks = base_requirements(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        return [Unconfirmed(capability, None, f"{SPEC_FILE} cannot be read ({error})")]
    by_name: dict[str, list[str]] = {}
    for block in blocks:
        by_name.setdefault(block.name, []).append(block.body)
    problems = []
    for operation, requirements in (("added", delta.added), ("modified", delta.modified)):
        for requirement in requirements:
            bodies = by_name.get(requirement.name, [])
            if len(bodies) != 1:
                problems.append(
                    Unconfirmed(
                        capability,
                        requirement.name,
                        f"{operation} requirement occurs {len(bodies)} times in the base spec",
                    )
                )
            elif bodies[0] != requirement.body:
                problems.append(
                    Unconfirmed(
                        capability,
                        requirement.name,
                        f"{operation} requirement differs from the delta in the base spec",
                    )
                )
    for name in delta.removed:
        if name in by_name:
            problems.append(
                Unconfirmed(capability, name, "removed requirement is still in the base spec")
            )
    for rename in delta.renamed:
        if rename.source in by_name:
            problems.append(
                Unconfirmed(capability, rename.source, "renamed requirement keeps its old name")
            )
        if len(by_name.get(rename.target, [])) != 1:
            problems.append(
                Unconfirmed(
                    capability, rename.target, "new name of a renamed requirement is absent"
                )
            )
    return problems


def confirm_spec_updates(change_dir: Path, specs_dir: Path) -> SpecConfirmation:
    """Confirm that ``specs_dir`` reflects every delta of the change in ``change_dir``."""
    deltas = [delta for delta in read_change_deltas(change_dir) if not delta.is_empty]
    capabilities = tuple(delta.capability for delta in deltas)
    if not deltas:
        if declares_skip_specs(change_dir):
            return SpecConfirmation(not_applicable=True, capabilities=())
        return SpecConfirmation(
            not_applicable=False,
            capabilities=(),
            problems=(
                Unconfirmed(
                    "",
                    None,
                    f"the change has no delta and does not declare `{SKIP_SPECS_KEY}: true`",
                ),
            ),
        )
    problems = [problem for delta in deltas for problem in _check_capability(delta, specs_dir)]
    return SpecConfirmation(
        not_applicable=False, capabilities=capabilities, problems=tuple(problems)
    )

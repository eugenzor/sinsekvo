"""Discovery of the installed OpenSpec workflow skills.

Availability is judged by the presence of each skill, never by the name of
the OpenSpec profile. No verify skill is looked for: verification is a native
Sinsekvo workflow.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

Scope = Literal["project", "user"]

REQUIRED_SKILLS = (
    "openspec-explore",
    "openspec-propose",
    "openspec-apply-change",
    "openspec-archive-change",
)
# The archive skill merges specifications inline when this one is absent.
OPTIONAL_SKILLS = ("openspec-sync-specs",)
SKILL_FILENAME = "SKILL.md"

# Skill directories per provider, relative to the repository root (project
# scope) and to the home directory (user scope), in order of precedence.
SKILL_DIRECTORIES: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude/skills", ".agents/skills"),
    "codex": (".agents/skills",),
}


@dataclass(frozen=True)
class SkillLocation:
    scope: Scope
    directory: Path


@dataclass(frozen=True)
class SkillResult:
    """Whether and where one workflow skill was found."""

    name: str
    required: bool
    found: bool
    scope: Scope | None
    path: Path | None


@dataclass(frozen=True)
class WorkflowDiscovery:
    skills: tuple[SkillResult, ...]
    searched: tuple[Path, ...]

    @property
    def missing_required(self) -> tuple[str, ...]:
        return tuple(skill.name for skill in self.skills if skill.required and not skill.found)


def search_locations(provider: str, root: Path, home: Path) -> tuple[SkillLocation, ...]:
    """Where skills are looked for: project scope first, then user scope."""
    relative = SKILL_DIRECTORIES[provider]
    return (
        *(SkillLocation("project", root / directory) for directory in relative),
        *(SkillLocation("user", home / directory) for directory in relative),
    )


def _declared_name(skill_file: Path) -> str | None:
    """The ``name`` in the YAML front matter of a skill file, if any."""
    try:
        text = skill_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(index for index, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        return None
    try:
        front_matter = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError:
        return None
    name = front_matter.get("name") if isinstance(front_matter, dict) else None
    return name if isinstance(name, str) else None


def _find(name: str, locations: tuple[SkillLocation, ...]) -> tuple[Scope, Path] | None:
    for location in locations:
        skill_file = location.directory / name / SKILL_FILENAME
        if skill_file.is_file() and _declared_name(skill_file) == name:
            return location.scope, skill_file
    return None


def discover_workflows(provider: str, root: Path, home: Path) -> WorkflowDiscovery:
    """Find every required and optional workflow skill for ``provider``."""
    locations = search_locations(provider, root, home)
    results = []
    for name in (*REQUIRED_SKILLS, *OPTIONAL_SKILLS):
        match = _find(name, locations)
        results.append(
            SkillResult(
                name=name,
                required=name in REQUIRED_SKILLS,
                found=match is not None,
                scope=match[0] if match is not None else None,
                path=match[1] if match is not None else None,
            )
        )
    return WorkflowDiscovery(
        skills=tuple(results),
        searched=tuple(location.directory for location in locations),
    )

"""The plan directory: where a plan lives and which files Sinsekvo opens in it.

Schema version 2 has no field that names another file, so the files a plan
references are exactly the fixed companion set below. Paths written in prose
or in prompts are text for the agent and are neither opened nor checked.
"""

from dataclasses import dataclass
from pathlib import Path

from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.paths import ProjectLayout, resolve_within
from sinsekvo.errors import InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.diagnostics import Diagnostic

PLAN_FILE = "plan.md"
PROPOSAL_FILE = "proposal.md"
EXPLORATION_FILE = "exploration.md"
METADATA_FILE = "metadata.json"
REPORT_FILE = "report.md"
COMPANION_FILES = (PLAN_FILE, PROPOSAL_FILE, EXPLORATION_FILE, METADATA_FILE, REPORT_FILE)
LEGACY_JSON_PLAN_FILE = "plan.json"

PLAN_NOT_FOUND = "plan.not_found"
PLAN_FILE_UNREADABLE = "plan.file.unreadable"


@dataclass(frozen=True)
class PlanDirectory:
    """The directory ``sinsekvo/plans/<plan-id>`` of one plan."""

    plan_id: str
    path: Path
    relative: str

    def file(self, name: str) -> Path:
        return self.path / name

    def relative_file(self, name: str) -> str:
        """The repository-relative path of a file in the directory, with forward slashes."""
        return f"{self.relative}/{name}"

    def read(self, name: str) -> bytes:
        """The bytes of a companion file that passed its containment check."""
        try:
            return self.file(name).read_bytes()
        except OSError as error:
            raise InvalidInputError(
                f"{self.relative_file(name)} cannot be read: {error.strerror or error}",
                code=PLAN_FILE_UNREADABLE,
            ) from error


@dataclass(frozen=True)
class CompanionProblem:
    """Why a companion file must not be opened."""

    code: str
    message: str


def is_present(path: Path) -> bool:
    """Whether ``path`` exists as any kind of entry, including a dangling link."""
    return path.is_symlink() or path.exists()


def locate_plan_directory(layout: ProjectLayout, plan_id: str) -> PlanDirectory:
    """Resolve the directory of ``plan_id`` inside the repository.

    The identifier is validated before any path is derived from it, and a
    directory that leads outside the repository through a link is rejected
    before anything in it is read.
    """
    validate_plan_id(plan_id)
    relative = layout.relative(layout.plans_dir / plan_id)
    path = resolve_within(layout.root, relative)
    if not path.is_dir():
        raise InvalidInputError(
            f"plan `{plan_id}` not found: {relative} is not a directory",
            code=PLAN_NOT_FOUND,
            remediation="check the plan identifier against the directories in sinsekvo/plans/",
        )
    return PlanDirectory(plan_id, path, relative)


def companion_problem(directory: Path, name: str) -> CompanionProblem | None:
    """Check that ``name`` in ``directory`` is a regular file that stays inside it.

    A link to another file in the same directory is accepted. A file that
    fails this check must never be opened.
    """
    try:
        resolved_directory = directory.resolve()
        resolved = (directory / name).resolve()
    except (OSError, RuntimeError):
        return CompanionProblem(
            codes.COMPANION_NOT_A_FILE, f"`{name}` cannot be resolved to a regular file"
        )
    if not resolved.is_relative_to(resolved_directory):
        return CompanionProblem(
            codes.COMPANION_ESCAPES,
            f"`{name}` resolves outside the plan directory; it was not read",
        )
    if not resolved.is_file():
        return CompanionProblem(codes.COMPANION_NOT_A_FILE, f"`{name}` is not a regular file")
    return None


def check_companions(directory: PlanDirectory) -> tuple[frozenset[str], tuple[Diagnostic, ...]]:
    """The companion files that may be opened, and a diagnostic for each that may not."""
    usable: set[str] = set()
    diagnostics: list[Diagnostic] = []
    for name in COMPANION_FILES:
        if not is_present(directory.file(name)):
            continue
        problem = companion_problem(directory.path, name)
        if problem is None:
            usable.add(name)
        else:
            diagnostics.append(
                Diagnostic(problem.code, "error", problem.message, directory.relative_file(name))
            )
    return frozenset(usable), tuple(diagnostics)


def has_json_plan(directory: Path) -> bool:
    """Whether the directory holds a plan in the legacy JSON format. The file is not opened."""
    return is_present(directory / LEGACY_JSON_PLAN_FILE)

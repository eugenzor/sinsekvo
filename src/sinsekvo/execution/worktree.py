"""Read-only Git queries: the work tree test, its status and its file listing.

These are the only Git command lines Sinsekvo builds. Each runs with
``GIT_OPTIONAL_LOCKS=0`` so that ``git status`` does not refresh the index,
and none of them changes the repository.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.process import CommandResult, run_command
from sinsekvo.errors import IncompatibleEnvironmentError

GIT = "git"
WORK_TREE_ARGS: tuple[str, ...] = (GIT, "rev-parse", "--is-inside-work-tree")
STATUS_ARGS: tuple[str, ...] = (GIT, "status", "--porcelain=v1", "-z", "--untracked-files=all")
LIST_FILES_ARGS: tuple[str, ...] = (
    GIT,
    "ls-files",
    "-z",
    "--cached",
    "--others",
    "--exclude-standard",
)
RUNTIME_PATHSPEC = ":(exclude)sinsekvo/.runtime"

_RENAME_OR_COPY = frozenset("RC")


@dataclass(frozen=True)
class StatusEntry:
    """One uncommitted change: Git's two-letter status and the path, with the source of a rename."""

    status: str
    path: str
    original: str | None = None


def _environment() -> dict[str, str]:
    return {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}


def _git(root: Path, argv: tuple[str, ...]) -> CommandResult:
    return run_command(argv, cwd=root, env=_environment())


def _require_success(result: CommandResult) -> CommandResult:
    if result.returncode != 0:
        raise IncompatibleEnvironmentError(
            f"`{' '.join(result.argv)}` failed with exit code {result.returncode}",
            code="git.failed",
            detail=result.stderr.strip(),
            remediation="run Sinsekvo inside a healthy Git work tree",
        )
    return result


def is_work_tree(root: Path) -> bool:
    """Whether ``root`` lies inside a Git work tree; a missing Git executable raises."""
    result = _git(root, WORK_TREE_ARGS)
    return result.returncode == 0 and result.stdout.strip() == "true"


def status_arguments(plan_id: str) -> tuple[str, ...]:
    """The status command line, without the plan's own directory and the runtime directory."""
    validate_plan_id(plan_id)
    return (
        *STATUS_ARGS,
        "--",
        ".",
        f":(exclude)sinsekvo/plans/{plan_id}",
        RUNTIME_PATHSPEC,
    )


def all_status_arguments() -> tuple[str, ...]:
    """The status command line with the plan directories; only the runtime directory is left out."""
    return (*STATUS_ARGS, "--", ".", RUNTIME_PATHSPEC)


def parse_porcelain(output: str) -> list[StatusEntry]:
    """Entries of ``git status --porcelain=v1 -z``; a rename is followed by its source path."""
    fields = output.split("\0")
    entries: list[StatusEntry] = []
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if not field:
            continue
        if len(field) < 4 or field[2] != " ":
            raise IncompatibleEnvironmentError(
                "`git status` printed an entry Sinsekvo cannot read",
                code="git.failed",
                detail=repr(field),
            )
        status, path = field[:2], field[3:]
        original = None
        if _RENAME_OR_COPY & set(status) and index < len(fields):
            original = fields[index]
            index += 1
        entries.append(StatusEntry(status, path, original))
    return entries


def uncommitted_changes(root: Path, plan_id: str) -> list[StatusEntry]:
    """Uncommitted and untracked, not ignored, changes outside the plan and runtime directories."""
    result = _require_success(_git(root, status_arguments(plan_id)))
    return parse_porcelain(result.stdout)


def all_uncommitted_changes(root: Path) -> list[StatusEntry]:
    """Uncommitted and untracked, not ignored, changes anywhere but in the runtime directory."""
    result = _require_success(_git(root, all_status_arguments()))
    return parse_porcelain(result.stdout)


def listed_files(root: Path) -> list[str]:
    """Tracked files and untracked files Git does not ignore, relative to ``root``, deduplicated."""
    result = _require_success(_git(root, LIST_FILES_ARGS))
    return sorted({entry for entry in result.stdout.split("\0") if entry})

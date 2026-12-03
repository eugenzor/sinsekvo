"""Read-only inspection of the OpenSpec tree on disk."""

import re
from dataclasses import dataclass
from pathlib import Path

from sinsekvo.core.identifiers import validate_change_id
from sinsekvo.errors import InvalidInputError

ARCHIVE_DIRECTORY = "archive"
_ARCHIVE_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-(?P<change_id>.+)")


@dataclass(frozen=True)
class ArchivedChange:
    """An archive directory and the change identifier its name carries."""

    change_id: str
    directory: Path


def active_changes(openspec_dir: Path) -> list[str]:
    """Names of the change directories outside the archive, sorted."""
    changes = openspec_dir / "changes"
    if not changes.is_dir():
        return []
    return sorted(
        entry.name
        for entry in changes.iterdir()
        if entry.is_dir() and entry.name != ARCHIVE_DIRECTORY and not entry.name.startswith(".")
    )


def _archived_change_id(name: str) -> str | None:
    """The identifier in an archive directory name ``YYYY-MM-DD-<change-id>``."""
    match = _ARCHIVE_NAME.fullmatch(name)
    if match is None:
        return None
    change_id = match.group("change_id")
    try:
        validate_change_id(change_id)
    except InvalidInputError:
        return None
    return change_id


def archived_changes(openspec_dir: Path) -> list[ArchivedChange]:
    """Every archived change, sorted by directory name, read in one pass.

    Entries that are not directories, names without a date prefix and names
    whose remainder is not a safe change identifier are left out.
    """
    archive = openspec_dir / "changes" / ARCHIVE_DIRECTORY
    if not archive.is_dir():
        return []
    found: list[ArchivedChange] = []
    for entry in sorted(archive.iterdir()):
        change_id = _archived_change_id(entry.name)
        if change_id is not None and entry.is_dir():
            found.append(ArchivedChange(change_id, entry))
    return found


def find_archives(openspec_dir: Path, change_id: str) -> list[Path]:
    """Archive directories named ``YYYY-MM-DD-<change_id>``, sorted.

    Only a date prefix followed by the exact identifier matches; a directory
    whose name merely contains the identifier does not. More than one result
    means the archive is ambiguous, which the caller must treat as such.
    """
    validate_change_id(change_id)
    return [
        archived.directory
        for archived in archived_changes(openspec_dir)
        if archived.change_id == change_id
    ]


def base_capabilities(openspec_dir: Path) -> list[str]:
    """Capability paths of every base specification, sorted."""
    specs = openspec_dir / "specs"
    if not specs.is_dir():
        return []
    return sorted(
        path.parent.relative_to(specs).as_posix()
        for path in specs.rglob("spec.md")
        if path.is_file() and path.parent != specs
    )

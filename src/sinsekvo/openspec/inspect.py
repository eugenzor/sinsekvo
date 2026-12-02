"""Read-only inspection of the OpenSpec tree on disk."""

import re
from pathlib import Path

from sinsekvo.core.identifiers import validate_change_id

ARCHIVE_DIRECTORY = "archive"
_DATE_PREFIX = r"\d{4}-\d{2}-\d{2}-"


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


def find_archives(openspec_dir: Path, change_id: str) -> list[Path]:
    """Archive directories named ``YYYY-MM-DD-<change_id>``, sorted.

    Only a date prefix followed by the exact identifier matches; a directory
    whose name merely contains the identifier does not. More than one result
    means the archive is ambiguous, which the caller must treat as such.
    """
    validate_change_id(change_id)
    archive = openspec_dir / "changes" / ARCHIVE_DIRECTORY
    if not archive.is_dir():
        return []
    pattern = re.compile(_DATE_PREFIX + re.escape(change_id))
    return sorted(
        entry
        for entry in archive.iterdir()
        if entry.is_dir() and pattern.fullmatch(entry.name) is not None
    )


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

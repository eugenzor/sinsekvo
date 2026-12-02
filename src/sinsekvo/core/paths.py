"""Repository root discovery, the project layout and path containment."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError

SINSEKVO_DIRECTORY = "sinsekvo"
CONFIG_FILENAME = "config.yaml"
DEFAULT_OPENSPEC_ROOT = "openspec"
RUNTIME_GITIGNORE_ENTRY = "sinsekvo/.runtime/"


@dataclass(frozen=True)
class ProjectLayout:
    """The fixed Sinsekvo paths inside a repository."""

    root: Path

    @property
    def sinsekvo_dir(self) -> Path:
        return self.root / SINSEKVO_DIRECTORY

    @property
    def plans_dir(self) -> Path:
        return self.sinsekvo_dir / "plans"

    @property
    def archive_dir(self) -> Path:
        return self.sinsekvo_dir / "archive"

    @property
    def runtime_dir(self) -> Path:
        return self.sinsekvo_dir / ".runtime"

    @property
    def config_path(self) -> Path:
        return self.sinsekvo_dir / CONFIG_FILENAME

    @property
    def installation_manifest_path(self) -> Path:
        return self.sinsekvo_dir / ".installation.json"

    @property
    def gitignore_path(self) -> Path:
        return self.root / ".gitignore"

    def directories(self) -> tuple[Path, ...]:
        """The directories ``init`` creates, parents first."""
        return (self.sinsekvo_dir, self.plans_dir, self.archive_dir, self.runtime_dir)

    def relative(self, path: Path) -> str:
        """Render ``path`` relative to the root with forward slashes."""
        return path.relative_to(self.root).as_posix()


def _has_marker(directory: Path) -> bool:
    return (
        (directory / SINSEKVO_DIRECTORY / CONFIG_FILENAME).is_file()
        or (directory / DEFAULT_OPENSPEC_ROOT).is_dir()
        or (directory / ".git").exists()
    )


def find_repository_root(start: Path) -> Path:
    """Return the nearest ancestor of ``start`` that is a repository root.

    A root is a directory that holds a Sinsekvo configuration, an OpenSpec
    root or a Git entry. Git itself is not required.
    """
    current = start.resolve()
    for candidate in (current, *current.parents):
        if _has_marker(candidate):
            return candidate
    raise IncompatibleEnvironmentError(
        f"no repository root found at or above {current}",
        code="repository.not_found",
        remediation="run the command inside a repository where `openspec init` has been run",
    )


def assert_contained(root: Path, path: Path) -> None:
    """Fail unless ``path``, with symbolic links resolved, lies inside ``root``."""
    resolved_root = root.resolve()
    resolved = path.resolve()
    if resolved != resolved_root and not resolved.is_relative_to(resolved_root):
        raise InvalidInputError(
            f"path {path} resolves outside the repository root {resolved_root}",
            code="path.escapes_root",
        )


def validate_relative_path(candidate: str) -> PurePosixPath:
    """Check that ``candidate`` is a relative path without traversal."""
    if not isinstance(candidate, str) or not candidate or candidate.strip() != candidate:
        raise InvalidInputError(
            "path must be a non-empty string without surrounding whitespace",
            code="path.invalid",
        )
    if "\0" in candidate:
        raise InvalidInputError("path contains a NUL byte", code="path.invalid")
    posix = PurePosixPath(candidate)
    if posix.is_absolute() or PureWindowsPath(candidate).is_absolute():
        raise InvalidInputError(
            f"path {candidate!r} must be relative to the repository root",
            code="path.absolute",
        )
    if ".." in posix.parts or ".." in PureWindowsPath(candidate).parts:
        raise InvalidInputError(
            f"path {candidate!r} must not contain parent-directory components",
            code="path.traversal",
        )
    return posix


def resolve_within(root: Path, candidate: str) -> Path:
    """Join a repository-relative path to ``root`` after checking containment.

    Absolute paths, parent traversal and symbolic links that lead outside the
    root are rejected. A link whose target stays inside the root is accepted.
    """
    relative = validate_relative_path(candidate)
    joined = root.joinpath(*relative.parts)
    assert_contained(root, joined)
    return joined

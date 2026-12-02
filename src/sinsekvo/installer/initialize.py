"""The base of ``sinsekvo init``: project layout, configuration and .gitignore.

Nothing is created until every conflict check and the OpenSpec precondition
have passed. OpenSpec itself is only read, never installed or reconfigured.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from sinsekvo.config import LoadedConfig, default_config, default_config_bytes, load_config
from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.paths import (
    RUNTIME_GITIGNORE_ENTRY,
    ProjectLayout,
    assert_contained,
    find_repository_root,
)
from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.openspec.adapter import INIT_REMEDIATION, OpenSpecAdapter
from sinsekvo.openspec.compat import Compatibility, format_tested_releases
from sinsekvo.openspec.workflows import discover_workflows

GitignoreOutcome = Literal["created", "updated", "unchanged"]

NEXT_STEPS = ("sinsekvo doctor",)
_GITIGNORE_EQUIVALENTS = frozenset(
    {
        RUNTIME_GITIGNORE_ENTRY,
        RUNTIME_GITIGNORE_ENTRY.rstrip("/"),
        "/" + RUNTIME_GITIGNORE_ENTRY,
        "/" + RUNTIME_GITIGNORE_ENTRY.rstrip("/"),
    }
)


@dataclass(frozen=True)
class InitResult:
    """What initialization found and did."""

    root: Path
    config_path: str
    created: tuple[str, ...]
    existing: tuple[str, ...]
    gitignore: GitignoreOutcome
    openspec_version: str
    openspec_compatibility: str
    warnings: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "configPath": self.config_path,
            "created": list(self.created),
            "existing": list(self.existing),
            "gitignore": self.gitignore,
            "openspec": {
                "version": self.openspec_version,
                "compatibility": self.openspec_compatibility,
            },
            "warnings": list(self.warnings),
            "nextSteps": list(NEXT_STEPS),
        }

    def to_text(self) -> list[str]:
        lines = [f"Sinsekvo initialized in {self.root}"]
        lines.extend(f"  created   {path}" for path in self.created)
        lines.extend(f"  existing  {path}" for path in self.existing)
        lines.append(f"  .gitignore {self.gitignore} ({RUNTIME_GITIGNORE_ENTRY})")
        lines.append(f"Configuration: {self.config_path}")
        lines.append(f"OpenSpec {self.openspec_version} ({self.openspec_compatibility})")
        lines.append("Next steps:")
        lines.extend(f"  {step}" for step in NEXT_STEPS)
        return lines


def ensure_gitignore_entry(path: Path) -> GitignoreOutcome:
    """Make ``path`` ignore the runtime directory, adding the entry at most once.

    Existing content is preserved byte for byte, including its line endings.
    """
    if not path.exists():
        atomic_write_bytes(path, (RUNTIME_GITIGNORE_ENTRY + "\n").encode("utf-8"))
        return "created"
    data = path.read_bytes()
    lines = data.decode("utf-8", errors="surrogateescape").splitlines()
    if any(line.strip() in _GITIGNORE_EQUIVALENTS for line in lines):
        return "unchanged"
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    separator = b"" if not data or data.endswith(b"\n") else newline
    atomic_write_bytes(path, data + separator + RUNTIME_GITIGNORE_ENTRY.encode("utf-8") + newline)
    return "updated"


def _occupied(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _check_conflicts(layout: ProjectLayout) -> LoadedConfig:
    """Reject anything that initialization would have to overwrite or escape through."""
    for directory in layout.directories():
        if not _occupied(directory):
            continue
        assert_contained(layout.root, directory)
        if not directory.is_dir():
            raise IncompatibleEnvironmentError(
                f"{layout.relative(directory)} exists but is not a directory",
                code="init.path_conflict",
                remediation=f"move or remove {layout.relative(directory)}, then run init again",
            )
    for file in (layout.config_path, layout.gitignore_path):
        if not _occupied(file):
            continue
        assert_contained(layout.root, file)
        if not file.is_file():
            raise IncompatibleEnvironmentError(
                f"{layout.relative(file)} exists but is not a regular file",
                code="init.path_conflict",
                remediation=f"move or remove {layout.relative(file)}, then run init again",
            )
    if layout.config_path.is_file():
        return load_config(layout.config_path, root=layout.root)
    return default_config()


def _check_openspec(
    layout: ProjectLayout, loaded: LoadedConfig, home: Path
) -> tuple[str, Compatibility, tuple[str, ...]]:
    """Require a compatible, initialized, repository-local OpenSpec. Reads only."""
    adapter = OpenSpecAdapter.from_config(layout.root, loaded.config)
    adapter.resolve_executable()
    version, compatibility = adapter.require_supported_version()
    if not adapter.openspec_dir.is_dir():
        raise IncompatibleEnvironmentError(
            f"OpenSpec is not initialized: {layout.relative(adapter.openspec_dir)}/ does not exist",
            code="openspec.not_initialized",
            remediation=INIT_REMEDIATION,
        )
    adapter.require_local_root(adapter.list_changes())
    adapter.require_schema()
    warnings = []
    if compatibility is Compatibility.UNTESTED:
        warnings.append(
            f"OpenSpec {version} has not been tested with this Sinsekvo release "
            f"(tested: {format_tested_releases()})"
        )
    missing = discover_workflows(loaded.config.agent.provider, layout.root, home).missing_required
    if missing:
        warnings.append(
            "required OpenSpec workflow skills are not installed: "
            + ", ".join(missing)
            + "; run `sinsekvo doctor` for details"
        )
    return str(version), compatibility, tuple(warnings)


def initialize(start: Path, home: Path) -> InitResult:
    """Prepare the repository that contains ``start`` for Sinsekvo."""
    layout = ProjectLayout(find_repository_root(start))
    loaded = _check_conflicts(layout)
    version, compatibility, warnings = _check_openspec(layout, loaded, home)

    created: list[str] = []
    existing: list[str] = []
    for directory in layout.directories():
        label = layout.relative(directory) + "/"
        if directory.is_dir():
            existing.append(label)
        else:
            directory.mkdir()
            created.append(label)
    config_label = layout.relative(layout.config_path)
    if layout.config_path.is_file():
        existing.append(config_label)
    else:
        atomic_write_bytes(layout.config_path, default_config_bytes())
        created.append(config_label)
    gitignore = ensure_gitignore_entry(layout.gitignore_path)

    return InitResult(
        root=layout.root,
        config_path=config_label,
        created=tuple(created),
        existing=tuple(existing),
        gitignore=gitignore,
        openspec_version=version,
        openspec_compatibility=compatibility.value,
        warnings=warnings,
    )

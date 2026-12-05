"""``sinsekvo init``: project layout, configuration, .gitignore and the managed assets.

Nothing is created until every conflict check, the OpenSpec precondition and
the comparison of the managed assets have passed: a conflict stops ``init``
before it changes anything. On an initialized repository ``init`` synchronizes
the managed assets like ``update``, and may change the selection of adapters.
OpenSpec itself is only read, never installed or reconfigured.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sinsekvo.agents.adapters import DEFAULT_ADAPTERS, RestartAdvice, parse_tools
from sinsekvo.config import LoadedConfig, default_config, default_config_bytes, load_config
from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.clock import utc_now
from sinsekvo.core.paths import (
    RUNTIME_GITIGNORE_ENTRY,
    ProjectLayout,
    assert_contained,
    find_repository_root,
)
from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.installer import bundle as asset_bundle
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.legacy import require_no_legacy_verify
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.installer.sync import (
    AssetConflictError,
    SyncItem,
    SyncPlan,
    apply_plan,
    plan_sync,
    session_restart,
)
from sinsekvo.openspec.adapter import INIT_REMEDIATION, OpenSpecAdapter
from sinsekvo.openspec.compat import Compatibility, format_tested_releases
from sinsekvo.openspec.workflows import discover_workflows
from sinsekvo.persistence.lock import acquire_or_take_over, release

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


def asset_json(item: SyncItem) -> dict[str, Any]:
    """One managed file as ``init`` reports it; ``action`` is null for an unchanged file."""
    return {
        "action": item.action,
        "adapter": item.adapter,
        "kind": item.kind,
        "name": item.name,
        "version": item.bundled_version or item.installed_version,
        "path": item.path,
        "state": item.state,
    }


def asset_line(item: SyncItem) -> str:
    action = item.action or "unchanged"
    version = item.bundled_version or item.installed_version
    return f"  {action:<9} {item.adapter} {item.kind} {item.name} {version}: {item.path}"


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
    adapters: tuple[str, ...]
    manifest_path: str
    assets: tuple[SyncItem, ...]
    session_restart: tuple[RestartAdvice, ...]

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
            "adapters": list(self.adapters),
            "manifestPath": self.manifest_path,
            "assets": [asset_json(item) for item in self.assets],
            "sessionRestart": [advice.to_json() for advice in self.session_restart],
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
        lines.append("Adapters: " + ", ".join(self.adapters))
        lines.append(f"Managed assets ({self.manifest_path}):")
        lines.extend(asset_line(item) for item in self.assets)
        lines.append("Session restart:")
        lines.extend(
            f"  {advice.adapter}: {advice.restart} - {advice.message}"
            for advice in self.session_restart
        )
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


def _plan_assets(
    layout: ProjectLayout,
    bundle: Bundle,
    loaded: LoadedConfig,
    tools: tuple[str, ...] | None,
) -> SyncPlan:
    """The comparison for the selected adapters; any conflict stops ``init`` here."""
    stored = load_manifest(layout)
    if tools is not None:
        adapters = tools
    elif stored is not None:
        adapters = tuple(stored.manifest.adapters)
    else:
        adapters = DEFAULT_ADAPTERS
    plan = plan_sync(layout.root, bundle, loaded, adapters, stored)
    if plan.conflicts:
        raise AssetConflictError(plan.conflicts, applied=False)
    return plan


def _install(
    layout: ProjectLayout,
    bundle: Bundle,
    loaded: LoadedConfig,
    tools: tuple[str, ...] | None,
    at: datetime,
) -> SyncPlan:
    """Apply the comparison under the command lock; take no lock when nothing would change."""
    plan = _plan_assets(layout, bundle, loaded, tools)
    if not plan.has_action:
        return plan
    acquired = acquire_or_take_over(layout, kind="command", plan_id=None, command="init", at=at)
    try:
        plan = _plan_assets(layout, bundle, loaded, tools)
        apply_plan(layout, plan)
    finally:
        release(layout, acquired.record)
    return plan


def initialize(
    start: Path,
    home: Path,
    tools: str | None = None,
    *,
    at: datetime | None = None,
    bundle: Bundle | None = None,
) -> InitResult:
    """Prepare the repository that contains ``start`` for Sinsekvo and install its assets."""
    layout = ProjectLayout(find_repository_root(start))
    selected = None if tools is None else parse_tools(tools)
    loaded = _check_conflicts(layout)
    require_no_legacy_verify(loaded)
    version, compatibility, warnings = _check_openspec(layout, loaded, home)
    assets = bundle if bundle is not None else asset_bundle.packaged_bundle()
    _plan_assets(layout, assets, loaded, selected)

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
    plan = _install(layout, assets, loaded, selected, at or utc_now())
    blockers = tuple(f"{blocker.message}; {blocker.remediation}" for blocker in plan.blockers)

    return InitResult(
        root=layout.root,
        config_path=config_label,
        created=tuple(created),
        existing=tuple(existing),
        gitignore=gitignore,
        openspec_version=version,
        openspec_compatibility=compatibility.value,
        warnings=(*warnings, *blockers),
        adapters=plan.adapters,
        manifest_path=layout.relative(layout.installation_manifest_path),
        assets=plan.items,
        session_restart=session_restart(plan),
    )

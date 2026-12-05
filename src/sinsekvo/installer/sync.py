"""The comparison of bundle, configuration, manifest and repository, and its application.

:func:`plan_sync` is the only place that decides the state of a managed file;
``init``, ``update``, ``update --check``, ``doctor`` and the preflight of
``run start`` all use it, so they cannot disagree about whether an
installation is synchronized. It reads and never writes. :func:`apply_plan`
is the only code that writes or deletes a managed file. It writes files
before the manifest, so an interruption leaves files that already have the
expected content, which the next run records instead of reporting them.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from sinsekvo.agents.adapters import ADAPTERS, CODEX, RestartAdvice
from sinsekvo.agents.router import (
    CODEX_MODELS_MISSING,
    adapter_routes,
    codex_models_missing,
    codex_unmapped_stages,
)
from sinsekvo.config import LoadedConfig
from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout, resolve_within
from sinsekvo.errors import BlockedError
from sinsekvo.installer.bundle import AssetKind, Bundle
from sinsekvo.installer.manifest import (
    Manifest,
    ManifestEntry,
    StoredManifest,
    build_manifest,
    serialize_manifest,
)

SyncState = Literal[
    "current", "missing", "outdated", "stale", "unrecorded", "obsolete", "modified", "foreign"
]
SyncAction = Literal["install", "replace", "render", "record", "remove", "forget"]

CONFLICT_STATES: frozenset[SyncState] = frozenset({"modified", "foreign"})
WRITING_ACTIONS: frozenset[SyncAction] = frozenset({"install", "replace", "render"})
CHANGING_ACTIONS: frozenset[SyncAction] = WRITING_ACTIONS | {"remove"}
ASSET_CONFLICT = "assets.conflict"


@dataclass(frozen=True)
class SyncItem:
    """The state of one managed file and what synchronizing it takes."""

    adapter: str
    kind: AssetKind
    name: str
    path: str
    state: SyncState
    action: SyncAction | None
    installed_version: str | None
    bundled_version: str | None
    message: str | None = None
    remediation: str | None = None

    @property
    def conflict(self) -> bool:
        return self.state in CONFLICT_STATES

    def to_json(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter,
            "kind": self.kind,
            "name": self.name,
            "path": self.path,
            "state": self.state,
            "action": self.action,
            "installedVersion": self.installed_version,
            "bundledVersion": self.bundled_version,
        }


@dataclass(frozen=True)
class SyncBlocker:
    """Something that keeps the installation from being synchronized, other than a file."""

    code: str
    message: str
    remediation: str | None

    def to_json(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "remediation": self.remediation}


@dataclass(frozen=True)
class SyncPlan:
    """The comparison result and the manifest that applying its safe actions produces."""

    adapters: tuple[str, ...]
    items: tuple[SyncItem, ...]
    blockers: tuple[SyncBlocker, ...]
    manifest: Manifest
    manifest_data: bytes
    stored: StoredManifest | None
    contents: Mapping[str, bytes] = field(repr=False)

    @property
    def conflicts(self) -> tuple[SyncItem, ...]:
        return tuple(item for item in self.items if item.conflict)

    @property
    def actions(self) -> tuple[SyncItem, ...]:
        return tuple(item for item in self.items if item.action is not None)

    @property
    def manifest_changed(self) -> bool:
        return self.stored is None or self.stored.data != self.manifest_data

    @property
    def has_action(self) -> bool:
        return bool(self.actions) or self.manifest_changed

    @property
    def synchronized(self) -> bool:
        return not (self.has_action or self.conflicts or self.blockers)

    def changed_kinds(self, adapter: str) -> set[AssetKind]:
        """The kinds of ``adapter``'s files whose content applying the plan changes."""
        return {
            item.kind
            for item in self.items
            if item.adapter == adapter and item.action in CHANGING_ACTIONS
        }


class AssetConflictError(BlockedError):
    """Managed files that Sinsekvo must not overwrite or remove; each one is reported."""

    default_code = ASSET_CONFLICT

    def __init__(self, conflicts: tuple[SyncItem, ...], *, applied: bool) -> None:
        outcome = (
            "every other file was synchronized" if applied else "nothing was created or changed"
        )
        super().__init__(
            f"{len(conflicts)} managed file(s) are in conflict and were left untouched ("
            + outcome
            + "): "
            + "; ".join(item.message or item.path for item in conflicts),
            remediation=(
                "resolve each conflict as reported (restore the file, or remove it), then run "
                "`sinsekvo update` again"
            ),
        )
        self.conflicts = conflicts


def session_restart(plan: SyncPlan) -> tuple[RestartAdvice, ...]:
    """The restart advice of every adapter the plan selects or changes files of."""
    names = sorted({*plan.adapters, *(item.adapter for item in plan.actions)})
    return tuple(ADAPTERS[name].restart_advice(plan.changed_kinds(name)) for name in names)


@dataclass(frozen=True)
class _Desired:
    adapter: str
    kind: AssetKind
    name: str
    version: str
    path: str
    content: bytes

    @property
    def digest(self) -> str:
        return sha256_digest(self.content)


@dataclass(frozen=True)
class _Observed:
    """What the repository holds at a managed path."""

    kind: Literal["absent", "file", "link", "other", "blocked"]
    digest: str | None = None


def _desired(
    bundle: Bundle, loaded: LoadedConfig, adapter_name: str
) -> tuple[list[_Desired], bool]:
    """The files ``adapter_name`` requires, and whether its definitions are withheld."""
    adapter = ADAPTERS[adapter_name]
    files = [
        _Desired(
            adapter_name,
            "skill",
            skill.name,
            skill.version,
            adapter.skill_path(skill.name, f),
            data,
        )
        for skill in bundle.skills
        for f, data in skill.files
    ]
    for command in bundle.commands:
        path = adapter.command_path(command.workflow)
        if path is not None:
            files.append(
                _Desired(
                    adapter_name,
                    "command",
                    command.workflow,
                    command.version,
                    path,
                    command.content,
                )
            )
    if adapter_name == CODEX and codex_unmapped_stages(loaded):
        return files, True
    routes = adapter_routes(loaded, adapter_name)
    files.extend(
        _Desired(
            adapter_name,
            "agent",
            template.name,
            template.version,
            adapter.agent_path(template.name),
            adapter.render_agent(template, routes[template.stage]),
        )
        for template in bundle.agents
    )
    return files, False


def _ancestors(relative: str) -> Iterator[str]:
    parts = PurePosixPath(relative).parts
    for length in range(1, len(parts)):
        yield "/".join(parts[:length])


def _observe(root: Path, relative: str) -> _Observed:
    """Inspect ``relative`` without following a link at the path itself.

    A directory on the way that leads outside the repository fails with
    ``path.escapes_root``; a directory on the way that is a file blocks the path.
    """
    for ancestor in _ancestors(relative):
        directory = resolve_within(root, ancestor)
        if directory.exists() and not directory.is_dir():
            return _Observed("blocked")
    path = resolve_within(root, str(PurePosixPath(relative).parent)) / PurePosixPath(relative).name
    if path.is_symlink():
        return _Observed("link")
    if not path.exists():
        return _Observed("absent")
    if not path.is_file():
        return _Observed("other")
    return _Observed("file", sha256_digest(path.read_bytes()))


def _foreign_reason(path: str, observed: _Observed) -> str:
    return {
        "link": f"{path} is a symbolic link",
        "other": f"{path} is not a regular file",
        "blocked": f"a directory on the way to {path} is a file",
    }.get(observed.kind, f"{path} exists and is not a file Sinsekvo installed")


def _foreign(
    identity: _Desired | ManifestEntry,
    desired: _Desired | None,
    entry: ManifestEntry | None,
    observed: _Observed,
) -> SyncItem:
    path = identity.path
    return SyncItem(
        adapter=identity.adapter,
        kind=identity.kind,
        name=identity.name,
        path=path,
        state="foreign",
        action=None,
        installed_version=None if entry is None else entry.version,
        bundled_version=None if desired is None else desired.version,
        message=_foreign_reason(path, observed) + "; Sinsekvo does not overwrite it",
        remediation=f"move {path} away or remove it, then run `sinsekvo update` "
        "(`sinsekvo init` in a repository without an installation) to install the bundled version",
    )


def _classify_required(
    desired: _Desired, entry: ManifestEntry | None, observed: _Observed
) -> SyncItem:
    def item(
        state: SyncState,
        action: SyncAction | None,
        message: str | None = None,
        remediation: str | None = None,
    ) -> SyncItem:
        return SyncItem(
            adapter=desired.adapter,
            kind=desired.kind,
            name=desired.name,
            path=desired.path,
            state=state,
            action=action,
            installed_version=None if entry is None else entry.version,
            bundled_version=desired.version,
            message=message,
            remediation=remediation,
        )

    if observed.kind in ("link", "other", "blocked"):
        return _foreign(desired, desired, entry, observed)
    if observed.kind == "absent":
        return item("missing", "install")
    expected = desired.digest
    if observed.digest == expected:
        unchanged = entry is not None and (
            entry.digest,
            entry.version,
            entry.adapter,
            entry.kind,
            entry.name,
        ) == (
            expected,
            desired.version,
            desired.adapter,
            desired.kind,
            desired.name,
        )
        return item("current", None) if unchanged else item("unrecorded", "record")
    if entry is not None and observed.digest == entry.digest:
        return item("stale", "render") if desired.kind == "agent" else item("outdated", "replace")
    if entry is not None:
        return item(
            "modified",
            None,
            f"{desired.path} was changed locally: it matches neither the installed nor the "
            "bundled version, and Sinsekvo does not overwrite it",
            f"restore {desired.path}, or remove it and run `sinsekvo update` to install the "
            "bundled version",
        )
    return _foreign(desired, desired, entry, observed)


def _classify_recorded(entry: ManifestEntry, observed: _Observed) -> SyncItem:
    def item(
        state: SyncState,
        action: SyncAction | None,
        message: str | None = None,
        remediation: str | None = None,
    ) -> SyncItem:
        return SyncItem(
            adapter=entry.adapter,
            kind=entry.kind,
            name=entry.name,
            path=entry.path,
            state=state,
            action=action,
            installed_version=entry.version,
            bundled_version=None,
            message=message,
            remediation=remediation,
        )

    if observed.kind in ("link", "other", "blocked"):
        return _foreign(entry, None, entry, observed)
    if observed.kind == "absent":
        return item("obsolete", "forget")
    if observed.digest == entry.digest:
        return item("obsolete", "remove")
    return item(
        "modified",
        None,
        f"{entry.path} is no longer part of the installation but was changed locally, so "
        "Sinsekvo does not remove it",
        f"restore {entry.path}, or remove it yourself, then run `sinsekvo update` again",
    )


def _entry(desired: _Desired) -> ManifestEntry:
    return ManifestEntry(
        adapter=desired.adapter,
        kind=desired.kind,
        name=desired.name,
        version=desired.version,
        path=desired.path,
        digest=desired.digest,
    )


def plan_sync(
    root: Path,
    bundle: Bundle,
    loaded: LoadedConfig,
    adapters: Sequence[str],
    stored: StoredManifest | None,
) -> SyncPlan:
    """Compare the bundle and configuration with the manifest and the repository.

    Nothing is written. Codex definitions are withheld while a stage has no
    usable mapping; the recorded ones are then kept as they are and the plan
    carries the blocker ``routing.codex_models_missing``.
    """
    selected = tuple(sorted(set(adapters)))
    recorded = {} if stored is None else {entry.path: entry for entry in stored.manifest.assets}
    desired: list[_Desired] = []
    blockers: list[SyncBlocker] = []
    withheld: set[str] = set()
    for adapter_name in selected:
        files, blocked = _desired(bundle, loaded, adapter_name)
        desired.extend(files)
        if blocked:
            withheld.add(adapter_name)
            error = codex_models_missing(codex_unmapped_stages(loaded))
            blockers.append(SyncBlocker(CODEX_MODELS_MISSING, error.message, error.remediation))

    items: list[SyncItem] = []
    entries: list[ManifestEntry] = []
    contents: dict[str, bytes] = {}
    for wanted in desired:
        entry = recorded.get(wanted.path)
        result = _classify_required(wanted, entry, _observe(root, wanted.path))
        items.append(result)
        if result.action in WRITING_ACTIONS:
            contents[wanted.path] = wanted.content
        if result.state == "current" and entry is not None:
            entries.append(entry)
        elif result.action is not None:
            entries.append(_entry(wanted))
        elif entry is not None:
            entries.append(entry)
    wanted_paths = {wanted.path for wanted in desired}
    for path, entry in sorted(recorded.items()):
        if path in wanted_paths:
            continue
        if entry.adapter in withheld and entry.kind == "agent":
            entries.append(entry)
            continue
        result = _classify_recorded(entry, _observe(root, path))
        items.append(result)
        if result.conflict:
            entries.append(entry)

    manifest = build_manifest(
        package_version=bundle.package_version,
        config_digest=loaded.digest,
        adapters=selected,
        assets=entries,
    )
    return SyncPlan(
        adapters=selected,
        items=tuple(items),
        blockers=tuple(blockers),
        manifest=manifest,
        manifest_data=serialize_manifest(manifest),
        stored=stored,
        contents=contents,
    )


def _remove_empty_parents(root: Path, item: SyncItem) -> None:
    managed = PurePosixPath(ADAPTERS[item.adapter].directories[item.kind])
    current = PurePosixPath(item.path).parent
    while current != managed and managed in current.parents:
        directory = resolve_within(root, str(current))
        if not directory.is_dir() or any(directory.iterdir()):
            return
        directory.rmdir()
        current = current.parent


def apply_plan(layout: ProjectLayout, plan: SyncPlan) -> None:
    """Perform the safe actions of ``plan``, then write the manifest if its bytes changed.

    Conflicts are left alone. Files are written atomically, only to paths
    inside the repository, and removed only when the plan proved them
    unchanged since they were recorded.
    """
    root = layout.root
    for item in plan.actions:
        if item.action in WRITING_ACTIONS:
            target = resolve_within(root, item.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, plan.contents[item.path])
        elif item.action == "remove":
            resolve_within(root, item.path).unlink(missing_ok=True)
            _remove_empty_parents(root, item)
    if plan.manifest_changed:
        atomic_write_bytes(layout.installation_manifest_path, plan.manifest_data)

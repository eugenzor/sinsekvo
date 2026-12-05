"""``sinsekvo update``: synchronize the managed assets with the installed package.

The adapters come from the manifest. The configuration is validated and
never rewritten, except by the legacy migration the user asks for. Every
safe action is performed even when other files are in conflict; conflicts
are reported and left untouched. The bundle of the installed package is the
only source: nothing is fetched and no program is started. ``--check``
performs the same comparison, writes nothing and takes no lock.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sinsekvo.agents.adapters import RestartAdvice
from sinsekvo.config import LoadedConfig, load_config
from sinsekvo.core.paths import ProjectLayout, find_repository_root
from sinsekvo.errors import ExitCode, IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.installer import bundle as asset_bundle
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.legacy import (
    MIGRATE_OPTION,
    LegacyPlan,
    Migration,
    legacy_plans,
    migrate_verify_override,
    require_no_legacy_verify,
)
from sinsekvo.installer.manifest import require_manifest
from sinsekvo.installer.sync import (
    ASSET_CONFLICT,
    SyncPlan,
    apply_plan,
    plan_sync,
    session_restart,
)
from sinsekvo.persistence.lock import (
    acquire_or_take_over,
    classify_owner,
    conflict_error,
    read_lock,
    release,
)
from sinsekvo.persistence.runtime import NOT_INITIALIZED, require_runtime_directory

NOT_SYNCHRONIZED = "assets.not_synchronized"


@dataclass(frozen=True)
class UpdateResult:
    """What ``update`` found and did, and the outcome that decides its exit code."""

    check: bool
    plan: SyncPlan
    synchronized: bool
    config_digest: str
    legacy: tuple[LegacyPlan, ...]
    defaulted: tuple[str, ...]
    migrated: Migration | None
    session_restart: tuple[RestartAdvice, ...]

    @property
    def installed_package_version(self) -> str | None:
        stored = self.plan.stored
        return None if stored is None else stored.manifest.package_version

    @property
    def failure(self) -> tuple[str, str] | None:
        """The code and message of a non-zero exit, or ``None`` for success."""
        if self.plan.conflicts:
            paths = ", ".join(item.path for item in self.plan.conflicts)
            return ASSET_CONFLICT, f"managed files are in conflict and were left untouched: {paths}"
        if self.plan.blockers:
            blocker = self.plan.blockers[0]
            return blocker.code, blocker.message
        if not self.synchronized:
            return NOT_SYNCHRONIZED, (
                "the managed assets are not synchronized with the installed package and the "
                "configuration; run `sinsekvo update`"
            )
        return None

    @property
    def exit_code(self) -> ExitCode:
        return ExitCode.SUCCESS if self.failure is None else ExitCode.BLOCKED

    def _actions(self) -> list[dict[str, Any]]:
        actions = [
            {
                "action": item.action,
                "adapter": item.adapter,
                "kind": item.kind,
                "name": item.name,
                "path": item.path,
                "fromVersion": item.installed_version,
                "toVersion": item.bundled_version,
            }
            for item in self.plan.actions
        ]
        if self.plan.manifest_changed:
            actions.append(
                {
                    "action": "manifest",
                    "adapter": None,
                    "kind": None,
                    "name": None,
                    "path": "sinsekvo/.installation.json",
                    "fromVersion": self.installed_package_version,
                    "toVersion": self.plan.manifest.package_version,
                }
            )
        return actions

    def to_json(self) -> dict[str, Any]:
        failure = self.failure
        return {
            "check": self.check,
            "synchronized": self.synchronized,
            "code": None if failure is None else failure[0],
            "adapters": list(self.plan.adapters),
            "packageVersion": self.plan.manifest.package_version,
            "installedPackageVersion": self.installed_package_version,
            "configDigest": self.config_digest,
            "actions": self._actions(),
            "conflicts": [
                {
                    "path": item.path,
                    "state": item.state,
                    "message": item.message,
                    "remediation": item.remediation,
                }
                for item in self.plan.conflicts
            ],
            "blockers": [blocker.to_json() for blocker in self.plan.blockers],
            "legacyPlans": [plan.to_json() for plan in self.legacy],
            "defaultedSettings": list(self.defaulted),
            "migrated": None if self.migrated is None else self.migrated.to_json(),
            "sessionRestart": [advice.to_json() for advice in self.session_restart],
        }

    def to_text(self) -> list[str]:
        verb = "would" if self.check else "did"
        lines = [
            f"Sinsekvo update{' --check' if self.check else ''}: adapters "
            + ", ".join(self.plan.adapters)
            + f"; package {self.installed_package_version} -> "
            f"{self.plan.manifest.package_version}"
        ]
        actions = self._actions()
        if actions:
            lines.append(f"Actions ({verb} perform):")
            lines.extend(
                f"  {action['action']:<8} {action['path']}"
                + (
                    f" ({action['fromVersion']} -> {action['toVersion']})"
                    if action["fromVersion"] != action["toVersion"]
                    else ""
                )
                for action in actions
            )
        else:
            lines.append("No action needed")
        for item in self.plan.conflicts:
            lines.append(f"  conflict {item.path}: {item.message}")
            lines.append(f"           fix: {item.remediation}")
        for blocker in self.plan.blockers:
            lines.append(f"  blocked  [{blocker.code}] {blocker.message}")
            if blocker.remediation is not None:
                lines.append(f"           fix: {blocker.remediation}")
        if self.migrated is not None:
            lines.append(
                "Migrated openspec.models.verify to verification "
                f"({self.migrated.moved}); YAML comments of config.yaml were not kept"
            )
        if self.defaulted:
            lines.append(
                "Settings resolved from the bundled defaults: " + ", ".join(self.defaulted)
            )
        lines.extend(f"Legacy plan: {plan.message()}" for plan in self.legacy)
        lines.extend(
            f"Session restart ({advice.adapter}): {advice.restart} - {advice.message}"
            for advice in self.session_restart
        )
        lines.append(f"Synchronized: {'yes' if self.synchronized else 'no'}")
        return lines


def _load(layout: ProjectLayout) -> LoadedConfig:
    require_runtime_directory(layout)
    if not layout.config_path.is_file():
        raise IncompatibleEnvironmentError(
            f"{layout.relative(layout.config_path)} does not exist; Sinsekvo is not initialized "
            "here",
            code=NOT_INITIALIZED,
            remediation="run `sinsekvo init` in the repository root",
        )
    return load_config(layout.config_path, root=layout.root)


def _refuse_active_holder(layout: ProjectLayout, take_over_lock: str | None) -> None:
    """Refuse a no-op update during active execution without writing anything.

    An update that changes nothing takes no lock, so it reads the lock and
    judges its owner like an acquisition would: a live owner, or an ambiguous
    one that ``--take-over-lock`` does not name, refuses the update.
    """
    state = read_lock(layout)
    if not state.present:
        return
    ownership = classify_owner(layout, state)
    record = state.record
    confirmed = record is not None and take_over_lock == record.lock_id
    if ownership.verdict == "live" or (ownership.verdict == "ambiguous" and not confirmed):
        raise conflict_error(layout, state, ownership)


def update(
    start: Path,
    *,
    check: bool,
    migrate_legacy_verify: bool,
    take_over_lock: str | None,
    at: datetime,
    bundle: Bundle | None = None,
) -> UpdateResult:
    """Synchronize the managed assets, or with ``check`` only compare them."""
    if check and migrate_legacy_verify:
        raise InvalidInputError(
            f"--check changes nothing, so it cannot be combined with {MIGRATE_OPTION}",
            code="update.invalid_options",
        )
    layout = ProjectLayout(find_repository_root(start))
    loaded = _load(layout)
    if not migrate_legacy_verify:
        require_no_legacy_verify(loaded)
    stored = require_manifest(layout)
    adapters = tuple(stored.manifest.adapters)
    assets = bundle if bundle is not None else asset_bundle.packaged_bundle()
    migrated = None
    plan = plan_sync(layout.root, assets, loaded, adapters, stored)
    synchronized = plan.synchronized
    if not check and not plan.has_action and not migrate_legacy_verify:
        _refuse_active_holder(layout, take_over_lock)
    if not check and (plan.has_action or migrate_legacy_verify):
        # The lock is held only while files change; a no-op update writes nothing at all.
        acquired = acquire_or_take_over(
            layout,
            kind="command",
            plan_id=None,
            command="update",
            at=at,
            take_over_lock=take_over_lock,
        )
        try:
            if migrate_legacy_verify:
                migrated = migrate_verify_override(layout)
                loaded = load_config(layout.config_path, root=layout.root)
            plan = plan_sync(layout.root, assets, loaded, adapters, require_manifest(layout))
            apply_plan(layout, plan)
            after = plan_sync(layout.root, assets, loaded, adapters, require_manifest(layout))
            synchronized = after.synchronized
        finally:
            release(layout, acquired.record)
    return UpdateResult(
        check=check,
        plan=plan,
        synchronized=synchronized,
        config_digest=loaded.digest,
        legacy=legacy_plans(layout),
        defaulted=loaded.defaulted,
        migrated=migrated,
        session_restart=session_restart(plan),
    )

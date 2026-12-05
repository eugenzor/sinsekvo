"""Legacy findings of ``init`` and ``update``: the verify override and old plan formats.

A legacy ``openspec.models.verify`` entry is never applied. Definitions are
not rendered from a configuration that holds one, and it is moved to
``verification`` only when the user asks for it with
``--migrate-legacy-verify``. Legacy plans are only reported; nothing here
writes a plan.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from sinsekvo.config import LEGACY_VERIFY_KEY, VERIFY_STAGE, LoadedConfig, resolve_config
from sinsekvo.core.atomic import atomic_write_bytes
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import BlockedError, InvalidInputError
from sinsekvo.plans.directory import PLAN_FILE, companion_problem, has_json_plan, is_present
from sinsekvo.plans.models import parse_plan
from sinsekvo.plans.service import LegacyFormat

LEGACY_VERIFY = "config.legacy_verify"
LEGACY_VERIFY_CONFLICT = "config.legacy_verify_conflict"
MIGRATE_OPTION = "--migrate-legacy-verify"
MIGRATED_KEYS = ("model", "effort")


def require_no_legacy_verify(loaded: LoadedConfig) -> None:
    """Refuse a configuration whose verification intent is ambiguous."""
    if not any(finding.key == LEGACY_VERIFY_KEY for finding in loaded.legacy_findings):
        return
    raise BlockedError(
        f"the configuration holds the legacy setting `{LEGACY_VERIFY_KEY}`, which is not "
        "applied; no definition is rendered while it is present",
        code=LEGACY_VERIFY,
        remediation=(
            f"run `sinsekvo update {MIGRATE_OPTION}` to move its model and effort to "
            f"`verification`, or move them by hand and delete `{LEGACY_VERIFY_KEY}`"
        ),
    )


@dataclass(frozen=True)
class Migration:
    """What ``--migrate-legacy-verify`` moved to ``verification``."""

    moved: dict[str, str]

    def to_json(self) -> dict[str, Any]:
        return {"from": LEGACY_VERIFY_KEY, "to": "verification", "values": dict(self.moved)}


def _mapping(value: Any, key: str, path: Path) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidInputError(f"`{key}` in {path} is not a mapping", code="config.invalid")
    return value


def migrate_verify_override(layout: ProjectLayout) -> Migration | None:
    """Move ``openspec.models.verify`` to ``verification``; ``None`` if there is none.

    A different explicit value in ``verification`` stops the migration with
    ``config.legacy_verify_conflict``. The result is validated before the file
    is rewritten. Values and key order are kept; YAML comments are not.
    """
    path = layout.config_path
    data = _mapping(yaml.safe_load(path.read_text(encoding="utf-8")), "<root>", path)
    models = _mapping(data.get("openspec", {}), "openspec", path).get("models", {})
    models = _mapping(models, "openspec.models", path)
    if VERIFY_STAGE not in models:
        return None
    legacy = _mapping(models[VERIFY_STAGE], LEGACY_VERIFY_KEY, path)
    unknown = sorted(set(legacy) - set(MIGRATED_KEYS))
    if unknown:
        raise InvalidInputError(
            f"`{LEGACY_VERIFY_KEY}` holds keys that cannot be migrated: {', '.join(unknown)}",
            code="config.invalid",
            remediation=f"remove them from `{LEGACY_VERIFY_KEY}`, then migrate again",
        )
    verification = _mapping(data.setdefault("verification", {}), "verification", path)
    for key in MIGRATED_KEYS:
        if key in legacy and key in verification and verification[key] != legacy[key]:
            raise BlockedError(
                f"`{LEGACY_VERIFY_KEY}.{key}` is {legacy[key]!r} but `verification.{key}` is "
                f"explicitly {verification[key]!r}; the migration does not choose between them",
                code=LEGACY_VERIFY_CONFLICT,
                remediation=(
                    f"keep the value you want in `verification.{key}` and delete "
                    f"`{LEGACY_VERIFY_KEY}` by hand"
                ),
            )
    moved = {key: legacy[key] for key in MIGRATED_KEYS if key in legacy}
    verification.update(moved)
    del models[VERIFY_STAGE]
    resolve_config(data, source=str(path))
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
    atomic_write_bytes(path, text.encode("utf-8"))
    return Migration({key: str(value) for key, value in moved.items()})


@dataclass(frozen=True)
class LegacyPlan:
    """A plan in a format that needs an explicit conversion, review and approval."""

    plan_id: str
    format: LegacyFormat

    def to_json(self) -> dict[str, Any]:
        return {"planId": self.plan_id, "format": self.format}

    def message(self) -> str:
        return (
            f"plan `{self.plan_id}` uses the legacy format {self.format}; it needs an explicit "
            "conversion, review and new approval before it can run, and update does not rewrite it"
        )


def _plan_lacks_checkboxes(directory: Path, relative: str) -> bool:
    if not is_present(directory / PLAN_FILE) or companion_problem(directory, PLAN_FILE):
        return False
    try:
        data = (directory / PLAN_FILE).read_bytes()
    except OSError:
        return False
    return parse_plan(data, plan_id=None, path=relative).lacks_completion_markers


def legacy_plans(layout: ProjectLayout) -> tuple[LegacyPlan, ...]:
    """Every plan under ``sinsekvo/plans/`` in a legacy format. Reads only."""
    plans_dir = layout.plans_dir
    if not plans_dir.is_dir():
        return ()
    found = []
    for directory in sorted(entry for entry in plans_dir.iterdir() if entry.is_dir()):
        if not directory.resolve().is_relative_to(layout.root.resolve()):
            continue
        if has_json_plan(directory):
            found.append(LegacyPlan(directory.name, "json-plan"))
        elif _plan_lacks_checkboxes(directory, f"{layout.relative(directory)}/{PLAN_FILE}"):
            found.append(LegacyPlan(directory.name, "markdown-without-checkboxes"))
    return tuple(found)

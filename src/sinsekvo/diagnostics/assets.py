"""Checks of the managed assets, the stage capabilities, Codex mappings and host overrides.

Every difference from a synchronized installation is an error for both
purposes, so the preflight of ``run start`` refuses exactly what
``update --check`` reports: both use :func:`plan_sync`.
"""

from pathlib import Path
from typing import Any

from sinsekvo.agents.adapters import ADAPTERS, CODEX
from sinsekvo.agents.capabilities import stage_findings
from sinsekvo.agents.overrides import HostEnvironment, detect_overrides
from sinsekvo.agents.router import (
    CODEX_PROVIDER,
    codex_models_missing,
    codex_unmapped_stages,
    resolve_routes,
)
from sinsekvo.config import LoadedConfig
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.diagnostics.registry import DoctorContext, Finding
from sinsekvo.errors import SinsekvoError
from sinsekvo.installer import bundle as asset_bundle
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.installer.sync import SyncItem, SyncPlan, plan_sync

ROUTING_CAPABILITIES = "routing.capabilities"
ROUTING_CODEX = "routing.codex"
ASSETS_MANIFEST = "assets.manifest"
ASSETS_FILES = "assets.files"
ASSETS_DEFINITIONS = "assets.definitions"
ASSETS_CONFLICTS = "assets.conflicts"
HOST_OVERRIDES = "host.overrides"

UPDATE_REMEDIATION = "run `sinsekvo update`"
NOT_OBSERVABLE = "not-observable"


def initial_asset_facts() -> dict[str, Any]:
    return {
        "assets": {
            "manifest": None,
            "packageVersion": None,
            "installedPackageVersion": None,
            "configDigest": None,
            "adapters": [],
            "files": [],
        },
        "host": {
            "provider": None,
            "effectiveSettings": NOT_OBSERVABLE,
            "sources": [],
            "overrides": [],
        },
    }


def _root(context: DoctorContext) -> Path:
    if context.root is None:
        raise RuntimeError("the repository root check has not established a root")
    return context.root


def _loaded(context: DoctorContext) -> LoadedConfig:
    if context.loaded is None:
        raise RuntimeError("the configuration check has not established a configuration")
    return context.loaded


def _sync(context: DoctorContext) -> SyncPlan:
    if context.sync is None:
        raise RuntimeError("the manifest check has not compared the managed assets")
    return context.sync


def check_routing_capabilities(context: DoctorContext) -> list[Finding]:
    loaded = _loaded(context)
    provider = loaded.config.agent.provider
    return [
        Finding(ROUTING_CAPABILITIES, found.severity, found.message, found.remediation)
        for route in resolve_routes(loaded).values()
        for found in stage_findings(provider, route)
    ]


def check_routing_codex(context: DoctorContext) -> list[Finding]:
    loaded = _loaded(context)
    if loaded.config.agent.provider == CODEX_PROVIDER:
        return []  # routing.stages reports the same problem
    try:
        stored = load_manifest(ProjectLayout(_root(context)))
    except SinsekvoError:
        return []  # assets.manifest reports an invalid manifest
    if stored is None or CODEX not in stored.manifest.adapters:
        return []
    missing = codex_unmapped_stages(loaded)
    if not missing:
        return []
    error = codex_models_missing(missing)
    return [Finding(ROUTING_CODEX, "error", error.message, error.remediation)]


def _tools_for(adapters: list[str], provider: str) -> str:
    selected = {*adapters, provider}
    return ",".join(sorted(ADAPTERS[name].tool for name in selected))


def check_assets_manifest(context: DoctorContext) -> list[Finding]:
    layout = ProjectLayout(_root(context))
    loaded = _loaded(context)
    facts = context.facts["assets"]
    facts["manifest"] = layout.relative(layout.installation_manifest_path)
    bundle = context.bundle if context.bundle is not None else asset_bundle.packaged_bundle()
    facts["packageVersion"] = bundle.package_version
    stored = load_manifest(layout)
    if stored is None:
        return [
            Finding(
                ASSETS_MANIFEST,
                "error",
                f"{facts['manifest']} does not exist, so no Sinsekvo skill or agent definition "
                "is installed",
                "run `sinsekvo init`",
            )
        ]
    manifest = stored.manifest
    facts.update(
        installedPackageVersion=manifest.package_version,
        configDigest=manifest.config_digest,
        adapters=list(manifest.adapters),
    )
    context.sync = plan_sync(layout.root, bundle, loaded, manifest.adapters, stored)
    facts["files"] = [item.to_json() for item in context.sync.items]
    provider = loaded.config.agent.provider
    if provider in manifest.adapters:
        return []
    return [
        Finding(
            ASSETS_MANIFEST,
            "error",
            f"the configured provider `{provider}` has no installed adapter; the installation "
            "has " + (", ".join(manifest.adapters) or "none"),
            f"run `sinsekvo init --tools {_tools_for(manifest.adapters, provider)}`",
        )
    ]


def _item_message(item: SyncItem) -> str:
    what = f"{item.adapter} {item.kind} `{item.name}` at {item.path}"
    if item.state == "missing":
        return f"{what} is missing"
    if item.state == "outdated":
        return (
            f"{what} is outdated: installed version {item.installed_version}, bundled version "
            f"{item.bundled_version}"
        )
    if item.state == "stale":
        return f"{what} is stale: it was rendered from another configuration"
    if item.state == "obsolete":
        return f"{what} is no longer part of the bundle and is still recorded"
    return f"{what} is not recorded in the manifest"


def _file_findings(check: str, items: list[SyncItem]) -> list[Finding]:
    return [
        Finding(check, "error", _item_message(item), UPDATE_REMEDIATION)
        for item in items
        if item.action is not None
    ]


def check_assets_files(context: DoctorContext) -> list[Finding]:
    plan = _sync(context)
    findings = _file_findings(ASSETS_FILES, [i for i in plan.items if i.kind != "agent"])
    stored = plan.stored
    if stored is None:
        return findings
    recorded, wanted = stored.manifest, plan.manifest
    differences = [
        (label, old, new)
        for label, old, new in (
            ("package version", recorded.package_version, wanted.package_version),
            ("configuration digest", recorded.config_digest, wanted.config_digest),
            ("adapters", ", ".join(recorded.adapters), ", ".join(wanted.adapters)),
        )
        if old != new
    ]
    findings.extend(
        Finding(
            ASSETS_FILES,
            "error",
            f"the installation records the {label} {old}, but it is now {new}",
            UPDATE_REMEDIATION,
        )
        for label, old, new in differences
    )
    if plan.manifest_changed and not findings and not plan.actions and not plan.blockers:
        findings.append(
            Finding(
                ASSETS_FILES,
                "error",
                "the installation manifest does not match the managed files",
                UPDATE_REMEDIATION,
            )
        )
    return findings


def check_assets_definitions(context: DoctorContext) -> list[Finding]:
    plan = _sync(context)
    return _file_findings(ASSETS_DEFINITIONS, [i for i in plan.items if i.kind == "agent"])


def check_assets_conflicts(context: DoctorContext) -> list[Finding]:
    return [
        Finding(
            ASSETS_CONFLICTS,
            "error",
            item.message or f"{item.path} is in conflict",
            item.remediation,
        )
        for item in _sync(context).conflicts
    ]


def check_host_overrides(context: DoctorContext) -> list[Finding]:
    loaded = _loaded(context)
    provider = loaded.config.agent.provider
    facts = context.facts["host"]
    facts["provider"] = provider
    if provider == CODEX_PROVIDER:
        return [
            Finding(
                HOST_OVERRIDES,
                "info",
                "Codex model and effort overrides cannot be detected; the requested settings "
                "are not verified",
            )
        ]
    root = _root(context)
    host = context.host if context.host is not None else HostEnvironment.current(root, context.home)
    detection = detect_overrides(host, resolve_routes(loaded))
    facts["sources"] = [source.to_json() for source in detection.sources]
    facts["overrides"] = [override.to_json() for override in detection.overrides]
    findings = [
        Finding(
            HOST_OVERRIDES,
            "warning",
            f"{problem}; overrides in it cannot be detected",
            "correct the file so that Claude Code and Sinsekvo can read it",
        )
        for problem in detection.unreadable
    ]
    for override in detection.overrides:
        message = (
            f"{override.source.label} sets {override.setting}={override.value}: "
            f"{override.message} (stages: {', '.join(override.stages)})"
        )
        if override.conflict:
            findings.append(
                Finding(
                    HOST_OVERRIDES,
                    "error",
                    message,
                    f"remove {override.setting} from {override.source.label}, or configure the "
                    "stages to match it",
                )
            )
        else:
            findings.append(Finding(HOST_OVERRIDES, "info", message))
    return findings

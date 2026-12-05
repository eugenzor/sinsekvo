"""Observed versus requested execution settings of an attempt.

A value the caller does not report is recorded as the literal ``unknown``
and never counts as a mismatch. A reported model matches the requested
alias when it is the alias itself or a resolved identifier
``claude-<alias>-<suffix>``, because Claude Code resolves aliases to dated
identifiers.

A provenance snapshot is what a run starts under; a later run that finds a
different snapshot needs an explicit acknowledgement of its digest.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sinsekvo.agents.router import resolve_routes
from sinsekvo.config import LoadedConfig
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import SinsekvoError
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.persistence.state import Provenance, Route, RunRecord, StageName

UNKNOWN = "unknown"
PROVENANCE_MISMATCH = "provenance.mismatch"


def observed(value: str | None) -> str:
    """The value to record: the reported value, or ``unknown``."""
    return value if value else UNKNOWN


def model_matches(requested: str, reported: str) -> bool:
    if reported in (UNKNOWN, requested):
        return True
    return reported.startswith(f"claude-{requested}-")


def effort_matches(requested: str, reported: str) -> bool:
    return reported in (UNKNOWN, requested)


def mismatches(provenance: Provenance, model: str, effort: str) -> list[str]:
    """Descriptions of every reported value that differs from the requested one."""
    found = []
    if not model_matches(provenance.requested_model, model):
        found.append(f"model {model!r} was reported, {provenance.requested_model!r} requested")
    if not effort_matches(provenance.requested_effort, effort):
        found.append(f"effort {effort!r} was reported, {provenance.requested_effort!r} requested")
    return found


_SNAPSHOT_HEADER = b"sinsekvo provenance v2\n"
_STAGE_ORDER = ("explore", "propose", "apply", "verify", "archive")


@dataclass(frozen=True)
class ProvenanceSnapshot:
    """What a run starts under: the configuration, the routing and the managed assets."""

    config_digest: str
    routing: Mapping[str, Route]
    assets_digest: str | None
    skill_versions: Mapping[str, str]

    def to_json(self) -> dict[str, Any]:
        return {
            "configDigest": self.config_digest,
            "routing": {
                stage: route.model_dump(mode="json") for stage, route in self.routing.items()
            },
            "assetsDigest": self.assets_digest,
            "skillVersions": dict(self.skill_versions),
        }

    def digest(self) -> str:
        """SHA-256 over a versioned header and the canonical JSON of the four members."""
        canonical = json.dumps(self.to_json(), sort_keys=True, separators=(",", ":"))
        return sha256_digest(_SNAPSHOT_HEADER + canonical.encode("utf-8"))


def snapshot_of(run: RunRecord) -> ProvenanceSnapshot:
    """The snapshot a recorded run started under."""
    routing: dict[str, Route] = {str(stage): route for stage, route in run.routing.items()}
    return ProvenanceSnapshot(run.config_digest, routing, run.assets_digest, run.skill_versions)


def assets_digest(layout: ProjectLayout) -> str | None:
    """The SHA-256 of ``sinsekvo/.installation.json`` if it is a regular file in the repository."""
    path = layout.installation_manifest_path
    try:
        resolved = path.resolve()
        if not resolved.is_relative_to(layout.root.resolve()) or not resolved.is_file():
            return None
        return sha256_digest(resolved.read_bytes())
    except OSError:
        return None


def _route_text(route: Route | None) -> str:
    return "none" if route is None else f"{route.worker} ({route.model}, {route.effort})"


def snapshot_differences(previous: ProvenanceSnapshot, current: ProvenanceSnapshot) -> list[str]:
    """Each difference between two snapshots, in stage order, for messages."""
    found = []
    for stage in _STAGE_ORDER:
        old = previous.routing.get(stage)
        new = current.routing.get(stage)
        if old != new:
            found.append(f"{stage}: {_route_text(old)} -> {_route_text(new)}")
    if previous.config_digest != current.config_digest:
        found.append(f"configuration: {previous.config_digest} -> {current.config_digest}")
    if previous.assets_digest != current.assets_digest:
        found.append(f"managed assets: {previous.assets_digest} -> {current.assets_digest}")
    for skill in sorted({*previous.skill_versions, *current.skill_versions}):
        before = previous.skill_versions.get(skill, "none")
        after = current.skill_versions.get(skill, "none")
        if before != after:
            found.append(f"skill {skill}: {before} -> {after}")
    return found


def current_routing(loaded: LoadedConfig) -> dict[StageName, Route]:
    """The route of every stage under the configuration as it is now."""
    return {
        stage.value: Route(worker=route.worker, model=route.model, effort=route.effort)
        for stage, route in resolve_routes(loaded).items()
    }


def skill_versions(layout: ProjectLayout, adapter: str) -> dict[str, str]:
    """The version of every managed skill of ``adapter`` that the manifest records.

    A skill's files share one version. Without a valid manifest the mapping
    is empty; preflight has refused such an installation before a run starts.
    """
    try:
        stored = load_manifest(layout)
    except SinsekvoError:
        return {}
    if stored is None:
        return {}
    return {
        entry.name: entry.version
        for entry in stored.manifest.assets
        if entry.kind == "skill" and entry.adapter == adapter
    }


def current_snapshot(layout: ProjectLayout, loaded: LoadedConfig) -> ProvenanceSnapshot:
    """The snapshot a run would start under now."""
    routing: dict[str, Route] = dict(current_routing(loaded).items())
    return ProvenanceSnapshot(
        loaded.digest,
        routing,
        assets_digest(layout),
        skill_versions(layout, loaded.config.agent.provider),
    )

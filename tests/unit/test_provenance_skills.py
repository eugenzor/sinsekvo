"""Managed skill versions in the provenance snapshot and the run record."""

import json
from pathlib import Path

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.execution.provenance import (
    ProvenanceSnapshot,
    skill_versions,
    snapshot_differences,
    snapshot_of,
)
from sinsekvo.installer.manifest import ManifestEntry, build_manifest, serialize_manifest
from sinsekvo.persistence.state import Route, RunRecord, StageName, load_state, save_state
from tests.fixtures.runtime import DIGEST, approved_state, runtime_paths

ROUTING: dict[StageName, Route] = {
    "apply": Route(worker="sinsekvo-openspec-apply", model="opus", effort="medium")
}


def _snapshot(skills: dict[str, str]) -> ProvenanceSnapshot:
    routing: dict[str, Route] = {str(stage): route for stage, route in ROUTING.items()}
    return ProvenanceSnapshot(DIGEST, routing, None, skills)


def test_digest_covers_the_skill_versions() -> None:
    first = _snapshot({"sinsekvo-apply": "1"})

    assert first.digest() == _snapshot({"sinsekvo-apply": "1"}).digest()
    assert first.digest() != _snapshot({"sinsekvo-apply": "2"}).digest()
    assert first.digest() != _snapshot({}).digest()
    assert first.to_json()["skillVersions"] == {"sinsekvo-apply": "1"}


def test_digest_framing_is_version_2() -> None:
    snapshot = _snapshot({})
    canonical = json.dumps(snapshot.to_json(), sort_keys=True, separators=(",", ":"))

    assert snapshot.digest() == sha256_digest(b"sinsekvo provenance v2\n" + canonical.encode())


def test_differences_name_changed_added_and_removed_skills() -> None:
    previous = _snapshot({"sinsekvo-apply": "1", "sinsekvo-resume": "1"})
    current = _snapshot({"sinsekvo-apply": "2", "sinsekvo-status": "1"})

    assert snapshot_differences(previous, current) == [
        "skill sinsekvo-apply: 1 -> 2",
        "skill sinsekvo-resume: 1 -> none",
        "skill sinsekvo-status: none -> 1",
    ]
    assert snapshot_differences(current, current) == []


def test_run_record_round_trip(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    state = approved_state()
    record = RunRecord(
        run_id="run-1",
        started_at="2026-12-03T10:00:00Z",
        ended_at=None,
        end_reason=None,
        config_digest=DIGEST,
        routing=dict(ROUTING),
        assets_digest=None,
        skill_versions={"sinsekvo-apply": "2", "sinsekvo-verify": "1"},
        acknowledged_provenance=None,
    )
    state.runs = [record]
    state.run = record.model_copy(deep=True)
    save_state(paths, state)

    loaded = load_state(paths)

    assert loaded is not None
    assert loaded.runs[0].skill_versions == {"sinsekvo-apply": "2", "sinsekvo-verify": "1"}
    document = json.loads(paths.state.read_bytes())
    assert document["runs"][0]["skillVersions"] == {"sinsekvo-apply": "2", "sinsekvo-verify": "1"}
    assert snapshot_of(loaded.runs[0]).skill_versions == {
        "sinsekvo-apply": "2",
        "sinsekvo-verify": "1",
    }


def _entry(adapter: str, kind: str, name: str, version: str, path: str) -> ManifestEntry:
    return ManifestEntry.model_validate(
        {
            "adapter": adapter,
            "kind": kind,
            "name": name,
            "version": version,
            "path": path,
            "digest": DIGEST,
        }
    )


def test_skill_versions_come_from_the_provider_adapter(tmp_path: Path) -> None:
    layout = ProjectLayout(tmp_path)
    layout.sinsekvo_dir.mkdir()
    manifest = build_manifest(
        package_version="2.0.0",
        config_digest=DIGEST,
        adapters=["claude-code", "codex"],
        assets=[
            _entry(
                "claude-code",
                "skill",
                "sinsekvo-apply",
                "2",
                ".claude/skills/sinsekvo-apply/SKILL.md",
            ),
            _entry(
                "claude-code", "skill", "sinsekvo-apply", "2", ".claude/skills/sinsekvo-apply/a.md"
            ),
            _entry(
                "claude-code",
                "skill",
                "sinsekvo-verify",
                "1",
                ".claude/skills/sinsekvo-verify/SKILL.md",
            ),
            _entry(
                "claude-code", "agent", "sinsekvo-verify", "9", ".claude/agents/sinsekvo-verify.md"
            ),
            _entry(
                "codex", "skill", "sinsekvo-apply", "7", ".agents/skills/sinsekvo-apply/SKILL.md"
            ),
        ],
    )
    layout.installation_manifest_path.write_bytes(serialize_manifest(manifest))

    assert skill_versions(layout, "claude-code") == {"sinsekvo-apply": "2", "sinsekvo-verify": "1"}
    assert skill_versions(layout, "codex") == {"sinsekvo-apply": "7"}


def test_skill_versions_without_a_valid_manifest(tmp_path: Path) -> None:
    layout = ProjectLayout(tmp_path)
    layout.sinsekvo_dir.mkdir()

    assert skill_versions(layout, "claude-code") == {}
    layout.installation_manifest_path.write_text("{", encoding="utf-8")
    assert skill_versions(layout, "claude-code") == {}

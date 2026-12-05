"""The comparison of bundle, manifest and repository, and the application of its plan."""

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from sinsekvo.config import LoadedConfig, default_config, load_config
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import InvalidInputError
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.installer.sync import SyncItem, SyncPlan, apply_plan, plan_sync
from tests.fixtures.bundles import (
    RELEASE_V1,
    RELEASE_V2,
    CommandSpec,
    SkillSpec,
    skill_text,
    write_bundle,
    write_release,
)
from tests.fixtures.snapshots import tree_snapshot

APPLY_SKILL = ".claude/skills/sinsekvo-apply/SKILL.md"
APPLY_REFERENCE = ".claude/skills/sinsekvo-apply/references/states.md"
APPLY_DEFINITION = ".claude/agents/sinsekvo-openspec-apply.md"
RESUME_SKILL = ".claude/skills/sinsekvo-resume/SKILL.md"
RESUME_WRAPPER = ".claude/commands/sinsekvo/resume.md"
OLD_VERIFY = ".claude/agents/sinsekvo-openspec-verify.md"
CODEX_MAPPING = "codex:\n  models:\n" + "".join(
    f"    {stage}: {{model: gpt-x, effort: high}}\n"
    for stage in ("explore", "propose", "apply", "verify", "archive")
)


@pytest.fixture
def layout(tmp_path: Path) -> ProjectLayout:
    root = tmp_path / "repo"
    (root / "sinsekvo").mkdir(parents=True)
    return ProjectLayout(root)


@pytest.fixture
def v1(tmp_path: Path) -> Bundle:
    return write_release(tmp_path / "v1", RELEASE_V1)


@pytest.fixture
def v2(tmp_path: Path) -> Bundle:
    return write_release(tmp_path / "v2", RELEASE_V2)


def _config(layout: ProjectLayout, text: str) -> LoadedConfig:
    layout.config_path.write_text("schema_version: 1\n" + text, encoding="utf-8")
    return load_config(layout.config_path, root=layout.root)


def _plan(
    layout: ProjectLayout,
    bundle: Bundle,
    loaded: LoadedConfig | None = None,
    adapters: Sequence[str] = ("claude-code",),
) -> SyncPlan:
    return plan_sync(
        layout.root, bundle, loaded or default_config(), adapters, load_manifest(layout)
    )


def _install(
    layout: ProjectLayout,
    bundle: Bundle,
    loaded: LoadedConfig | None = None,
    adapters: Sequence[str] = ("claude-code",),
) -> SyncPlan:
    plan = _plan(layout, bundle, loaded, adapters)
    apply_plan(layout, plan)
    return plan


def _item(plan: SyncPlan, path: str) -> SyncItem:
    (item,) = [item for item in plan.items if item.path == path]
    return item


def _state(plan: SyncPlan, path: str) -> tuple[str, str | None]:
    item = _item(plan, path)
    return item.state, item.action


def _file(layout: ProjectLayout, path: str) -> Path:
    return layout.root / path


# Classification, one test per row of the comparison table.


def test_fresh_installation_is_missing_everything(layout: ProjectLayout, v1: Bundle) -> None:
    plan = _plan(layout, v1)

    assert {item.state for item in plan.items} == {"missing"}
    assert {item.action for item in plan.items} == {"install"}
    assert len(plan.items) == 4 + 2 + 6  # skill files, wrappers, definitions
    assert plan.stored is None
    assert not plan.synchronized


def test_current_after_installation(layout: ProjectLayout, v1: Bundle) -> None:
    _install(layout, v1)

    plan = _plan(layout, v1)

    assert {item.state for item in plan.items} == {"current"}
    assert plan.synchronized
    assert plan.manifest_data == layout.installation_manifest_path.read_bytes()


def test_identical_file_without_a_record_is_unrecorded(layout: ProjectLayout, v1: Bundle) -> None:
    _file(layout, APPLY_SKILL).parent.mkdir(parents=True)
    _file(layout, APPLY_SKILL).write_bytes(dict(v1.skills[0].files)["SKILL.md"])

    plan = _plan(layout, v1)

    assert _state(plan, APPLY_SKILL) == ("unrecorded", "record")
    assert not plan.conflicts


def test_entry_with_another_version_is_unrecorded(
    layout: ProjectLayout, v1: Bundle, tmp_path: Path
) -> None:
    _install(layout, v1)
    relabeled = write_bundle(
        tmp_path / "relabeled",
        package_version="1.0.0",
        skills=[SkillSpec("sinsekvo-verify", "7", dict(v1.skills[1].files))],
    )

    plan = _plan(layout, relabeled)

    assert _state(plan, ".claude/skills/sinsekvo-verify/SKILL.md") == ("unrecorded", "record")
    apply_plan(layout, plan)
    stored = load_manifest(layout)
    assert stored is not None
    versions = {entry.path: entry.version for entry in stored.manifest.assets}
    assert versions[".claude/skills/sinsekvo-verify/SKILL.md"] == "7"


@pytest.mark.parametrize("recorded", [True, False])
def test_absent_required_file_is_missing(layout: ProjectLayout, v1: Bundle, recorded: bool) -> None:
    if recorded:
        _install(layout, v1)
        _file(layout, APPLY_DEFINITION).unlink()

    assert _state(_plan(layout, v1), APPLY_DEFINITION) == ("missing", "install")


def test_upgraded_skill_file_is_outdated(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    _install(layout, v1)

    plan = _plan(layout, v2)

    item = _item(plan, APPLY_SKILL)
    assert (item.state, item.action) == ("outdated", "replace")
    assert (item.installed_version, item.bundled_version) == ("1", "2")
    assert _state(plan, APPLY_REFERENCE) == ("unrecorded", "record")  # same bytes, new version


def test_configuration_change_makes_the_definition_stale(layout: ProjectLayout, v1: Bundle) -> None:
    _install(layout, v1)
    loaded = _config(layout, "openspec:\n  models:\n    apply: {model: sonnet, effort: low}\n")

    plan = _plan(layout, v1, loaded)

    assert _state(plan, APPLY_DEFINITION) == ("stale", "render")
    assert [item.path for item in plan.actions] == [APPLY_DEFINITION]


def test_local_edit_is_modified(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    _install(layout, v1)
    _file(layout, APPLY_SKILL).write_text("edited\n", encoding="utf-8")

    for bundle in (v1, v2):
        item = _item(_plan(layout, bundle), APPLY_SKILL)
        assert (item.state, item.action) == ("modified", None)
        assert item.conflict
        assert item.message is not None
        assert item.remediation is not None
        assert "sinsekvo update" in item.remediation


def test_user_owned_file_at_a_required_path_is_foreign(layout: ProjectLayout, v1: Bundle) -> None:
    _file(layout, ".claude/agents").mkdir(parents=True)
    _file(layout, ".claude/agents/sinsekvo-verify.md").write_text("mine\n", encoding="utf-8")

    plan = _plan(layout, v1)

    assert _state(plan, ".claude/agents/sinsekvo-verify.md") == ("foreign", None)
    assert [item.path for item in plan.conflicts] == [".claude/agents/sinsekvo-verify.md"]


def test_recorded_file_no_longer_required_is_obsolete(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)

    plan = _plan(layout, v2)

    for path in (RESUME_SKILL, RESUME_WRAPPER, OLD_VERIFY):
        assert _state(plan, path) == ("obsolete", "remove")


def test_recorded_absent_file_no_longer_required_is_forgotten(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)
    _file(layout, RESUME_WRAPPER).unlink()

    assert _state(_plan(layout, v2), RESUME_WRAPPER) == ("obsolete", "forget")


def test_changed_obsolete_file_is_modified(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    _install(layout, v1)
    _file(layout, RESUME_SKILL).write_text("kept\n", encoding="utf-8")

    item = _item(_plan(layout, v2), RESUME_SKILL)

    assert (item.state, item.action, item.conflict) == ("modified", None, True)


@pytest.mark.parametrize("recorded", [True, False])
def test_symbolic_link_at_a_managed_path_is_foreign(
    layout: ProjectLayout, v1: Bundle, recorded: bool, tmp_path: Path
) -> None:
    if recorded:
        _install(layout, v1)
        _file(layout, APPLY_DEFINITION).unlink()
    target = tmp_path / "target.md"
    target.write_text("target\n", encoding="utf-8")
    _file(layout, APPLY_DEFINITION).parent.mkdir(parents=True, exist_ok=True)
    _file(layout, APPLY_DEFINITION).symlink_to(target)

    plan = _plan(layout, v1)

    assert _state(plan, APPLY_DEFINITION) == ("foreign", None)
    apply_plan(layout, plan)
    assert _file(layout, APPLY_DEFINITION).is_symlink()
    assert target.read_text(encoding="utf-8") == "target\n"


def test_directory_at_a_managed_path_is_foreign(layout: ProjectLayout, v1: Bundle) -> None:
    _file(layout, APPLY_DEFINITION).mkdir(parents=True)

    assert _state(_plan(layout, v1), APPLY_DEFINITION) == ("foreign", None)


def test_file_on_the_way_to_a_managed_path_is_foreign(layout: ProjectLayout, v1: Bundle) -> None:
    _file(layout, ".claude").mkdir()
    _file(layout, ".claude/agents").write_text("not a directory\n", encoding="utf-8")

    plan = _plan(layout, v1)

    assert _state(plan, APPLY_DEFINITION) == ("foreign", None)
    apply_plan(layout, plan)
    assert _file(layout, ".claude/agents").read_text(encoding="utf-8") == "not a directory\n"


def test_changed_package_version_alone_is_not_synchronized(
    layout: ProjectLayout, v1: Bundle, tmp_path: Path
) -> None:
    _install(layout, v1)
    relabeled = write_release(
        tmp_path / "relabeled", dataclasses.replace(RELEASE_V1, package_version="1.0.1")
    )

    plan = _plan(layout, relabeled)

    assert not plan.actions
    assert plan.manifest_changed
    assert not plan.synchronized


def test_changed_configuration_digest_alone_is_not_synchronized(
    layout: ProjectLayout, v1: Bundle
) -> None:
    _install(layout, v1)
    loaded = _config(layout, "verification:\n  item_checks: [[pytest]]\n")

    plan = _plan(layout, v1, loaded)

    assert not plan.actions
    assert not plan.synchronized
    assert plan.manifest.config_digest == loaded.digest


# Codex and the selection of adapters.


def test_codex_without_mappings_withholds_its_definitions(
    layout: ProjectLayout, v1: Bundle
) -> None:
    plan = _plan(layout, v1, adapters=("claude-code", "codex"))

    codex_paths = [item.path for item in plan.items if item.adapter == "codex"]
    assert codex_paths
    assert not [path for path in codex_paths if path.startswith(".codex/")]
    assert all(path.startswith(".agents/skills/") for path in codex_paths)
    (blocker,) = plan.blockers
    assert blocker.code == "routing.codex_models_missing"
    assert "explore, propose, apply, verify, archive" in blocker.message
    apply_plan(layout, plan)
    assert not _file(layout, ".codex").exists()
    assert not _plan(layout, v1, adapters=("claude-code", "codex")).synchronized


def test_recorded_codex_definitions_are_kept_while_mappings_are_missing(
    layout: ProjectLayout, v1: Bundle
) -> None:
    mapped = _config(layout, CODEX_MAPPING)
    _install(layout, v1, mapped, ("codex",))
    before = tree_snapshot(layout.root / ".codex")
    stored = load_manifest(layout)
    assert stored is not None
    recorded = [entry for entry in stored.manifest.assets if entry.kind == "agent"]
    assert len(recorded) == 6

    plan = _plan(layout, v1, default_config(), ("codex",))

    assert not [item for item in plan.items if item.kind == "agent"]
    assert [entry for entry in plan.manifest.assets if entry.kind == "agent"] == recorded
    apply_plan(layout, plan)
    assert tree_snapshot(layout.root / ".codex") == before


def test_both_adapters_install_each_skill_twice(layout: ProjectLayout, v1: Bundle) -> None:
    mapped = _config(layout, CODEX_MAPPING)

    plan = _install(layout, v1, mapped, ("codex", "claude-code"))

    assert plan.manifest.adapters == ["claude-code", "codex"]
    assert (
        _file(layout, APPLY_SKILL).read_bytes()
        == _file(layout, ".agents/skills/sinsekvo-apply/SKILL.md").read_bytes()
    )
    adapters = {entry.adapter for entry in plan.manifest.assets if entry.name == "sinsekvo-apply"}
    assert adapters == {"claude-code", "codex"}
    assert _file(layout, ".codex/agents/sinsekvo-verify.toml").is_file()
    assert not _file(layout, ".agents/commands").exists()
    assert _plan(layout, v1, mapped, ("claude-code", "codex")).synchronized


def test_deselected_adapter_files_are_obsolete(layout: ProjectLayout, v1: Bundle) -> None:
    mapped = _config(layout, CODEX_MAPPING)
    _install(layout, v1, mapped, ("claude-code", "codex"))

    plan = _plan(layout, v1, mapped, ("claude-code",))

    codex_items = [item for item in plan.items if item.adapter == "codex"]
    assert codex_items
    assert {(item.state, item.action) for item in codex_items} == {("obsolete", "remove")}
    apply_plan(layout, plan)
    assert not _file(layout, ".agents/skills/sinsekvo-apply").exists()
    assert _file(layout, ".agents/skills").is_dir()
    assert not list(_file(layout, ".codex/agents").iterdir())
    assert plan.manifest.adapters == ["claude-code"]


def test_planning_writes_nothing(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    _install(layout, v1)
    _file(layout, APPLY_REFERENCE).write_text("edited\n", encoding="utf-8")
    before = tree_snapshot(layout.root)

    _plan(layout, v2)
    _plan(layout, v2, adapters=("claude-code", "codex"))

    assert tree_snapshot(layout.root) == before


# Application.


def test_conflicts_are_never_overwritten(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    _install(layout, v1)
    _file(layout, APPLY_SKILL).write_text("edited\n", encoding="utf-8")
    before = load_manifest(layout)
    assert before is not None

    plan = _plan(layout, v2)
    apply_plan(layout, plan)

    assert _file(layout, APPLY_SKILL).read_text(encoding="utf-8") == "edited\n"
    after = load_manifest(layout)
    assert after is not None
    entry = {e.path: e for e in after.manifest.assets}[APPLY_SKILL]
    assert entry == {e.path: e for e in before.manifest.assets}[APPLY_SKILL]
    assert _file(layout, ".claude/skills/sinsekvo-status/SKILL.md").is_file()


def test_removing_a_modified_file_resolves_the_conflict(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)
    _file(layout, APPLY_SKILL).write_text("edited\n", encoding="utf-8")
    _file(layout, APPLY_SKILL).unlink()

    plan = _install(layout, v2)

    assert _state(plan, APPLY_SKILL) == ("missing", "install")
    assert _file(layout, APPLY_SKILL).read_bytes() == skill_text(
        "sinsekvo-apply", "Apply, version 2."
    )
    assert _plan(layout, v2).synchronized


def test_obsolete_files_and_empty_directories_are_removed(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)

    apply_plan(layout, _plan(layout, v2))

    assert not _file(layout, ".claude/skills/sinsekvo-resume").exists()
    assert not _file(layout, RESUME_WRAPPER).exists()
    assert not _file(layout, OLD_VERIFY).exists()
    assert _file(layout, ".claude/skills").is_dir()
    assert _file(layout, ".claude/commands/sinsekvo").is_dir()
    stored = load_manifest(layout)
    assert stored is not None
    assert not [e for e in stored.manifest.assets if "resume" in e.path or e.path == OLD_VERIFY]


def test_removal_keeps_a_directory_with_other_files(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)
    notes = _file(layout, ".claude/skills/sinsekvo-resume/notes.md")
    notes.write_text("mine\n", encoding="utf-8")

    apply_plan(layout, _plan(layout, v2))

    assert not _file(layout, RESUME_SKILL).exists()
    assert notes.read_text(encoding="utf-8") == "mine\n"


def test_modified_obsolete_file_is_kept_with_its_entry(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)
    _file(layout, RESUME_SKILL).write_text("kept\n", encoding="utf-8")

    plan = _plan(layout, v2)
    apply_plan(layout, plan)

    assert _file(layout, RESUME_SKILL).read_text(encoding="utf-8") == "kept\n"
    assert not _file(layout, RESUME_WRAPPER).exists()
    stored = load_manifest(layout)
    assert stored is not None
    assert RESUME_SKILL in {entry.path for entry in stored.manifest.assets}
    assert [item.path for item in _plan(layout, v2).conflicts] == [RESUME_SKILL]


def test_unrecorded_file_of_an_obsolete_name_is_untouched(
    layout: ProjectLayout, v2: Bundle
) -> None:
    _file(layout, RESUME_SKILL).parent.mkdir(parents=True)
    _file(layout, RESUME_SKILL).write_text("my own resume skill\n", encoding="utf-8")

    plan = _install(layout, v2)

    assert RESUME_SKILL not in [item.path for item in plan.items]
    assert _file(layout, RESUME_SKILL).read_text(encoding="utf-8") == "my own resume skill\n"


def test_unrelated_files_are_untouched(layout: ProjectLayout, v1: Bundle, v2: Bundle) -> None:
    unrelated = {
        ".claude/skills/openspec-explore/SKILL.md": b"openspec\n",
        ".claude/agents/my-agent.md": b"mine\n",
        ".claude/commands/mine.md": b"mine\n",
        ".claude/commands/sinsekvo/custom.md": b"mine\n",
        ".agents/skills/other/SKILL.md": b"other\n",
        "openspec/config.yaml": b"schema: spec-driven\n",
    }
    for path, content in unrelated.items():
        _file(layout, path).parent.mkdir(parents=True, exist_ok=True)
        _file(layout, path).write_bytes(content)
    before = {path: tree_snapshot(layout.root)[path] for path in unrelated}

    _install(layout, v1)
    _install(layout, v2)

    after = tree_snapshot(layout.root)
    assert {path: after[path] for path in unrelated} == before


def test_agent_directory_linked_outside_the_repository(
    layout: ProjectLayout, v1: Bundle, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (layout.root / ".claude").mkdir()
    (layout.root / ".claude" / "agents").symlink_to(outside)
    before = tree_snapshot(layout.root)

    with pytest.raises(InvalidInputError) as caught:
        _plan(layout, v1)

    assert caught.value.code == "path.escapes_root"
    assert caught.value.exit_code == 2
    assert tree_snapshot(layout.root) == before
    assert not list(outside.iterdir())


def test_interrupted_synchronization_converges(
    layout: ProjectLayout, v1: Bundle, v2: Bundle
) -> None:
    _install(layout, v1)
    manifest_before = layout.installation_manifest_path.read_bytes()
    loaded = _config(layout, "openspec:\n  models:\n    apply: {model: sonnet, effort: low}\n")
    apply_plan(layout, _plan(layout, v2, loaded))
    layout.installation_manifest_path.write_bytes(manifest_before)  # killed before the manifest

    plan = _plan(layout, v2, loaded)

    assert not plan.conflicts
    assert {item.action for item in plan.actions} <= {"record", "forget"}
    apply_plan(layout, plan)
    assert _plan(layout, v2, loaded).synchronized


def test_unchanged_manifest_keeps_its_modification_time(layout: ProjectLayout, v1: Bundle) -> None:
    _install(layout, v1)
    before = tree_snapshot(layout.root)

    plan = _install(layout, v1)

    assert not plan.has_action
    assert tree_snapshot(layout.root) == before


def test_manifest_records_versions_and_digests(layout: ProjectLayout, v1: Bundle) -> None:
    _install(layout, v1)

    document = json.loads(layout.installation_manifest_path.read_bytes())

    assert document["packageVersion"] == "1.0.0"
    assert document["configDigest"] == default_config().digest
    assert document["adapters"] == ["claude-code"]
    for entry in document["assets"]:
        assert entry["digest"] == sha256_digest(_file(layout, entry["path"]).read_bytes())
    assert {e["version"] for e in document["assets"] if e["name"] == "sinsekvo-apply"} == {"1"}


def test_bundle_without_wrappers_creates_no_command_directory(
    layout: ProjectLayout, tmp_path: Path
) -> None:
    bundle = write_bundle(tmp_path / "plain", package_version="1")

    _install(layout, bundle)

    assert not _file(layout, ".claude/commands").exists()
    assert not _file(layout, ".claude/skills").exists()
    assert len(list(_file(layout, ".claude/agents").iterdir())) == 5


def test_wrapper_is_installed_with_the_bundled_bytes(layout: ProjectLayout, tmp_path: Path) -> None:
    bundle = write_bundle(
        tmp_path / "wrapped",
        package_version="1",
        commands=[CommandSpec("explore", "1", b"explore wrapper\n")],
    )

    _install(layout, bundle)

    assert (
        _file(layout, ".claude/commands/sinsekvo/explore.md").read_bytes() == b"explore wrapper\n"
    )

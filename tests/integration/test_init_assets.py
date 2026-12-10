"""Initialization installs the managed assets of the selected adapters."""

import json
from pathlib import Path

import pytest

from sinsekvo.config import default_config
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.errors import BlockedError, InvalidInputError, LockConflictError, SinsekvoError
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.initialize import initialize
from sinsekvo.installer.sync import AssetConflictError
from sinsekvo.persistence.lock import acquire
from tests.fixtures.bundles import upgrade_to_v2
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.processes import living_process
from tests.fixtures.release import claude_code_assets, claude_code_paths
from tests.fixtures.repos import add_skill, install_required_skills, snapshot_tree
from tests.fixtures.runtime import MOMENT
from tests.fixtures.snapshots import content_snapshot, tree_snapshot

AGENTS = (
    ".claude/agents/sinsekvo-openspec-apply.md",
    ".claude/agents/sinsekvo-openspec-archive.md",
    ".claude/agents/sinsekvo-openspec-explore.md",
    ".claude/agents/sinsekvo-openspec-propose.md",
    ".claude/agents/sinsekvo-verify.md",
)


@pytest.fixture
def ready_repo(openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec) -> Path:
    install_required_skills(home_dir / ".claude" / "skills")
    return openspec_repo


def _manifest(repo: Path) -> dict[str, object]:
    document = json.loads((repo / "sinsekvo" / ".installation.json").read_bytes())
    assert isinstance(document, dict)
    return document


def _paths(repo: Path) -> list[str]:
    assets = _manifest(repo)["assets"]
    assert isinstance(assets, list)
    return [entry["path"] for entry in assets]


def _frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").split("---\n")[1].splitlines()
    return dict(line.split(": ", 1) for line in lines if not line.startswith("#"))


def _refused(
    repo: Path, home: Path, error: type[SinsekvoError], **options: object
) -> SinsekvoError:
    before = snapshot_tree(repo)
    with pytest.raises(error) as caught:
        initialize(repo, home, **options)  # type: ignore[arg-type]
    assert snapshot_tree(repo) == before
    return caught.value


# Adapter selection


def test_default_adapter(ready_repo: Path, home_dir: Path) -> None:
    result = initialize(ready_repo, home_dir)

    assert result.adapters == ("claude-code",)
    assert _manifest(ready_repo)["adapters"] == ["claude-code"]
    assert not (ready_repo / ".agents").exists()
    assert not (ready_repo / ".codex").exists()


def test_both_adapters(ready_repo: Path, home_dir: Path, release_v1: Bundle) -> None:
    result = initialize(ready_repo, home_dir, "claude,codex")

    assert result.adapters == ("claude-code", "codex")
    assert _manifest(ready_repo)["adapters"] == ["claude-code", "codex"]
    assert (ready_repo / ".agents/skills/sinsekvo-apply/SKILL.md").is_file()
    assert (ready_repo / ".claude/skills/sinsekvo-apply/SKILL.md").is_file()


def test_repeated_run_keeps_the_selection(
    ready_repo: Path, home_dir: Path, release_v1: Bundle
) -> None:
    initialize(ready_repo, home_dir, "claude,codex")
    before = tree_snapshot(ready_repo)

    result = initialize(ready_repo, home_dir)

    assert result.adapters == ("claude-code", "codex")
    assert tree_snapshot(ready_repo) == before


def test_deselected_adapter(ready_repo: Path, home_dir: Path, release_v1: Bundle) -> None:
    initialize(ready_repo, home_dir, "claude,codex")

    result = initialize(ready_repo, home_dir, "claude")

    assert result.adapters == ("claude-code",)
    assert _manifest(ready_repo)["adapters"] == ["claude-code"]
    assert not [path for path in _paths(ready_repo) if path.startswith(".agents/")]
    assert not (ready_repo / ".agents/skills/sinsekvo-apply").exists()
    assert {item.action for item in result.assets if item.adapter == "codex"} == {"remove"}


@pytest.mark.parametrize("tools", ["cursor", "claude,claude", "", "claude,,codex"])
def test_unknown_tool(ready_repo: Path, home_dir: Path, tools: str) -> None:
    error = _refused(ready_repo, home_dir, InvalidInputError, tools=tools)

    assert error.code == "init.unknown_tool"
    assert error.exit_code == 2
    assert not (ready_repo / "sinsekvo").exists()


# Installation


def test_fresh_repository_installs_the_definitions(ready_repo: Path, home_dir: Path) -> None:
    result = initialize(ready_repo, home_dir)

    assert sorted(_paths(ready_repo)) == claude_code_paths()
    for asset in claude_code_assets():
        path = asset["path"]
        entry = next(e for e in _manifest(ready_repo)["assets"] if e["path"] == path)  # type: ignore[attr-defined]
        assert entry["digest"] == sha256_digest((ready_repo / path).read_bytes())
        assert entry["version"] == asset["version"]
    assert [path for path in claude_code_paths() if path.startswith(".claude/agents/")] == list(
        AGENTS
    )
    fields = {path: _frontmatter(ready_repo / path) for path in AGENTS}
    assert {path: (f["model"], f["effort"]) for path, f in fields.items()} == {
        ".claude/agents/sinsekvo-openspec-apply.md": ("opus", "medium"),
        ".claude/agents/sinsekvo-openspec-archive.md": ("sonnet", "medium"),
        ".claude/agents/sinsekvo-openspec-explore.md": ("fable", "high"),
        ".claude/agents/sinsekvo-openspec-propose.md": ("fable", "high"),
        ".claude/agents/sinsekvo-verify.md": ("fable", "high"),
    }
    assert {item.action for item in result.assets} == {"install"}
    assert _manifest(ready_repo)["configDigest"] == default_config().digest
    (advice,) = result.session_restart
    # The release installs command wrappers, which only a new session picks up.
    assert advice.restart == "required"


def test_definitions_follow_an_existing_configuration(ready_repo: Path, home_dir: Path) -> None:
    config = ready_repo / "sinsekvo" / "config.yaml"
    config.parent.mkdir()
    config.write_text(
        "schema_version: 1\nopenspec:\n  models:\n    apply: {model: sonnet, effort: low}\n",
        encoding="utf-8",
    )

    initialize(ready_repo, home_dir)

    fields = _frontmatter(ready_repo / ".claude/agents/sinsekvo-openspec-apply.md")
    assert (fields["model"], fields["effort"]) == ("sonnet", "low")


def test_layout_without_a_manifest(ready_repo: Path, home_dir: Path) -> None:
    initialize(ready_repo, home_dir)
    (ready_repo / "sinsekvo" / ".installation.json").unlink()
    plan = ready_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.parent.mkdir()
    plan.write_bytes(b"# Demo\n")
    kept = {
        path: (ready_repo / path).read_bytes()
        for path in ("sinsekvo/config.yaml", "sinsekvo/plans/demo/plan.md")
    }

    result = initialize(ready_repo, home_dir)

    assert {item.action for item in result.assets} == {"record"}
    assert sorted(_paths(ready_repo)) == claude_code_paths()
    assert {path: (ready_repo / path).read_bytes() for path in kept} == kept


def test_skills_and_wrappers_of_the_bundle(
    ready_repo: Path, home_dir: Path, release_v1: Bundle
) -> None:
    result = initialize(ready_repo, home_dir)

    assert (ready_repo / ".claude/skills/sinsekvo-apply/references/states.md").is_file()
    assert (ready_repo / ".claude/commands/sinsekvo/apply.md").is_file()
    assert {advice.restart for advice in result.session_restart} == {"required"}
    versions = {(item.name, item.bundled_version) for item in result.assets}
    assert ("sinsekvo-apply", "1") in versions


def test_codex_without_mappings(ready_repo: Path, home_dir: Path, release_v1: Bundle) -> None:
    install_required_skills(home_dir / ".agents" / "skills")

    result = initialize(ready_repo, home_dir, "codex")

    assert (ready_repo / ".agents/skills/sinsekvo-apply/SKILL.md").is_file()
    assert not (ready_repo / ".codex").exists()
    (warning,) = [w for w in result.warnings if "Codex" in w]
    assert "codex.models" in warning
    assert not [path for path in _paths(ready_repo) if path.startswith(".codex/")]


# Conflicts are reported before any change


def test_user_owned_file_at_an_asset_path(ready_repo: Path, home_dir: Path) -> None:
    mine = ready_repo / ".claude/agents/sinsekvo-verify.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("my own verifier\n", encoding="utf-8")

    error = _refused(ready_repo, home_dir, AssetConflictError)

    assert error.code == "assets.conflict"
    assert error.exit_code == 3
    assert ".claude/agents/sinsekvo-verify.md" in error.message
    assert not (ready_repo / "sinsekvo").exists()
    assert sorted(p.name for p in mine.parent.iterdir()) == ["sinsekvo-verify.md"]


def test_locally_modified_managed_file_with_a_newer_bundle(
    ready_repo: Path,
    home_dir: Path,
    release_v1: Bundle,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initialize(ready_repo, home_dir)
    edited = ready_repo / ".claude/skills/sinsekvo-verify/SKILL.md"
    edited.write_text("edited\n", encoding="utf-8")
    upgrade_to_v2(tmp_path, monkeypatch)

    error = _refused(ready_repo, home_dir, AssetConflictError)

    assert ".claude/skills/sinsekvo-verify/SKILL.md" in error.message
    assert error.exit_code == 3


def test_legacy_verify_override(ready_repo: Path, home_dir: Path) -> None:
    initialize(ready_repo, home_dir)
    (ready_repo / "sinsekvo" / "config.yaml").write_text(
        "schema_version: 1\nopenspec:\n  models:\n    verify: {model: opus, effort: max}\n",
        encoding="utf-8",
    )

    error = _refused(ready_repo, home_dir, BlockedError)

    assert error.code == "config.legacy_verify"
    assert error.exit_code == 3
    assert error.remediation is not None
    assert "sinsekvo update --migrate-legacy-verify" in error.remediation


def test_agent_directory_linked_outside_the_repository(
    ready_repo: Path, home_dir: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (ready_repo / ".claude").mkdir()
    (ready_repo / ".claude" / "agents").symlink_to(outside)

    error = _refused(ready_repo, home_dir, InvalidInputError)

    assert error.code == "path.escapes_root"
    assert not list(outside.iterdir())


# Idempotence, isolation and the lock


def test_second_run_writes_nothing(ready_repo: Path, home_dir: Path, release_v1: Bundle) -> None:
    initialize(ready_repo, home_dir, "claude")
    before = tree_snapshot(ready_repo)

    result = initialize(ready_repo, home_dir)

    assert tree_snapshot(ready_repo) == before
    assert {item.action for item in result.assets} == {None}
    assert {advice.restart for advice in result.session_restart} == {"not-needed"}


def test_second_run_during_a_live_run_takes_no_lock(ready_repo: Path, home_dir: Path) -> None:
    initialize(ready_repo, home_dir)
    with living_process() as owner:
        _hold_run_lock(ready_repo, owner)
        before = tree_snapshot(ready_repo)

        initialize(ready_repo, home_dir)

        assert tree_snapshot(ready_repo) == before


def test_newer_bundle_during_a_live_run_is_refused(
    ready_repo: Path, home_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize(ready_repo, home_dir)
    upgrade_to_v2(tmp_path, monkeypatch)
    with living_process() as owner:
        _hold_run_lock(ready_repo, owner)
        before = content_snapshot(ready_repo)

        with pytest.raises(LockConflictError) as caught:
            initialize(ready_repo, home_dir)

        assert caught.value.code == "lock.held"
        assert content_snapshot(ready_repo) == before


def test_first_initialization_holds_and_releases_the_lock(
    ready_repo: Path, home_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sinsekvo.installer import sync

    seen: list[bool] = []
    original = sync.apply_plan

    def observing(layout: object, plan: object) -> None:
        lock = ready_repo / "sinsekvo" / ".runtime" / "repository.lock"
        seen.append(lock.is_file() and json.loads(lock.read_bytes())["command"] == "init")
        original(layout, plan)  # type: ignore[arg-type]

    monkeypatch.setattr("sinsekvo.installer.initialize.apply_plan", observing)

    initialize(ready_repo, home_dir)

    assert seen == [True]
    assert not (ready_repo / "sinsekvo" / ".runtime" / "repository.lock").exists()


def test_openspec_skills_and_user_assets_are_untouched(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, release_v1: Bundle
) -> None:
    install_required_skills(ready_repo / ".claude" / "skills")
    install_required_skills(ready_repo / ".agents" / "skills")
    add_skill(ready_repo / ".claude" / "skills", "my-skill")
    user_files = {
        ".claude/agents/my-agent.md": b"---\nname: my-agent\n---\n",
        ".claude/commands/deploy.md": b"Deploy.\n",
        ".claude/commands/sinsekvo/mine.md": b"Mine.\n",
    }
    for path, content in user_files.items():
        (ready_repo / path).parent.mkdir(parents=True, exist_ok=True)
        (ready_repo / path).write_bytes(content)
    existing = set(snapshot_tree(ready_repo))
    before = snapshot_tree(ready_repo)
    home_before = snapshot_tree(home_dir)

    initialize(ready_repo, home_dir, "claude,codex")
    initialize(ready_repo, home_dir)

    after = snapshot_tree(ready_repo)
    assert {path: after[path] for path in existing if not path.startswith("sinsekvo")} == {
        path: before[path] for path in existing if not path.startswith("sinsekvo")
    }
    assert snapshot_tree(home_dir) == home_before
    assert fake_openspec.only_read_commands_were_used()


def _hold_run_lock(repo: Path, owner: int) -> None:
    from sinsekvo.core.paths import ProjectLayout
    from sinsekvo.persistence.lock import new_run_credentials

    credentials = new_run_credentials()
    acquire(
        ProjectLayout(repo),
        kind="run",
        plan_id="demo",
        command="run start",
        at=MOMENT,
        run_id=credentials.run_id,
        token=credentials.token,
        owner_pid=owner,
    )
    assert (repo / "sinsekvo" / ".runtime" / "repository.lock").exists()

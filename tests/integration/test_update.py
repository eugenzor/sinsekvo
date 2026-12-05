"""``sinsekvo update`` with synthetic releases, driven in process."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import sinsekvo
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.installer.bundle import Bundle
from sinsekvo.installer.initialize import initialize
from sinsekvo.persistence.lock import acquire, new_run_credentials
from tests.fixtures.bundles import skill_text, upgrade_to_v2
from tests.fixtures.cli import CliResult, invoke_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.processes import dead_pid, living_process
from tests.fixtures.repos import install_required_skills
from tests.fixtures.runtime import MOMENT
from tests.fixtures.snapshots import content_snapshot, tree_snapshot

MANIFEST = "sinsekvo/.installation.json"
APPLY_SKILL = ".claude/skills/sinsekvo-apply/SKILL.md"
VERIFY_SKILL = ".claude/skills/sinsekvo-verify/SKILL.md"
APPLY_DEFINITION = ".claude/agents/sinsekvo-openspec-apply.md"
RESUME_SKILL = ".claude/skills/sinsekvo-resume/SKILL.md"
RESUME_WRAPPER = ".claude/commands/sinsekvo/resume.md"
OLD_VERIFY = ".claude/agents/sinsekvo-openspec-verify.md"
CODEX_MAPPING = "codex:\n  models:\n" + "".join(
    f"    {stage}: {{model: gpt-6.2-sol, effort: high}}\n"
    for stage in ("explore", "propose", "apply", "verify", "archive")
)


@pytest.fixture
def repo(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, release_v1: Bundle
) -> Path:
    """A repository initialized from the synthetic release 1.0.0."""
    install_required_skills(home_dir / ".claude" / "skills")
    initialize(openspec_repo, home_dir)
    return openspec_repo


def _update(repo: Path, *options: str) -> CliResult:
    return invoke_cli("update", *options, cwd=repo)


def _json(repo: Path, *options: str) -> tuple[int, dict[str, Any]]:
    result = _update(repo, "--json", *options)
    return result.returncode, result.json()


def _manifest(repo: Path) -> dict[str, Any]:
    document = json.loads((repo / MANIFEST).read_bytes())
    assert isinstance(document, dict)
    return document


def _entries(repo: Path) -> dict[str, dict[str, Any]]:
    return {entry["path"]: entry for entry in _manifest(repo)["assets"]}


def _upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bundle:
    return upgrade_to_v2(tmp_path, monkeypatch)


def _write_config(repo: Path, text: str) -> None:
    (repo / "sinsekvo" / "config.yaml").write_text(text, encoding="utf-8")


def _hold_run_lock(repo: Path, owner: int | None) -> str:
    credentials = new_run_credentials()
    record = acquire(
        ProjectLayout(repo),
        kind="run",
        plan_id="demo",
        command="run start",
        at=MOMENT,
        run_id=credentials.run_id,
        token=credentials.token,
        owner_pid=owner,
    )
    return record.lock_id


def _lock(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "repository.lock"


# Update command


def test_structured_report_of_an_upgrade(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _upgrade(tmp_path, monkeypatch)

    code, report = _json(repo)

    assert code == 0
    assert report["schemaVersion"] == 1
    assert (report["check"], report["synchronized"], report["code"]) == (False, True, None)
    assert report["adapters"] == ["claude-code"]
    assert (report["packageVersion"], report["installedPackageVersion"]) == ("2.0.0", "1.0.0")
    assert report["conflicts"] == []
    assert report["blockers"] == []
    assert report["legacyPlans"] == []
    assert report["defaultedSettings"] == []
    assert report["migrated"] is None
    actions = {action["path"]: action for action in report["actions"]}
    assert actions[APPLY_SKILL] == {
        "action": "replace",
        "adapter": "claude-code",
        "kind": "skill",
        "name": "sinsekvo-apply",
        "path": APPLY_SKILL,
        "fromVersion": "1",
        "toVersion": "2",
    }
    assert actions[".claude/skills/sinsekvo-status/SKILL.md"]["action"] == "install"
    assert actions[RESUME_SKILL]["action"] == "remove"
    assert actions[MANIFEST]["action"] == "manifest"
    (restart,) = report["sessionRestart"]
    assert restart["restart"] == "required"  # wrappers changed


def test_text_report(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _upgrade(tmp_path, monkeypatch)

    result = _update(repo)

    assert result.returncode == 0
    assert f"  replace  {APPLY_SKILL} (1 -> 2)" in result.stdout
    assert f"  remove   {RESUME_WRAPPER}" in result.stdout
    assert "Session restart (claude-code): required" in result.stdout
    assert "Synchronized: yes" in result.stdout


def test_definitions_re_rendered_only(repo: Path) -> None:
    _write_config(
        repo, "schema_version: 1\nopenspec:\n  models:\n    apply: {model: opus, effort: high}\n"
    )

    code, report = _json(repo)

    assert code == 0
    (restart,) = report["sessionRestart"]
    assert restart["restart"] == "if-not-detected"
    assert "picks up" in restart["message"]


def test_nothing_changed_needs_no_restart(repo: Path) -> None:
    code, report = _json(repo)

    assert code == 0
    assert report["actions"] == []
    assert [advice["restart"] for advice in report["sessionRestart"]] == ["not-needed"]


# Adapters come from the manifest


def test_not_initialized(openspec_repo: Path, home_dir: Path, release_v1: Bundle) -> None:
    before = tree_snapshot(openspec_repo)

    result = invoke_cli("update", "--json", cwd=openspec_repo)

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "project.not_initialized"
    assert "sinsekvo init" in result.json()["error"]["remediation"]
    assert tree_snapshot(openspec_repo) == before


def test_layout_without_a_manifest(repo: Path) -> None:
    (repo / MANIFEST).unlink()
    before = tree_snapshot(repo)

    result = _update(repo, "--json")

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "assets.manifest_missing"
    assert "sinsekvo init" in result.json()["error"]["remediation"]
    assert tree_snapshot(repo) == before


@pytest.mark.parametrize("path", ["src/app.py", "../outside", "/etc/passwd"])
def test_manifest_path_outside_the_managed_directories(repo: Path, path: str) -> None:
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("print()\n", encoding="utf-8")
    document = _manifest(repo)
    document["assets"][0]["path"] = path
    (repo / MANIFEST).write_text(json.dumps(document), encoding="utf-8")
    before = tree_snapshot(repo)

    result = _update(repo, "--json")

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "assets.manifest_invalid"
    assert tree_snapshot(repo) == before


def test_non_canonical_manifest_path_deletes_nothing(repo: Path) -> None:
    """Regression: `./` in a recorded path aliased the required file, which was then removed."""
    document = _manifest(repo)
    entry = next(e for e in document["assets"] if e["path"].endswith("/sinsekvo-verify.md"))
    entry["path"] = ".claude/agents/./sinsekvo-verify.md"
    (repo / MANIFEST).write_text(json.dumps(document), encoding="utf-8")
    before = tree_snapshot(repo)

    result = _update(repo, "--json")

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "assets.manifest_invalid"
    assert tree_snapshot(repo) == before


def test_unreadable_manifest(repo: Path) -> None:
    (repo / MANIFEST).write_text("{broken", encoding="utf-8")
    before = tree_snapshot(repo)

    result = _update(repo, "--json")

    assert result.returncode == 4
    error = result.json()["error"]
    assert error["code"] == "assets.manifest_invalid"
    assert "remove it and run `sinsekvo init`" in error["remediation"]
    assert tree_snapshot(repo) == before


def test_both_adapters_are_synchronized(
    openspec_repo: Path,
    home_dir: Path,
    fake_openspec: FakeOpenSpec,
    release_v1: Bundle,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")
    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.parent.mkdir()
    config.write_text("schema_version: 1\n" + CODEX_MAPPING, encoding="utf-8")
    initialize(openspec_repo, home_dir, "claude,codex")
    _upgrade(tmp_path, monkeypatch)

    code, report = _json(openspec_repo)

    assert code == 0
    assert report["adapters"] == ["claude-code", "codex"]
    replaced = {a["path"] for a in report["actions"] if a["action"] == "replace"}
    assert replaced == {APPLY_SKILL, ".agents/skills/sinsekvo-apply/SKILL.md"}
    advice = {a["adapter"]: a["restart"] for a in report["sessionRestart"]}
    # v2 no longer lists sinsekvo-openspec-verify, so a Codex definition is removed too.
    assert advice == {"claude-code": "required", "codex": "required"}


# Configuration


def test_customized_configuration_is_preserved(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (
        "# my settings\nschema_version: 1\nopenspec:\n  models:\n"
        "    apply:\n      model: sonnet   # cheaper\n      effort: low\n"
    )
    _write_config(repo, text)
    _upgrade(tmp_path, monkeypatch)

    code, report = _json(repo)

    assert code == 0
    assert (repo / "sinsekvo" / "config.yaml").read_text(encoding="utf-8") == text
    definition = (repo / APPLY_DEFINITION).read_text(encoding="utf-8")
    assert "model: sonnet\neffort: low\n" in definition
    assert "openspec.models.apply.model" not in report["defaultedSettings"]
    assert "openspec.models.explore.model" in report["defaultedSettings"]


def test_new_optional_setting_resolves_from_defaults(repo: Path) -> None:
    config = repo / "sinsekvo" / "config.yaml"
    text = config.read_text(encoding="utf-8").replace("  archive_plan_automatically: false\n", "")
    config.write_text(text, encoding="utf-8")

    code, report = _json(repo)

    assert code == 0
    assert report["defaultedSettings"] == ["execution.archive_plan_automatically"]
    assert config.read_text(encoding="utf-8") == text


def test_invalid_configuration(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_config(repo, "schema_version: 1\nverification:\n  colour: blue\n")
    _upgrade(tmp_path, monkeypatch)
    before = tree_snapshot(repo)

    result = _update(repo, "--json")

    assert result.returncode == 2
    assert "verification.colour: unknown key" in result.json()["error"]["message"]
    assert tree_snapshot(repo) == before


# Managed assets are synchronized


def test_package_upgrade(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _upgrade(tmp_path, monkeypatch)

    assert _update(repo).returncode == 0

    assert (repo / APPLY_SKILL).read_bytes() == skill_text("sinsekvo-apply", "Apply, version 2.")
    assert (repo / ".claude/skills/sinsekvo-status/SKILL.md").is_file()
    entries = _entries(repo)
    assert entries[APPLY_SKILL]["version"] == "2"
    assert entries[APPLY_SKILL]["digest"] == sha256_digest((repo / APPLY_SKILL).read_bytes())
    assert _manifest(repo)["packageVersion"] == "2.0.0"
    assert _update(repo, "--check").returncode == 0


def test_stage_model_changed(repo: Path) -> None:
    before = tree_snapshot(repo / ".claude" / "agents")
    _write_config(
        repo,
        "schema_version: 1\nopenspec:\n  models:\n    apply: {model: sonnet, effort: medium}\n",
    )

    code, report = _json(repo)

    assert code == 0
    assert [a["path"] for a in report["actions"] if a["action"] == "render"] == [APPLY_DEFINITION]
    after = tree_snapshot(repo / ".claude" / "agents")
    changed = sorted(path for path in after if after[path] != before.get(path))
    assert changed == ["sinsekvo-openspec-apply.md"]
    assert "model: sonnet\n" in (repo / APPLY_DEFINITION).read_text(encoding="utf-8")
    assert _manifest(repo)["configDigest"] == report["configDigest"]


def test_deleted_managed_file(repo: Path) -> None:
    content = (repo / APPLY_DEFINITION).read_bytes()
    (repo / APPLY_DEFINITION).unlink()

    code, report = _json(repo)

    assert code == 0
    assert [(a["action"], a["path"]) for a in report["actions"]] == [("install", APPLY_DEFINITION)]
    assert (repo / APPLY_DEFINITION).read_bytes() == content


def test_project_data_is_preserved(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "sinsekvo/plans/demo/plan.md": b"# Demo\r\n- [ ] Complete\r\n",
        "sinsekvo/plans/demo/metadata.json": b"{}\n",
        "sinsekvo/archive/2026-01-01-old/plan.md": b"# Old\n",
        "sinsekvo/.runtime/demo/state.json": b'{"status": "paused"}\n',
        "sinsekvo/.runtime/demo/events.jsonl": b"{}\n",
    }
    for path, content in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(content)
    gitignore = (repo / ".gitignore").read_bytes()
    before = {
        directory: tree_snapshot(repo / "sinsekvo" / directory)
        for directory in ("plans", "archive", ".runtime")
    }
    _upgrade(tmp_path, monkeypatch)

    assert _update(repo).returncode == 0

    assert {
        directory: tree_snapshot(repo / "sinsekvo" / directory)
        for directory in ("plans", "archive", ".runtime")
    } == before
    assert not _lock(repo).exists()
    assert (repo / ".gitignore").read_bytes() == gitignore


# Conflicts do not stop the safe actions


def test_modified_skill_next_to_an_outdated_one(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / VERIFY_SKILL).write_text("edited by hand\n", encoding="utf-8")
    entry = _entries(repo)[VERIFY_SKILL]
    _upgrade(tmp_path, monkeypatch)

    result = _update(repo, "--json")

    assert result.returncode == 3
    report = result.json()
    assert report["code"] == "assets.conflict"
    assert [c["path"] for c in report["conflicts"]] == [VERIFY_SKILL]
    assert report["conflicts"][0]["state"] == "modified"
    assert f"conflict: {VERIFY_SKILL}" in result.stderr
    assert (repo / VERIFY_SKILL).read_text(encoding="utf-8") == "edited by hand\n"
    assert _entries(repo)[VERIFY_SKILL] == entry
    assert _entries(repo)[APPLY_SKILL]["version"] == "2"
    assert not _lock(repo).exists()


def test_obsolete_files_one_of_them_modified(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / RESUME_WRAPPER).write_text("my resume wrapper\n", encoding="utf-8")
    entry = _entries(repo)[RESUME_WRAPPER]
    _upgrade(tmp_path, monkeypatch)

    code, report = _json(repo)

    assert code == 3
    assert report["code"] == "assets.conflict"
    assert not (repo / RESUME_SKILL).exists()
    assert not (repo / ".claude/skills/sinsekvo-resume").exists()
    assert not (repo / OLD_VERIFY).exists()
    assert (repo / RESUME_WRAPPER).read_text(encoding="utf-8") == "my resume wrapper\n"
    entries = _entries(repo)
    assert entries[RESUME_WRAPPER] == entry
    assert RESUME_SKILL not in entries
    assert OLD_VERIFY not in entries
    assert [c["path"] for c in report["conflicts"]] == [RESUME_WRAPPER]
    removed = {a["path"] for a in report["actions"] if a["action"] == "remove"}
    assert removed == {RESUME_SKILL, OLD_VERIFY}


def test_conflict_resolved_by_removing_the_file(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / VERIFY_SKILL).write_text("edited by hand\n", encoding="utf-8")
    _upgrade(tmp_path, monkeypatch)
    assert _update(repo).returncode == 3
    (repo / VERIFY_SKILL).unlink()

    code, report = _json(repo)

    assert code == 0
    assert (report["actions"][0]["action"], report["actions"][0]["path"]) == (
        "install",
        VERIFY_SKILL,
    )
    assert _update(repo, "--check").returncode == 0


# Check form and repetition


def test_check_of_an_outdated_installation(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _upgrade(tmp_path, monkeypatch)
    before = tree_snapshot(repo)

    code, report = _json(repo, "--check")

    assert code == 3
    assert (report["check"], report["synchronized"]) == (True, False)
    assert {a["path"] for a in report["actions"]} >= {APPLY_SKILL, RESUME_SKILL, MANIFEST}
    assert tree_snapshot(repo) == before


def test_check_during_a_run(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _upgrade(tmp_path, monkeypatch)
    with living_process() as owner:
        _hold_run_lock(repo, owner)
        lock = _lock(repo).read_bytes()
        before = tree_snapshot(repo)

        code, report = _json(repo, "--check")

        assert code == 3
        assert report["actions"]
        assert _lock(repo).read_bytes() == lock
        assert tree_snapshot(repo) == before


def test_check_of_a_synchronized_installation(repo: Path) -> None:
    code, report = _json(repo, "--check")

    assert code == 0
    assert (report["check"], report["synchronized"], report["actions"]) == (True, True, [])


def test_repeated_update_is_idempotent(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _upgrade(tmp_path, monkeypatch)
    assert _update(repo).returncode == 0
    before = tree_snapshot(repo)

    code, report = _json(repo)

    assert code == 0
    assert (report["actions"], report["synchronized"]) == ([], True)
    assert tree_snapshot(repo) == before


def test_update_works_offline_and_never_upgrades_the_package(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_openspec: FakeOpenSpec
) -> None:
    package = Path(sinsekvo.__file__).parent
    installed = {k: v for k, v in content_snapshot(package).items() if "__pycache__" not in k}
    invocations = len(fake_openspec.invocations())
    _upgrade(tmp_path, monkeypatch)

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"update started a program: {args}")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    for check in ((), ("--check",)):
        assert _update(repo, *check).returncode == 0

    assert len(fake_openspec.invocations()) == invocations
    after = {k: v for k, v in content_snapshot(package).items() if "__pycache__" not in k}
    assert after == installed


# Lock


def test_live_run_refuses_update(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _upgrade(tmp_path, monkeypatch)
    with living_process() as owner:
        _hold_run_lock(repo, owner)
        before = content_snapshot(repo)

        result = _update(repo, "--json")

        assert result.returncode == 5
        assert result.json()["error"]["code"] == "lock.held"
        assert content_snapshot(repo) == before


def test_live_run_refuses_an_update_with_nothing_to_do(repo: Path) -> None:
    with living_process() as owner:
        _hold_run_lock(repo, owner)
        before = tree_snapshot(repo)

        result = _update(repo, "--json")

        assert result.returncode == 5
        assert result.json()["error"]["code"] == "lock.held"
        assert tree_snapshot(repo) == before


def test_interrupted_run_lock_is_taken_over(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _hold_run_lock(repo, dead_pid())
    document = json.loads(_lock(repo).read_bytes())
    document["createdByPid"] = dead_pid()
    _lock(repo).write_text(json.dumps(document), encoding="utf-8")
    state = repo / "sinsekvo" / ".runtime" / "demo" / "state.json"
    state.parent.mkdir()
    state.write_bytes(b'{"status": "running"}\n')
    _upgrade(tmp_path, monkeypatch)

    code, report = _json(repo)

    assert code == 0
    assert report["synchronized"]
    assert not _lock(repo).exists()
    assert state.read_bytes() == b'{"status": "running"}\n'


def test_ambiguous_owner_needs_an_explicit_takeover(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_id = _hold_run_lock(repo, None)
    document = json.loads(_lock(repo).read_bytes())
    document["owner"]["host"] = "another-host"
    _lock(repo).write_text(json.dumps(document), encoding="utf-8")
    _upgrade(tmp_path, monkeypatch)
    before = content_snapshot(repo)

    refused = _update(repo, "--json")

    assert refused.returncode == 5
    assert refused.json()["error"]["code"] == "lock.ownership_ambiguous"
    assert content_snapshot(repo) == before
    code, report = _json(repo, "--take-over-lock", lock_id)
    assert code == 0
    assert report["synchronized"]
    assert not _lock(repo).exists()


def test_lock_is_released_after_a_failure_under_it(repo: Path) -> None:
    _write_config(
        repo,
        "schema_version: 1\nopenspec:\n  models:\n    verify: {model: opus}\n"
        "verification:\n  model: sonnet\n",
    )

    result = _update(repo, "--migrate-legacy-verify", "--json")

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "config.legacy_verify_conflict"
    assert not _lock(repo).exists()


# Codex


def test_codex_mappings_missing_then_supplied(
    openspec_repo: Path,
    home_dir: Path,
    fake_openspec: FakeOpenSpec,
    release_v1: Bundle,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")
    init = invoke_cli("init", "--tools", "claude,codex", "--json", cwd=openspec_repo)
    assert init.returncode == 0, init.stderr
    assert "codex.models" in init.stderr
    assert (openspec_repo / ".agents/skills/sinsekvo-apply/SKILL.md").is_file()
    assert not (openspec_repo / ".codex").exists()
    _upgrade(tmp_path, monkeypatch)

    result = _update(openspec_repo, "--json")

    assert result.returncode == 3
    report = result.json()
    assert report["code"] == "routing.codex_models_missing"
    assert "explore, propose, apply, verify, archive" in report["blockers"][0]["message"]
    assert (openspec_repo / ".agents/skills/sinsekvo-status/SKILL.md").is_file()
    assert (openspec_repo / ".claude/skills/sinsekvo-status/SKILL.md").is_file()
    assert not (openspec_repo / ".codex").exists()

    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + CODEX_MAPPING, encoding="utf-8")
    code, report = _json(openspec_repo)

    assert code == 0
    definitions = sorted(p.name for p in (openspec_repo / ".codex" / "agents").iterdir())
    assert definitions == [
        "sinsekvo-openspec-apply.toml",
        "sinsekvo-openspec-archive.toml",
        "sinsekvo-openspec-explore.toml",
        "sinsekvo-openspec-propose.toml",
        "sinsekvo-verify.toml",
    ]
    advice = {a["adapter"]: a for a in report["sessionRestart"]}
    assert advice["codex"]["restart"] == "required"
    assert "trust" in advice["codex"]["message"]
    assert _update(openspec_repo, "--check").returncode == 0

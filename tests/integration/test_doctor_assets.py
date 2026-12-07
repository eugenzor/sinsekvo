"""The doctor checks of managed assets, stage capabilities, Codex mappings and host overrides."""

from pathlib import Path

import pytest

from sinsekvo.config import load_config
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.diagnostics.registry import Finding, Report
from sinsekvo.installer.bundle import Bundle, packaged_bundle
from sinsekvo.installer.initialize import initialize
from sinsekvo.installer.manifest import load_manifest
from sinsekvo.installer.sync import plan_sync
from tests.fixtures.bundles import upgrade_to_v2
from tests.fixtures.cli import invoke_cli, run_cli
from tests.fixtures.config_edit import synchronize
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.host import host_environment, write_settings
from tests.fixtures.release import claude_code_assets
from tests.fixtures.repos import install_required_skills
from tests.fixtures.snapshots import tree_snapshot

ASSET_CHECKS = ("assets.manifest", "assets.files", "assets.definitions", "assets.conflicts")
APPLY_DEFINITION = ".claude/agents/sinsekvo-openspec-apply.md"
CODEX_MAPPING = "codex:\n  models:\n" + "".join(
    f"    {stage}: {{model: gpt-6.2-sol, effort: high}}\n"
    for stage in ("explore", "propose", "apply", "verify", "archive")
)


def _doctor(repo: Path, home: Path, **host: object) -> Report:
    environment = host_environment(repo, home, **host)  # type: ignore[arg-type]
    return run_doctor(repo, home, host=environment)


def _statuses(report: Report) -> dict[str, str]:
    return {result.id: result.status for result in report.results}


def _errors(report: Report, check: str) -> list[Finding]:
    return [f for f in report.blocking if f.check == check]


def _config(repo: Path, text: str) -> None:
    (repo / "sinsekvo" / "config.yaml").write_text("schema_version: 1\n" + text, encoding="utf-8")


def _check_agrees(repo: Path, report: Report) -> None:
    """``update --check`` and the asset checks agree about synchronization."""
    asset_errors = [
        f
        for f in report.blocking
        if f.check.startswith("assets.") or f.check in ("routing.codex", "routing.stages")
    ]
    check = invoke_cli("update", "--check", cwd=repo)
    assert (check.returncode == 0) == (not asset_errors), (check.stdout, asset_errors)


# Managed asset checks


def test_synchronized_installation(initialized_repo: Path, home_dir: Path) -> None:
    before = tree_snapshot(initialized_repo)

    report = _doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert [statuses[check] for check in ASSET_CHECKS] == ["passed"] * 4
    assert statuses["routing.capabilities"] == "passed"
    assert statuses["routing.codex"] == "passed"
    assert statuses["host.overrides"] == "passed"
    assert report.blocking == ()
    assert tree_snapshot(initialized_repo) == before
    _check_agrees(initialized_repo, report)


def test_no_manifest(initialized_repo: Path, home_dir: Path) -> None:
    (initialized_repo / "sinsekvo" / ".installation.json").unlink()

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.manifest")
    assert error.remediation == "run `sinsekvo init`"
    statuses = _statuses(report)
    assert [statuses[check] for check in ASSET_CHECKS[1:]] == ["skipped"] * 3
    assert invoke_cli("doctor", cwd=initialized_repo).returncode == 4


def test_invalid_manifest(initialized_repo: Path, home_dir: Path) -> None:
    (initialized_repo / "sinsekvo" / ".installation.json").write_text("{", encoding="utf-8")

    (error,) = _errors(_doctor(initialized_repo, home_dir), "assets.manifest")

    assert "is invalid" in error.message
    assert error.remediation is not None


def test_stale_definition(initialized_repo: Path, home_dir: Path) -> None:
    _config(initialized_repo, "openspec:\n  models:\n    apply: {model: sonnet, effort: medium}\n")

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.definitions")
    assert APPLY_DEFINITION in error.message
    assert "stale" in error.message
    assert error.remediation == "run `sinsekvo update`"
    assert invoke_cli("doctor", cwd=initialized_repo).returncode == 4
    _check_agrees(initialized_repo, report)


def test_configuration_digest_alone(initialized_repo: Path, home_dir: Path) -> None:
    _config(initialized_repo, "verification:\n  item_checks: [[pytest]]\n")

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.files")
    assert "configuration digest" in error.message
    assert _errors(report, "assets.definitions") == []
    _check_agrees(initialized_repo, report)


def test_outdated_skill(
    initialized_repo: Path, home_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fixtures.bundles import RELEASE_V1, write_release

    v1 = write_release(tmp_path / "v1", RELEASE_V1)
    monkeypatch.setattr("sinsekvo.installer.bundle.packaged_bundle", lambda: v1)
    synchronize(initialized_repo)
    upgrade_to_v2(tmp_path, monkeypatch)

    report = _doctor(initialized_repo, home_dir)

    messages = [f.message for f in _errors(report, "assets.files")]
    (outdated,) = [m for m in messages if "SKILL.md is outdated" in m]
    assert "`sinsekvo-apply`" in outdated
    assert "installed version 1, bundled version 2" in outdated
    assert any("package version 1.0.0, but it is now 2.0.0" in m for m in messages)
    assert any("sinsekvo-resume" in m and "no longer part of the bundle" in m for m in messages)
    _check_agrees(initialized_repo, report)


def test_modified_managed_file(initialized_repo: Path, home_dir: Path) -> None:
    (initialized_repo / APPLY_DEFINITION).write_text("edited\n", encoding="utf-8")

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.conflicts")
    assert APPLY_DEFINITION in error.message
    assert error.remediation is not None
    assert "remove it and run `sinsekvo update`" in error.remediation
    _check_agrees(initialized_repo, report)


def test_deleted_definition(initialized_repo: Path, home_dir: Path) -> None:
    (initialized_repo / APPLY_DEFINITION).unlink()

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.definitions")
    assert error.message.endswith("is missing")
    assert invoke_cli("doctor", cwd=initialized_repo).returncode == 4
    _check_agrees(initialized_repo, report)


def test_doctor_and_check_agree_on_each_state(initialized_repo: Path, home_dir: Path) -> None:
    manifest = initialized_repo / "sinsekvo" / ".installation.json"
    original = manifest.read_bytes()
    manifest.write_bytes(original.replace(b'"version": "1"', b'"version": "0"', 1))

    report = _doctor(initialized_repo, home_dir)

    assert report.blocking
    _check_agrees(initialized_repo, report)


# Provider adapter and Codex mapping


def test_provider_without_its_adapter(initialized_repo: Path, home_dir: Path) -> None:
    install_required_skills(home_dir / ".agents" / "skills")
    _config(initialized_repo, "agent:\n  provider: codex\n" + CODEX_MAPPING)

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "assets.manifest")
    assert "`codex` has no installed adapter" in error.message
    assert error.remediation == "run `sinsekvo init --tools claude,codex`"
    assert invoke_cli("doctor", cwd=initialized_repo).returncode == 4


def test_codex_adapter_without_mappings(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")
    initialize(openspec_repo, home_dir, "claude,codex")

    report = _doctor(openspec_repo, home_dir)

    (error,) = _errors(report, "routing.codex")
    assert error.message == (
        "missing Codex model mappings for stages: explore, propose, apply, verify, archive"
    )
    assert invoke_cli("doctor", cwd=openspec_repo).returncode == 4
    _check_agrees(openspec_repo, report)


def test_codex_provider_without_the_verify_mapping(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".agents" / "skills")
    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.parent.mkdir()
    config.write_text(
        "schema_version: 1\nagent:\n  provider: codex\n"
        + CODEX_MAPPING.replace("    verify: {model: gpt-6.2-sol, effort: high}\n", ""),
        encoding="utf-8",
    )
    initialize(openspec_repo, home_dir, "codex")

    report = _doctor(openspec_repo, home_dir)

    (error,) = [f for f in report.blocking if "Codex model mappings" in f.message]
    assert error.check == "routing.stages"
    assert error.message.endswith("stages: verify")
    assert _errors(report, "routing.codex") == []
    info = [f for f in report.findings if f.check == "host.overrides"]
    assert info == []  # skipped: routing.stages failed


def test_complete_codex_mapping(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")
    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.parent.mkdir()
    config.write_text("schema_version: 1\n" + CODEX_MAPPING, encoding="utf-8")
    initialize(openspec_repo, home_dir, "claude,codex")

    report = _doctor(openspec_repo, home_dir)

    assert _statuses(report)["routing.codex"] == "passed"
    assert report.blocking == ()
    _check_agrees(openspec_repo, report)


def test_codex_provider_overrides_are_not_verified(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".agents" / "skills")
    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.parent.mkdir()
    config.write_text(
        "schema_version: 1\nagent:\n  provider: codex\n" + CODEX_MAPPING, encoding="utf-8"
    )
    initialize(openspec_repo, home_dir, "codex")

    report = _doctor(openspec_repo, home_dir)

    (info,) = [f for f in report.findings if f.check == "host.overrides"]
    assert info.severity == "info"
    assert "cannot be detected" in info.message
    assert "not verified" in info.message
    assert report.facts["host"]["effectiveSettings"] == "not-observable"


# Stage capabilities


def test_effort_a_model_does_not_support(initialized_repo: Path, home_dir: Path) -> None:
    _config(
        initialized_repo,
        "openspec:\n  models:\n    apply: {model: claude-opus-4-6, effort: xhigh}\n",
    )
    synchronize(initialized_repo)

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "routing.capabilities")
    assert "apply" in error.message
    assert "claude-opus-4-6" in error.message
    assert "xhigh" in error.message
    assert "lower effort" in error.message


def test_inherited_model(initialized_repo: Path, home_dir: Path) -> None:
    _config(initialized_repo, "verification:\n  model: inherit\n")
    synchronize(initialized_repo)

    (error,) = _errors(_doctor(initialized_repo, home_dir), "routing.capabilities")

    assert "orchestrator's model" in error.message


def test_unknown_full_claude_identifier(initialized_repo: Path, home_dir: Path) -> None:
    _config(initialized_repo, "verification:\n  model: claude-fable-9-9\n")
    synchronize(initialized_repo)

    report = _doctor(initialized_repo, home_dir)

    assert [f for f in report.findings if f.check == "routing.capabilities"] == []


# Host overrides


def test_forced_subagent_model(initialized_repo: Path, home_dir: Path) -> None:
    report = _doctor(initialized_repo, home_dir, environ={"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"})

    (error,) = _errors(report, "host.overrides")
    assert "ignores the model of every subagent definition" in error.message
    assert "the environment" in error.message


def test_effort_level_from_a_project_settings_file(initialized_repo: Path, home_dir: Path) -> None:
    settings = write_settings(
        initialized_repo / ".claude" / "settings.json",
        {"env": {"CLAUDE_CODE_EFFORT_LEVEL": "low"}},
    )

    report = _doctor(initialized_repo, home_dir)

    (error,) = _errors(report, "host.overrides")
    assert str(settings) in error.message
    assert "CLAUDE_CODE_EFFORT_LEVEL=low" in error.message
    assert "explore, propose, apply, verify, archive" in error.message


def test_effort_level_equal_to_every_stage(initialized_repo: Path, home_dir: Path) -> None:
    _config(
        initialized_repo,
        "openspec:\n  models:\n    apply: {model: opus, effort: high}\n"
        "    archive: {model: opus, effort: high}\n",
    )
    synchronize(initialized_repo)

    report = _doctor(initialized_repo, home_dir, environ={"CLAUDE_CODE_EFFORT_LEVEL": "high"})

    assert _statuses(report)["host.overrides"] == "passed"


def test_restricted_model_list(initialized_repo: Path, home_dir: Path) -> None:
    settings = write_settings(
        home_dir / ".claude" / "settings.json", {"availableModels": ["sonnet", "haiku"]}
    )

    (error,) = _errors(_doctor(initialized_repo, home_dir), "host.overrides")

    assert str(settings) in error.message
    assert "substitute another model" in error.message
    assert "explore, propose, apply, verify, archive" in error.message


def test_managed_settings(initialized_repo: Path, home_dir: Path, tmp_path: Path) -> None:
    managed = write_settings(
        tmp_path / "etc" / "managed-settings.json",
        {"env": {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "true"}},
    )

    (error,) = _errors(_doctor(initialized_repo, home_dir, managed=managed), "host.overrides")

    assert str(managed) in error.message


def test_pinned_alias(initialized_repo: Path, home_dir: Path) -> None:
    report = _doctor(
        initialized_repo, home_dir, environ={"ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-5"}
    )

    (info,) = [f for f in report.findings if f.check == "host.overrides"]
    assert info.severity == "info"
    assert "resolves to `claude-opus-5-5`" in info.message
    assert report.blocking == ()


def test_unreadable_settings_file(initialized_repo: Path, home_dir: Path) -> None:
    settings = write_settings(initialized_repo / ".claude" / "settings.local.json", "{broken")

    report = _doctor(initialized_repo, home_dir)

    (warning,) = [f for f in report.findings if f.check == "host.overrides"]
    assert warning.severity == "warning"
    assert str(settings) in warning.message
    assert "cannot be detected" in warning.message


def test_no_override_facts(initialized_repo: Path, home_dir: Path) -> None:
    host = _doctor(initialized_repo, home_dir).facts["host"]

    assert host["provider"] == "claude-code"
    assert host["effectiveSettings"] == "not-observable"
    assert host["overrides"] == []
    assert host["sources"][0] == {"kind": "environment", "path": None}


# Native verification


def test_no_upstream_verify_skill(initialized_repo: Path, home_dir: Path) -> None:
    report = _doctor(initialized_repo, home_dir)

    assert report.blocking == ()
    assert not [f for f in report.findings if "verify skill" in f.message.lower()]
    assert not [w for w in report.facts["openspec"]["workflows"] if "verify" in w["name"]]


def test_independent_verification_routing(initialized_repo: Path, home_dir: Path) -> None:
    _config(initialized_repo, "openspec:\n  models:\n    apply: {model: sonnet, effort: low}\n")

    stages = _doctor(initialized_repo, home_dir).facts["configuration"]["stages"]
    assert (stages["verify"]["model"], stages["verify"]["effort"]) == ("fable", "high")
    synchronize(initialized_repo)
    assert invoke_cli("update", "--check", cwd=initialized_repo).returncode == 0


# Facts


def test_asset_facts(initialized_repo: Path, home_dir: Path) -> None:
    assets = _doctor(initialized_repo, home_dir).facts["assets"]

    assert assets["manifest"] == "sinsekvo/.installation.json"
    assert assets["packageVersion"] == assets["installedPackageVersion"] == "0.1.0"
    assert assets["adapters"] == ["claude-code"]
    layout = ProjectLayout(initialized_repo)
    stored = load_manifest(layout)
    assert stored is not None
    assert assets["configDigest"] == stored.manifest.config_digest
    assert [
        {name: file[name] for name in ("kind", "name", "path")} for file in assets["files"]
    ] == [
        {name: asset[name] for name in ("kind", "name", "path")} for asset in claude_code_assets()
    ]
    assert assets["files"][0] == {
        "adapter": "claude-code",
        "kind": "skill",
        "name": "sinsekvo-explore",
        "path": ".claude/skills/sinsekvo-explore/SKILL.md",
        "state": "current",
        "action": None,
        "installedVersion": "1",
        "bundledVersion": "1",
    }
    assert assets["files"][11] == {
        "adapter": "claude-code",
        "kind": "agent",
        "name": "sinsekvo-openspec-explore",
        "path": ".claude/agents/sinsekvo-openspec-explore.md",
        "state": "current",
        "action": None,
        "installedVersion": "2",
        "bundledVersion": "2",
    }
    loaded = load_config(layout.config_path, root=initialized_repo)
    plan = plan_sync(initialized_repo, packaged_bundle(), loaded, ["claude-code"], stored)
    assert plan.synchronized


def test_structured_output_through_the_command_line(initialized_repo: Path) -> None:
    result = run_cli(
        "doctor", "--json", cwd=initialized_repo, env={"CLAUDE_CODE_EFFORT_LEVEL": "max"}
    )

    assert result.returncode == 4
    document = result.json()
    assert document["ok"] is False
    assert document["assets"]["adapters"] == ["claude-code"]
    assert {f["state"] for f in document["assets"]["files"]} == {"current"}
    (override,) = document["host"]["overrides"]
    assert override == {
        "source": "the environment",
        "sourceKind": "environment",
        "setting": "CLAUDE_CODE_EFFORT_LEVEL",
        "value": "max",
        "stages": ["explore", "propose", "apply", "verify", "archive"],
        "conflict": True,
        "message": override["message"],
    }
    assert document["host"]["effectiveSettings"] == "not-observable"
    assert "[host.overrides]" in result.stderr
    assert result.stdout.count("\n{") == 0 and result.stdout.startswith("{")


def test_bundle_parameter_is_used(initialized_repo: Path, home_dir: Path, tmp_path: Path) -> None:
    from tests.fixtures.bundles import RELEASE_V2, write_release

    v2: Bundle = write_release(tmp_path / "v2", RELEASE_V2)

    report = run_doctor(
        initialized_repo, home_dir, bundle=v2, host=host_environment(initialized_repo, home_dir)
    )

    assert _errors(report, "assets.files")

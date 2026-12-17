"""The diagnostic checks against repositories in different states."""

import json
import shutil
from pathlib import Path

import pytest

from sinsekvo.config import load_config
from sinsekvo.diagnostics.checks import run_doctor
from sinsekvo.diagnostics.registry import Finding, Report
from tests.fixtures.config_edit import synchronize
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import install_required_skills

ALL_CHECKS = [
    "repository.root",
    "project.layout",
    "config.valid",
    "config.legacy",
    "routing.stages",
    "openspec.executable",
    "openspec.version",
    "openspec.root",
    "openspec.schema",
    "openspec.responses",
    "openspec.workflows",
    "repository.git",
    "execution.policy",
    "routing.capabilities",
    "routing.codex",
    "assets.manifest",
    "assets.files",
    "assets.definitions",
    "assets.conflicts",
    "host.overrides",
]


def _statuses(report: Report) -> dict[str, str]:
    return {result.id: result.status for result in report.results}


def _errors(report: Report) -> list[Finding]:
    return list(report.blocking)


def _write_config(repo: Path, text: str) -> None:
    (repo / "sinsekvo" / "config.yaml").write_text(text, encoding="utf-8")


def test_healthy_repository(initialized_repo: Path, home_dir: Path) -> None:
    report = run_doctor(initialized_repo, home_dir)

    assert list(_statuses(report)) == ALL_CHECKS
    assert set(_statuses(report).values()) == {"passed"}
    assert _errors(report) == []
    assert report.warnings == ()


def test_facts_of_a_healthy_repository(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    facts = run_doctor(initialized_repo, home_dir).facts
    config_path = initialized_repo / "sinsekvo" / "config.yaml"

    assert facts["root"] == str(initialized_repo)
    assert facts["configuration"] == {
        "path": "sinsekvo/config.yaml",
        "source": "file",
        "digest": load_config(config_path, root=initialized_repo).digest,
        "stages": {
            "explore": {"worker": "sinsekvo-openspec-explore", "model": "fable", "effort": "high"},
            "propose": {"worker": "sinsekvo-openspec-propose", "model": "fable", "effort": "high"},
            "apply": {"worker": "sinsekvo-openspec-apply", "model": "opus", "effort": "medium"},
            "verify": {"worker": "sinsekvo-verify", "model": "fable", "effort": "high"},
            "archive": {
                "worker": "sinsekvo-openspec-archive",
                "model": "sonnet",
                "effort": "medium",
            },
        },
    }
    openspec = facts["openspec"]
    assert openspec["executable"] == str(fake_openspec.executable)
    assert openspec["version"] == "2.2.0"
    assert openspec["compatibility"] == "tested"
    assert openspec["supportedRange"] == ">=2.2.0, <3.0.0"
    assert openspec["testedReleases"] == ["2.2.0", "2.3.0"]
    assert openspec["root"] == "openspec"
    assert openspec["schema"] == "spec-driven"
    assert [
        (skill["name"], skill["required"], skill["found"], skill["scope"])
        for skill in openspec["workflows"]
    ] == [
        ("openspec-explore", True, True, "user"),
        ("openspec-propose", True, True, "user"),
        ("openspec-apply-change", True, True, "user"),
        ("openspec-archive-change", True, True, "user"),
        ("openspec-sync-specs", False, False, None),
        ("openspec-update-change", False, False, None),
    ]
    assert openspec["workflows"][0]["path"] == str(
        home_dir / ".claude" / "skills" / "openspec-explore" / "SKILL.md"
    )
    json.dumps(facts)


def test_repository_not_initialized(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")

    report = run_doctor(openspec_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["project.layout"] == "failed"
    asset_checks = ("assets.manifest", "assets.files", "assets.definitions", "assets.conflicts")
    assert [statuses[check] for check in asset_checks] == ["skipped"] * 4
    assert [
        status
        for check, status in statuses.items()
        if check != "project.layout" and check not in asset_checks
    ] == ["passed"] * 15
    (error,) = _errors(report)
    assert error.check == "project.layout"
    assert "not initialized" in error.message
    assert "sinsekvo/config.yaml" in error.message
    assert error.remediation == "run `sinsekvo init`"
    assert report.facts["configuration"]["source"] == "defaults"
    assert report.facts["configuration"]["stages"]["verify"]["model"] == "fable"


def test_partially_missing_layout_names_what_is_missing(
    initialized_repo: Path, home_dir: Path
) -> None:
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime")

    (error,) = _errors(run_doctor(initialized_repo, home_dir))

    assert error.message == "Sinsekvo is not initialized here: missing sinsekvo/.runtime/"


def test_invalid_configuration_names_the_key(initialized_repo: Path, home_dir: Path) -> None:
    _write_config(initialized_repo, "schema_version: 1\nexecution:\n  retries: 3\n")

    report = run_doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["config.valid"] == "failed"
    assert statuses["config.legacy"] == "skipped"
    assert statuses["routing.stages"] == "skipped"
    assert statuses["openspec.version"] == "passed"
    assert statuses["openspec.responses"] == "passed"
    (error,) = _errors(report)
    assert "execution.retries: unknown key" in error.message
    assert error.remediation == "correct sinsekvo/config.yaml"
    assert report.facts["configuration"] == {
        "path": "sinsekvo/config.yaml",
        "source": "invalid",
        "digest": None,
        "stages": None,
    }


def test_legacy_verify_override_must_be_migrated(initialized_repo: Path, home_dir: Path) -> None:
    _write_config(
        initialized_repo,
        "schema_version: 1\nopenspec:\n  models:\n    verify:\n      model: haiku\n",
    )

    report = run_doctor(initialized_repo, home_dir)

    assert _statuses(report)["config.legacy"] == "failed"
    assert _statuses(report)["routing.stages"] == "passed"
    (error,) = _errors(report)
    assert "openspec.models.verify" in error.message
    assert error.remediation is not None
    assert "verification.model" in error.remediation
    assert report.facts["configuration"]["stages"]["verify"] == {
        "worker": "sinsekvo-verify",
        "model": "fable",
        "effort": "high",
    }


def test_codex_without_model_mappings(initialized_repo: Path, home_dir: Path) -> None:
    install_required_skills(home_dir / ".agents" / "skills")
    _write_config(initialized_repo, "schema_version: 1\nagent:\n  provider: codex\n")

    report = run_doctor(initialized_repo, home_dir)

    routing, adapter = _errors(report)
    assert routing.check == "routing.stages"
    assert routing.message.startswith("missing Codex model mappings for stages: explore")
    assert adapter.check == "assets.manifest"
    assert "`codex` has no installed adapter" in adapter.message
    assert report.facts["configuration"]["stages"] is None


def test_executable_missing_skips_dependent_checks(initialized_repo: Path, home_dir: Path) -> None:
    _write_config(
        initialized_repo, "schema_version: 1\nopenspec:\n  executable: no-such-openspec\n"
    )
    synchronize(initialized_repo)

    report = run_doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["openspec.executable"] == "failed"
    assert [
        statuses[check]
        for check in ("openspec.version", "openspec.root", "openspec.schema", "openspec.responses")
    ] == ["skipped"] * 4
    assert statuses["openspec.workflows"] == "passed"
    (error,) = _errors(report)
    assert error.check == "openspec.executable"
    assert error.remediation is not None
    assert "npm install -g @fission-ai/openspec" in error.remediation
    assert report.facts["openspec"]["executable"] is None
    assert report.facts["openspec"]["version"] is None


def test_unsupported_version(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("1.9.0")

    report = run_doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["openspec.version"] == "failed"
    assert statuses["openspec.root"] == "skipped"
    assert statuses["openspec.responses"] == "skipped"
    (error,) = _errors(report)
    assert error.message == "OpenSpec 1.9.0 is not supported; supported range is >=2.2.0, <3.0.0"
    assert error.remediation == "install a supported OpenSpec release (tested: 2.2.0, 2.3.0)"
    assert report.facts["openspec"]["compatibility"] == "unsupported"


def test_unparseable_version(
    initialized_repo: Path,
    home_dir: Path,
    fake_openspec: FakeOpenSpec,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_openspec.set_version("nonsense")

    (error,) = _errors(run_doctor(initialized_repo, home_dir))

    assert error.check == "openspec.version"
    # OpenSpec's output is quoted on stderr only, never in a finding.
    assert "nonsense" not in error.message
    captured = capsys.readouterr()
    assert "openspec.version: output: 'nonsense'" in captured.err
    assert "nonsense" not in captured.out


def test_untested_version_is_only_a_warning(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("2.4.0")

    report = run_doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["openspec.version"] == "warning"
    assert statuses["openspec.responses"] == "passed"
    assert _errors(report) == []
    (warning,) = report.warnings
    assert "2.4.0" in warning.message
    assert warning.remediation == "prefer a tested OpenSpec release: 2.2.0, 2.3.0"
    assert report.facts["openspec"]["compatibility"] == "untested"


def test_malformed_output_identifies_the_command(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.override("list", "--json", stdout="<html>not json</html>")

    report = run_doctor(initialized_repo, home_dir)

    assert _statuses(report)["openspec.responses"] == "failed"
    (error,) = _errors(report)
    assert "`openspec list --json`" in error.message
    assert error.remediation == "install an OpenSpec release in the range >=2.2.0, <3.0.0"


def test_root_resolved_outside_the_repository(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    fake_openspec.override(
        "list", "--json", stdout=json.dumps({"changes": [], "root": {"path": str(tmp_path)}})
    )

    (error,) = _errors(run_doctor(initialized_repo, home_dir))

    assert error.check == "openspec.responses"
    assert "external stores" in error.message


def test_openspec_root_missing(initialized_repo: Path, home_dir: Path) -> None:
    shutil.rmtree(initialized_repo / "openspec")

    report = run_doctor(initialized_repo, home_dir)

    statuses = _statuses(report)
    assert statuses["openspec.root"] == "failed"
    assert statuses["openspec.schema"] == "skipped"
    assert statuses["openspec.responses"] == "skipped"
    (error,) = _errors(report)
    assert error.message == "OpenSpec is not initialized: openspec/ does not exist"
    assert error.remediation == "run `openspec init` in the repository root"


def test_schema_mismatch(initialized_repo: Path, home_dir: Path) -> None:
    (initialized_repo / "openspec" / "config.yaml").write_text("schema: tdd\n", encoding="utf-8")

    (error,) = _errors(run_doctor(initialized_repo, home_dir))

    assert error.check == "openspec.schema"
    assert "'tdd'" in error.message


def test_missing_workflow_skill(initialized_repo: Path, home_dir: Path) -> None:
    shutil.rmtree(home_dir / ".claude" / "skills" / "openspec-archive-change")

    report = run_doctor(initialized_repo, home_dir)

    assert _statuses(report)["openspec.workflows"] == "failed"
    (error,) = _errors(report)
    assert "`openspec-archive-change` is not installed" in error.message
    assert str(home_dir / ".claude" / "skills") in error.message
    assert str(initialized_repo / ".agents" / "skills") in error.message
    assert error.remediation is not None
    assert "`openspec update`" in error.remediation


def test_optional_sync_skill_is_reported_as_information(
    initialized_repo: Path, home_dir: Path
) -> None:
    report = run_doctor(initialized_repo, home_dir)

    information = [finding for finding in report.findings if finding.severity == "info"]
    assert [finding.check for finding in information] == ["openspec.workflows"] * 2
    assert "`openspec-sync-specs`" in information[0].message
    assert "`openspec-update-change`" in information[1].message
    assert "`openspec-propose`" in information[1].message
    assert report.blocking == ()


def test_custom_openspec_profile_does_not_matter(initialized_repo: Path, home_dir: Path) -> None:
    _write_config(initialized_repo, "schema_version: 1\nopenspec:\n  profile: custom\n")
    synchronize(initialized_repo)

    assert _errors(run_doctor(initialized_repo, home_dir)) == []


def test_no_repository_root(tmp_path: Path, home_dir: Path) -> None:
    outside = tmp_path / "plain-directory"
    outside.mkdir()

    report = run_doctor(outside, home_dir)

    statuses = _statuses(report)
    assert statuses["repository.root"] == "failed"
    assert [status for check, status in statuses.items() if check != "repository.root"] == [
        "skipped"
    ] * 19
    (error,) = _errors(report)
    assert error.check == "repository.root"
    assert report.facts["root"] is None


def test_every_error_and_warning_finding_carries_a_remediation(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    (initialized_repo / "openspec" / "config.yaml").write_text("schema: [broken\n", "utf-8")
    shutil.rmtree(home_dir / ".claude" / "skills" / "openspec-explore")
    fake_openspec.set_version("2.6.0")
    fake_openspec.override("list", "--json", stdout="garbage")
    _write_config(
        initialized_repo,
        "schema_version: 1\nopenspec:\n  models:\n    verify:\n      model: haiku\n",
    )

    report = run_doctor(initialized_repo, home_dir)

    actionable = [f for f in report.findings if f.severity in ("error", "warning")]
    assert {finding.check for finding in actionable} == {
        "config.legacy",
        "openspec.version",
        "openspec.schema",
        "openspec.responses",
        "openspec.workflows",
    }
    assert all(finding.remediation for finding in actionable)


def test_git_work_tree_passes(initialized_repo: Path, home_dir: Path) -> None:
    for purpose in ("doctor", "execution"):
        report = run_doctor(initialized_repo, home_dir, purpose=purpose)

        assert _statuses(report)["repository.git"] == "passed"


def test_outside_git_is_a_warning_for_doctor_and_an_error_for_execution(
    initialized_repo: Path, home_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.rmtree(initialized_repo / ".git")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    doctor = run_doctor(initialized_repo, home_dir)
    execution = run_doctor(initialized_repo, home_dir, purpose="execution")

    (warning,) = doctor.warnings
    assert warning.check == "repository.git"
    assert "not inside a Git work tree" in warning.message
    assert "`sinsekvo run start` requires Git" in warning.message
    assert doctor.blocking == ()
    (error,) = execution.blocking
    assert error.check == "repository.git"
    assert error.message == warning.message


def test_missing_git_executable_is_reported(
    initialized_repo: Path,
    home_dir: Path,
    fake_openspec: FakeOpenSpec,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", str(fake_openspec.bin_dir))

    report = run_doctor(initialized_repo, home_dir, purpose="execution")

    errors = [finding for finding in report.blocking if finding.check == "repository.git"]
    assert len(errors) == 1
    assert "'git' could not be started" in errors[0].message


def test_stop_on_failure_false_is_an_error(initialized_repo: Path, home_dir: Path) -> None:
    _write_config(initialized_repo, "schema_version: 1\nexecution:\n  stop_on_failure: false\n")
    synchronize(initialized_repo)

    report = run_doctor(initialized_repo, home_dir)

    (error,) = _errors(report)
    assert error.check == "execution.policy"
    assert "stop_on_failure" in error.message
    assert error.remediation == "set `execution.stop_on_failure: true` in sinsekvo/config.yaml"


def test_default_policy_passes(initialized_repo: Path, home_dir: Path) -> None:
    assert _statuses(run_doctor(initialized_repo, home_dir))["execution.policy"] == "passed"

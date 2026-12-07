"""The ``sinsekvo doctor`` command."""

import shutil
from pathlib import Path

from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import snapshot_tree


def test_healthy_repository_exits_with_zero(initialized_repo: Path) -> None:
    result = run_cli("doctor", cwd=initialized_repo)

    assert result.returncode == 0
    assert result.stdout.splitlines()[0] == f"Sinsekvo doctor: {initialized_repo}"
    assert "  ok       repository.root" in result.stdout
    assert "  ok       openspec.workflows" in result.stdout
    assert result.stdout.splitlines()[-1] == "Result: 0 blocking problem(s), 0 warning(s)"
    assert result.stderr == ""


def test_runs_from_a_subdirectory_and_through_the_console_script(initialized_repo: Path) -> None:
    nested = initialized_repo / "src" / "package"
    nested.mkdir(parents=True)

    result = run_cli("doctor", "--json", cwd=nested, use_console_script=True)

    assert result.returncode == 0
    assert result.json()["root"] == str(initialized_repo)


def test_blocking_finding_exits_with_four(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("1.9.0")

    result = run_cli("doctor", cwd=initialized_repo)

    assert result.returncode == 4
    assert "  FAILED   openspec.version" in result.stdout
    assert "error: OpenSpec 1.9.0 is not supported" in result.stdout
    assert "fix: install a supported OpenSpec release (tested: 2.2.0, 2.3.0)" in result.stdout
    assert "  skipped  openspec.responses" in result.stdout
    assert result.stdout.splitlines()[-1] == "Result: 1 blocking problem(s), 0 warning(s)"


def test_warning_only_exits_with_zero(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    fake_openspec.set_version("2.4.0")

    result = run_cli("doctor", cwd=initialized_repo)

    assert result.returncode == 0
    assert "  warning  openspec.version" in result.stdout
    assert result.stdout.splitlines()[-1] == "Result: 0 blocking problem(s), 1 warning(s)"


def test_json_output_is_one_object_with_stages_digest_and_openspec(
    initialized_repo: Path,
) -> None:
    result = run_cli("doctor", "--json", cwd=initialized_repo)
    document = result.json()

    assert result.returncode == 0
    assert result.stderr == ""
    assert document["schemaVersion"] == 1
    assert document["ok"] is True
    assert set(document) == {
        "schemaVersion",
        "ok",
        "root",
        "checks",
        "findings",
        "configuration",
        "openspec",
        "assets",
        "host",
    }
    assert list(document["configuration"]["stages"]) == [
        "apply",
        "archive",
        "explore",
        "propose",
        "verify",
    ]
    assert document["configuration"]["stages"]["verify"] == {
        "worker": "sinsekvo-verify",
        "model": "fable",
        "effort": "high",
    }
    assert document["configuration"]["digest"].startswith("sha256:")
    assert document["openspec"]["version"] == "2.2.0"
    assert document["openspec"]["compatibility"] == "tested"
    assert all(check["status"] == "passed" for check in document["checks"])


def test_json_output_with_blocking_findings_is_still_one_object(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.override("list", "--json", stdout="definitely not json")

    result = run_cli("doctor", "--json", cwd=initialized_repo)
    document = result.json()

    assert result.returncode == 4
    assert document["ok"] is False
    assert "error" not in document
    (finding,) = [f for f in document["findings"] if f["severity"] == "error"]
    assert finding["check"] == "openspec.responses"
    assert "`openspec list --json`" in finding["message"]
    assert finding["remediation"] == "install an OpenSpec release in the range >=2.2.0, <3.0.0"
    assert document["configuration"]["stages"]["explore"]["model"] == "fable"
    assert result.stderr.startswith("error: [openspec.responses] ")


def test_json_warnings_go_to_stderr(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    fake_openspec.set_version("2.4.0")

    result = run_cli("doctor", "--json", cwd=initialized_repo)

    assert result.returncode == 0
    assert result.json()["ok"] is True
    assert result.stderr.startswith("warning: [openspec.version] ")


def test_missing_workflow_skill_exits_with_four(initialized_repo: Path, home_dir: Path) -> None:
    skill = home_dir / ".claude" / "skills" / "openspec-propose" / "SKILL.md"
    skill.unlink()

    result = run_cli("doctor", "--json", cwd=initialized_repo)

    assert result.returncode == 4
    messages = [finding["message"] for finding in result.json()["findings"]]
    assert any("`openspec-propose` is not installed" in message for message in messages)


def test_outside_any_repository(tmp_path: Path, home_dir: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    result = run_cli("doctor", "--json", cwd=plain)

    assert result.returncode == 4
    assert result.json()["root"] is None


def test_doctor_changes_nothing(
    initialized_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    before = (snapshot_tree(initialized_repo), snapshot_tree(home_dir))

    run_cli("doctor", cwd=initialized_repo)
    run_cli("doctor", "--json", cwd=initialized_repo)
    fake_openspec.set_version("1.0.0")
    run_cli("doctor", "--json", cwd=initialized_repo)

    assert (snapshot_tree(initialized_repo), snapshot_tree(home_dir)) == before
    assert fake_openspec.only_read_commands_were_used()


def test_repeated_runs_print_the_same_output(initialized_repo: Path) -> None:
    first = run_cli("doctor", "--json", cwd=initialized_repo)
    second = run_cli("doctor", "--json", cwd=initialized_repo)

    assert first.stdout == second.stdout


def test_outside_git_doctor_warns_and_exits_with_zero(
    initialized_repo: Path, tmp_path: Path
) -> None:
    shutil.rmtree(initialized_repo / ".git")

    result = run_cli("doctor", cwd=initialized_repo, env={"GIT_CEILING_DIRECTORIES": str(tmp_path)})

    assert result.returncode == 0
    assert "  warning  repository.git" in result.stdout
    assert "`sinsekvo run start` requires Git" in result.stdout
    assert result.stdout.splitlines()[-1] == "Result: 0 blocking problem(s), 1 warning(s)"


def test_stop_on_failure_false_exits_with_four(initialized_repo: Path) -> None:
    (initialized_repo / "sinsekvo" / "config.yaml").write_text(
        "schema_version: 1\nexecution:\n  stop_on_failure: false\n", encoding="utf-8"
    )

    result = run_cli("doctor", cwd=initialized_repo)

    assert result.returncode == 4
    assert "  FAILED   execution.policy" in result.stdout
    assert "fix: set `execution.stop_on_failure: true` in sinsekvo/config.yaml" in result.stdout

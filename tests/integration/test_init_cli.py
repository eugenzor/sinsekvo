"""The ``sinsekvo init`` command."""

from pathlib import Path

import pytest

from sinsekvo.agents.adapters.claude_code import ClaudeCodeAdapter
from sinsekvo.cli import app
from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import install_required_skills, snapshot_tree

WORKERS = (
    "sinsekvo-openspec-explore",
    "sinsekvo-openspec-propose",
    "sinsekvo-openspec-apply",
    "sinsekvo-verify",
    "sinsekvo-openspec-archive",
)
RESTART_MESSAGE = ClaudeCodeAdapter().restart_advice({"agent"}).message


@pytest.fixture
def ready_repo(openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec) -> Path:
    install_required_skills(home_dir / ".claude" / "skills")
    return openspec_repo


def test_text_summary(ready_repo: Path) -> None:
    result = run_cli("init", cwd=ready_repo)

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"Sinsekvo initialized in {ready_repo}",
        "  created   sinsekvo/",
        "  created   sinsekvo/plans/",
        "  created   sinsekvo/archive/",
        "  created   sinsekvo/.runtime/",
        "  created   sinsekvo/config.yaml",
        "  .gitignore created (sinsekvo/.runtime/)",
        "Configuration: sinsekvo/config.yaml",
        "OpenSpec 2.2.0 (tested)",
        "Adapters: claude-code",
        "Managed assets (sinsekvo/.installation.json):",
        *(
            f"  install   claude-code agent {worker} 1: .claude/agents/{worker}.md"
            for worker in WORKERS
        ),
        "Session restart:",
        f"  claude-code: if-not-detected - {RESTART_MESSAGE}",
        "Next steps:",
        "  sinsekvo doctor",
    ]


def test_text_summary_of_a_second_run(ready_repo: Path) -> None:
    run_cli("init", cwd=ready_repo)

    result = run_cli("init", cwd=ready_repo)

    assert result.returncode == 0
    assert "  existing  sinsekvo/config.yaml" in result.stdout
    assert "created   sinsekvo" not in result.stdout
    assert "  .gitignore unchanged (sinsekvo/.runtime/)" in result.stdout


def test_structured_summary(ready_repo: Path) -> None:
    result = run_cli("init", "--json", cwd=ready_repo, use_console_script=True)

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.json() == {
        "schemaVersion": 1,
        "root": str(ready_repo),
        "configPath": "sinsekvo/config.yaml",
        "created": [
            "sinsekvo/",
            "sinsekvo/plans/",
            "sinsekvo/archive/",
            "sinsekvo/.runtime/",
            "sinsekvo/config.yaml",
        ],
        "existing": [],
        "gitignore": "created",
        "openspec": {"version": "2.2.0", "compatibility": "tested"},
        "adapters": ["claude-code"],
        "manifestPath": "sinsekvo/.installation.json",
        "assets": [
            {
                "action": "install",
                "adapter": "claude-code",
                "kind": "agent",
                "name": worker,
                "version": "1",
                "path": f".claude/agents/{worker}.md",
                "state": "missing",
            }
            for worker in WORKERS
        ],
        "sessionRestart": [
            {"adapter": "claude-code", "restart": "if-not-detected", "message": RESTART_MESSAGE}
        ],
        "warnings": [],
        "nextSteps": ["sinsekvo doctor"],
    }


def test_missing_executable_exits_with_four_and_creates_nothing(
    ready_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.executable.unlink()
    before = snapshot_tree(ready_repo)

    result = run_cli("init", "--json", cwd=ready_repo, env={"PATH": str(fake_openspec.bin_dir)})

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "openspec.executable_missing"
    assert "npm install -g @fission-ai/openspec" in result.json()["error"]["remediation"]
    assert "error: OpenSpec executable 'openspec' was not found" in result.stderr
    assert snapshot_tree(ready_repo) == before


def test_unsupported_version_exits_with_four_and_creates_nothing(
    ready_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("3.1.0")
    before = snapshot_tree(ready_repo)

    result = run_cli("init", cwd=ready_repo)

    assert result.returncode == 4
    assert result.stdout == ""
    assert "OpenSpec 3.1.0 is not supported; supported range is >=2.2.0, <3.0.0" in result.stderr
    assert "fix: install a supported OpenSpec release (tested: 2.2.0)" in result.stderr
    assert snapshot_tree(ready_repo) == before


def test_uninitialized_openspec_exits_with_four_and_creates_nothing(
    git_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    before = snapshot_tree(git_repo)

    result = run_cli("init", cwd=git_repo)

    assert result.returncode == 4
    assert "OpenSpec is not initialized" in result.stderr
    assert "fix: run `openspec init` in the repository root" in result.stderr
    assert snapshot_tree(git_repo) == before


def test_invalid_existing_configuration_exits_with_two(ready_repo: Path) -> None:
    (ready_repo / "sinsekvo").mkdir()
    (ready_repo / "sinsekvo" / "config.yaml").write_text("schema_version: 9\n", encoding="utf-8")
    before = snapshot_tree(ready_repo)

    result = run_cli("init", "--json", cwd=ready_repo)

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "config.unsupported_schema_version"
    assert snapshot_tree(ready_repo) == before


def test_missing_workflow_skills_only_warn(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    result = run_cli("init", "--json", cwd=openspec_repo)

    assert result.returncode == 0
    assert result.stderr.startswith(
        "warning: required OpenSpec workflow skills are not installed: openspec-explore"
    )
    assert "`sinsekvo doctor`" in result.stderr
    assert len(result.json()["warnings"]) == 1
    assert (openspec_repo / "sinsekvo" / "config.yaml").is_file()


def test_openspec_is_only_read(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    before = (snapshot_tree(ready_repo / "openspec"), snapshot_tree(home_dir))

    run_cli("init", cwd=ready_repo)

    assert (snapshot_tree(ready_repo / "openspec"), snapshot_tree(home_dir)) == before
    assert fake_openspec.invocations() == [["--version"], ["list", "--json"]]


def test_undelivered_command_is_unknown(ready_repo: Path) -> None:
    result = run_cli("resume", cwd=ready_repo)

    assert result.returncode == 2
    assert "No such command" in result.stderr


def test_help_lists_exactly_the_delivered_commands(ready_repo: Path) -> None:
    console = run_cli("--help", cwd=ready_repo, use_console_script=True)
    module = run_cli("--help", cwd=ready_repo)

    registered = {
        command.callback.__name__ for command in app.registered_commands if command.callback
    }
    assert registered == {"init", "update", "doctor", "archive", "status", "list_command"}
    assert console.returncode == module.returncode == 0
    assert console.stdout == module.stdout
    assert "init" in module.stdout
    assert "doctor" in module.stdout
    assert "update" in module.stdout

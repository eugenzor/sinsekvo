"""The workspace of the session harness: where it may run and what its sessions inherit."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from sinsekvo.config import default_config_bytes
from tests.smoke import __main__ as harness
from tests.smoke import app, workspace
from tests.smoke.workspace import REPOSITORY, HarnessError


def test_repository_is_this_checkout() -> None:
    assert (REPOSITORY / "pyproject.toml").is_file()
    assert (REPOSITORY / "tests" / "smoke" / "workspace.py").is_file()


@pytest.mark.parametrize("inside", [".", "tests/smoke/work", "build/session", "docs/smoke/run"])
def test_work_directory_inside_this_repository_is_refused(inside: str) -> None:
    target = REPOSITORY / inside
    existed = target.exists()

    with pytest.raises(HarnessError) as caught:
        workspace.require_outside_repository(target)

    assert "lies inside this repository" in str(caught.value)
    assert target.exists() == existed


def test_run_refuses_before_anything_is_created(capsys: pytest.CaptureFixture[str]) -> None:
    target = REPOSITORY / "smoke-work-directory-that-must-not-appear"

    code = harness.main(["run", "--workdir", str(target)])

    assert code == 2
    assert "lies inside this repository" in capsys.readouterr().err
    assert not target.exists()


def test_link_into_this_repository_is_refused(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(REPOSITORY / "tests")

    with pytest.raises(HarnessError):
        workspace.require_outside_repository(link / "work")


def test_work_directory_outside_is_resolved(tmp_path: Path) -> None:
    assert workspace.require_outside_repository(tmp_path / "a" / ".." / "b") == tmp_path / "b"


def test_missing_prerequisites_are_named() -> None:
    present = {"uv": "/bin/uv", "git": "/bin/git"}

    assert workspace.missing_prerequisites(present.get) == ["claude", "openspec"]
    assert workspace.missing_prerequisites(lambda program: f"/bin/{program}") == []


def test_harness_stops_and_names_a_missing_program(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        shutil, "which", lambda program, **_: None if program == "openspec" else "/x"
    )
    target = tmp_path / "work"

    code = harness.main(["run", "--workdir", str(target)])

    assert code == 2
    assert "missing prerequisite(s) on the search path: openspec" in capsys.readouterr().err
    assert not target.exists()


def test_harness_stops_when_claude_code_is_not_authenticated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(shutil, "which", lambda program, **_: f"/bin/{program}")
    commands = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 1, '{"loggedIn": false}', "")

    monkeypatch.setattr(workspace, "run", fake_run)

    with pytest.raises(HarnessError) as caught:
        workspace.require_prerequisites({"PATH": "/bin"})

    assert "Claude Code is not authenticated" in str(caught.value)
    assert commands == [["claude", "auth", "status"]]


def test_child_environment_puts_the_wheel_first_and_drops_the_enclosing_session(
    tmp_path: Path,
) -> None:
    kept = {
        "HOME": "/home/someone",
        "ANTHROPIC_API_KEY": "key",
        "ANTHROPIC_BASE_URL": "https://example.invalid",
        "CLAUDE_CODE_USE_BEDROCK": "1",
        "CLAUDE_CODE_OAUTH_TOKEN": "token",
        "CLAUDE_CONFIG_DIR": "/home/someone/.claude",
        "AWS_PROFILE": "work",
        "NVM_BIN": "/nvm/bin",
    }
    dropped = {
        "CLAUDECODE": "1",
        "CLAUDE_CODE_SESSION_ID": "abc",
        "CLAUDE_PID": "4242",
        "CLAUDE_CODE_MESSAGING_SOCKET": "/run/x.sock",
        "CLAUDE_CODE_MESSAGING_TOKEN": "t",
        "CLAUDE_CODE_CHILD_SESSION": "1",
        "CLAUDE_CODE_ENTRYPOINT": "claude-vscode",
        "CLAUDE_EFFORT": "high",
        "AI_AGENT": "claude-code",
        "VIRTUAL_ENV": "/home/someone/.virtualenvs/other",
    }

    env = workspace.child_environment(
        {**kept, **dropped, "PATH": "/usr/bin:/nvm/bin"}, tmp_path / "env" / "bin"
    )

    assert env["PATH"] == f"{tmp_path / 'env' / 'bin'}:/usr/bin:/nvm/bin"
    assert {name: env[name] for name in kept} == kept
    assert not set(dropped) & set(env)
    assert env["DO_NOT_TRACK"] == "1"
    assert set(dropped) - {"VIRTUAL_ENV"} <= workspace.ENCLOSING_SESSION_VARIABLES


def test_application_is_small_and_its_tests_pass(tmp_path: Path) -> None:
    written = app.write_application(tmp_path)

    completed = subprocess.run(
        [sys.executable, *app.CHECK[1:], "-p", "no:cacheprovider"],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    assert written == [
        ".gitignore",
        "README.md",
        "shelf/__init__.py",
        "shelf/library.py",
        "tests/test_library.py",
    ]
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "6 passed" in completed.stdout
    assert app.CHECK == ("python", "-m", "pytest", "-q")
    for word in ("loan", "member", "borrow", "overdue", "report"):
        assert word not in "".join(app.FILES.values()).lower(), word
    assert {"__pycache__/", ".pytest_cache/"} <= set(app.GITIGNORE.split())


def test_checks_are_configured_for_items_and_the_final_stage(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_bytes(default_config_bytes())

    workspace.set_checks(config)

    verification = yaml.safe_load(config.read_text(encoding="utf-8"))["verification"]
    assert verification["item_checks"] == [["python", "-m", "pytest", "-q"]]
    assert verification["final_checks"] == [["python", "-m", "pytest", "-q"]]
    assert (verification["model"], verification["effort"]) == ("fable", "high")


def test_workspace_paths(tmp_path: Path) -> None:
    space = workspace.Workspace(tmp_path)

    assert space.repo == tmp_path / "repo"
    assert space.bin == tmp_path / "env" / "bin"
    assert space.streams == tmp_path / "streams"
    assert space.session_file == tmp_path / "session.json"


def test_setup_commands_use_project_scope_openspec_and_no_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(workspace, "run", fake_run)
    monkeypatch.setattr(workspace, "set_checks", lambda path: None)

    workspace.create_repository(workspace.Workspace(tmp_path), {"PATH": "/bin"})

    assert [command[:2] for command in commands] == [
        ["git", "init"],
        ["python", "-m"],
        ["openspec", "init"],
        ["sinsekvo", "init"],
        ["sinsekvo", "update"],
        ["sinsekvo", "doctor"],
        ["git", "add"],
        ["git", "-c"],
    ]
    openspec = commands[2]
    assert openspec[2:] == ["--tools", "claude", "--scope", "project", "--no-animation", "."]
    assert not [part for command in commands for part in command if "settings" in part]
    assert (tmp_path / "repo" / "shelf" / "library.py").is_file()

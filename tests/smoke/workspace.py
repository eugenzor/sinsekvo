"""The disposable workspace of a session: the wheel, its environment and the repository.

A workspace is a directory outside this repository. It holds the built
distributions (``dist/``), an environment with the wheel and pytest
(``env/``), the disposable Git repository (``repo/``) and what the session
leaves behind (``streams/``, ``session.json``). Sessions see ``env/bin``
first on their search path, so the ``sinsekvo`` they run is the wheel's.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

from tests.smoke import app

REPOSITORY: Final = Path(__file__).resolve().parents[2]
PREREQUISITES: Final = ("claude", "openspec", "uv", "git")

# Variables an enclosing Claude Code session sets for its own children. A session
# started by the harness must behave like one started from a terminal.
ENCLOSING_SESSION_VARIABLES: Final = frozenset(
    {
        "AI_AGENT",
        "CLAUDECODE",
        "CLAUDE_AGENT_SDK_VERSION",
        "CLAUDE_CODE_CHILD_NOTES_DIR",
        "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_CODE_EMIT_STARTUP_TIMING",
        "CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING",
        "CLAUDE_CODE_ENABLE_TASKS",
        "CLAUDE_CODE_ENTRYPOINT",
        "CLAUDE_CODE_EXECPATH",
        "CLAUDE_CODE_MESSAGING_SOCKET",
        "CLAUDE_CODE_MESSAGING_TOKEN",
        "CLAUDE_CODE_QUESTION_PREVIEW_FORMAT",
        "CLAUDE_CODE_SESSION_ATTENDED",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_CODE_STARTUP_FAILURE_RESULTS",
        "CLAUDE_EFFORT",
        "CLAUDE_PID",
        "MCP_CONNECTION_NONBLOCKING",
    }
)
# An activated Python environment of the caller; the session uses the workspace's own.
FOREIGN_ENVIRONMENT_VARIABLES: Final = frozenset({"VIRTUAL_ENV"})

# The committer of the disposable repository, written into its own configuration: the agent
# commits with a plain `git commit`, which takes the identity from there.
GIT_USER_NAME: Final = "Sinsekvo smoke"
GIT_USER_EMAIL: Final = "smoke@example.invalid"


class HarnessError(Exception):
    """The harness cannot go on; the message says why and what is missing."""


@dataclass(frozen=True)
class Workspace:
    """The directories of one session."""

    root: Path

    @property
    def dist(self) -> Path:
        return self.root / "dist"

    @property
    def env(self) -> Path:
        return self.root / "env"

    @property
    def bin(self) -> Path:
        return self.env / "bin"

    @property
    def repo(self) -> Path:
        return self.root / "repo"

    @property
    def streams(self) -> Path:
        return self.root / "streams"

    @property
    def session_file(self) -> Path:
        return self.root / "session.json"

    @property
    def observations(self) -> Path:
        return self.root / "observations.jsonl"


def require_outside_repository(workdir: Path, repository: Path = REPOSITORY) -> Path:
    """The resolved work directory, refused when it lies inside this repository."""
    resolved = workdir.expanduser().resolve()
    inside = resolved == repository or repository in resolved.parents
    if inside:
        raise HarnessError(
            f"the work directory {resolved} lies inside this repository ({repository}); "
            "the session runs only in a disposable directory outside it"
        )
    return resolved


def missing_prerequisites(
    which: Callable[[str], str | None] | None = None,
    programs: Sequence[str] = PREREQUISITES,
) -> list[str]:
    """The required programs that are not on the search path."""
    find = shutil.which if which is None else which
    return [program for program in programs if find(program) is None]


def child_environment(environ: Mapping[str, str], bin_dir: Path) -> dict[str, str]:
    """The environment of everything the harness starts.

    ``bin_dir`` comes first on the search path. The variables of an enclosing
    agent session are dropped; everything else, including the variables that
    select the authentication or a provider, is kept.
    """
    cleaned = {
        name: value
        for name, value in environ.items()
        if name not in ENCLOSING_SESSION_VARIABLES | FOREIGN_ENVIRONMENT_VARIABLES
    }
    cleaned["PATH"] = f"{bin_dir}{os.pathsep}{environ.get('PATH', '')}"
    cleaned["DO_NOT_TRACK"] = "1"
    return cleaned


def run(
    command: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float = 600,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a setup command with its output captured; a failure names the command."""
    completed = subprocess.run(
        list(command),
        cwd=cwd,
        env=dict(env),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )
    if check and completed.returncode != 0:
        raise HarnessError(
            f"`{' '.join(command)}` exited with {completed.returncode}:\n"
            f"{completed.stdout}\n{completed.stderr}"
        )
    return completed


def require_prerequisites(environ: Mapping[str, str]) -> dict[str, str]:
    """Check the programs and the authentication; return the versions found."""
    missing = missing_prerequisites()
    if missing:
        raise HarnessError("missing prerequisite(s) on the search path: " + ", ".join(missing))
    cwd = Path.cwd()
    status = run(["claude", "auth", "status"], cwd=cwd, env=environ, check=False)
    try:
        logged_in = status.returncode == 0 and json.loads(status.stdout).get("loggedIn") is True
    except ValueError:
        logged_in = False
    if not logged_in:
        raise HarnessError(
            "missing prerequisite: Claude Code is not authenticated (`claude auth status`); "
            "sign in with `claude auth login` and run the harness again"
        )
    return {
        "claude": run(["claude", "--version"], cwd=cwd, env=environ).stdout.strip(),
        "openspec": run(["openspec", "--version"], cwd=cwd, env=environ).stdout.strip(),
        "uv": run(["uv", "--version"], cwd=cwd, env=environ).stdout.strip(),
        "git": run(["git", "--version"], cwd=cwd, env=environ).stdout.strip(),
    }


def build_environment(workspace: Workspace, environ: Mapping[str, str]) -> str:
    """Build the wheel, create the environment and install the wheel and pytest into it."""
    workspace.root.mkdir(parents=True, exist_ok=True)
    run(
        ["uv", "build", "--out-dir", str(workspace.dist), str(REPOSITORY)],
        cwd=workspace.root,
        env=environ,
    )
    (wheel,) = sorted(workspace.dist.glob("sinsekvo-*.whl"))
    run(["uv", "venv", str(workspace.env)], cwd=workspace.root, env=environ)
    python = str(workspace.bin / "python")
    run(
        ["uv", "pip", "install", "--python", python, str(wheel), "pytest"],
        cwd=workspace.root,
        env=environ,
    )
    return wheel.name


def set_checks(config_path: Path, check: Sequence[str] = app.CHECK) -> None:
    """Configure ``check`` as the one item check and the one final check."""
    config: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["verification"]["item_checks"] = [list(check)]
    config["verification"]["final_checks"] = [list(check)]
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def create_repository(workspace: Workspace, env: Mapping[str, str]) -> None:
    """The disposable repository: the application, real OpenSpec, Sinsekvo and one commit."""
    repo = workspace.repo
    repo.mkdir(parents=True)
    init_repository(repo, env)
    app.write_application(repo)
    run([*app.CHECK], cwd=repo, env=env)
    run(
        ["openspec", "init", "--tools", "claude", "--scope", "project", "--no-animation", "."],
        cwd=repo,
        env=env,
    )
    run(["sinsekvo", "init"], cwd=repo, env=env)
    set_checks(repo / "sinsekvo" / "config.yaml")
    run(["sinsekvo", "update"], cwd=repo, env=env)
    run(["sinsekvo", "doctor"], cwd=repo, env=env)
    commit(repo, env, "Shelf with OpenSpec and Sinsekvo")


def init_repository(repo: Path, env: Mapping[str, str]) -> None:
    """An empty repository on ``main`` whose own configuration names the committer.

    Nothing outside the repository is configured: a commit made in it by a
    plain ``git commit`` succeeds whatever the user's own Git configuration
    holds, and is never signed.
    """
    run(["git", "init", "--quiet", "--initial-branch", "main", "."], cwd=repo, env=env)
    for key, value in (
        ("user.name", GIT_USER_NAME),
        ("user.email", GIT_USER_EMAIL),
        ("commit.gpgsign", "false"),
    ):
        run(["git", "config", "--local", key, value], cwd=repo, env=env)


def commit(repo: Path, env: Mapping[str, str], message: str) -> None:
    """Commit everything that is not ignored, as the developer of the repository would."""
    run(["git", "add", "-A"], cwd=repo, env=env)
    run(["git", "commit", "--quiet", "-m", message], cwd=repo, env=env)


def head(repo: Path, env: Mapping[str, str]) -> str:
    """The commit the repository's branch points at."""
    return run(["git", "rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip()


def commit_log(repo: Path, env: Mapping[str, str], since: str) -> str:
    """The commits after ``since``, oldest first: hash, line break, whole message, NUL."""
    return run(
        ["git", "log", "-z", "--reverse", "--format=%H%n%B", f"{since}..HEAD"], cwd=repo, env=env
    ).stdout


def installed_sinsekvo(workspace: Workspace, env: Mapping[str, str]) -> tuple[str, str]:
    """The path and the version of the ``sinsekvo`` the sessions run."""
    found = shutil.which("sinsekvo", path=env["PATH"])
    if found is None or Path(found).parent != workspace.bin:
        raise HarnessError(f"`sinsekvo` on the session's search path is {found}, not the wheel's")
    version = run(["sinsekvo", "--version"], cwd=workspace.root, env=env).stdout.strip()
    return found, version

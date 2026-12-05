"""Driving the execution commands through the real command line."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.plans import ItemSpec, chained_items, render_plan, write_plan

PLAN_ID = "demo"


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout


def commit_all(repo: Path, message: str = "snapshot") -> None:
    """Commit everything that is not ignored, so the worktree is clean."""
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "--allow-empty", "-m", message)


def write_demo_plan(
    repo: Path,
    items: list[ItemSpec] | None = None,
    *,
    plan_id: str = PLAN_ID,
    **options: Any,
) -> Path:
    """Write a plan and return the path of its ``plan.md``."""
    data = render_plan(
        plan_id, items if items is not None else chained_items(3, plan_id), **options
    )
    return write_plan(repo, plan_id, data) / "plan.md"


def digest_of(repo: Path, plan_id: str = PLAN_ID) -> str:
    result = run_cli("plan", "validate", plan_id, "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    value = result.json()["digest"]["value"]
    assert isinstance(value, str)
    return value


def approve(repo: Path, plan_id: str = PLAN_ID) -> dict[str, Any]:
    result = run_cli(
        "plan", "approve", plan_id, "--digest", digest_of(repo, plan_id), "--json", cwd=repo
    )
    assert result.returncode == 0, result.stderr
    return result.json()


def start(repo: Path, plan_id: str = PLAN_ID, *flags: str) -> CliResult:
    """Start a run owned by the test process, which stays alive throughout the test."""
    return run_cli(
        "run", "start", plan_id, "--json", "--owner-pid", str(os.getpid()), *flags, cwd=repo
    )


def start_competing(repo: Path, owner_pid: int, plan_id: str = PLAN_ID) -> CliResult:
    """Start a run from another session, whose owner process is ``owner_pid``."""
    return run_cli("run", "start", plan_id, "--json", "--owner-pid", str(owner_pid), cwd=repo)


def started(repo: Path, plan_id: str = PLAN_ID, *flags: str) -> dict[str, Any]:
    result = start(repo, plan_id, *flags)
    assert result.returncode == 0, result.stderr
    return result.json()


def state_of(repo: Path, plan_id: str = PLAN_ID) -> dict[str, Any]:
    document = json.loads((repo / "sinsekvo" / ".runtime" / plan_id / "state.json").read_text())
    assert isinstance(document, dict)
    return document


def events_of(repo: Path, plan_id: str = PLAN_ID) -> list[dict[str, Any]]:
    path = repo / "sinsekvo" / ".runtime" / plan_id / "events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def lock_path(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "repository.lock"

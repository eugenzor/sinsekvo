"""Classified lock conflicts of commands that do not take a lock over."""

import json
import socket
from pathlib import Path

from tests.fixtures.cli import run_cli
from tests.fixtures.engine import (
    approve,
    commit_all,
    digest_of,
    lock_path,
    start,
    start_competing,
    write_demo_plan,
)
from tests.fixtures.processes import dead_pid, living_process
from tests.fixtures.runtime import runtime_snapshot


def _ready(repo: Path) -> None:
    write_demo_plan(repo)
    commit_all(repo)
    approve(repo)


def _left_command_lock(repo: Path, owner_pid: int | None) -> bytes:
    """A ``command`` lock as a dead ``plan approve`` leaves it, owned by ``owner_pid``."""
    document = {
        "schemaVersion": 1,
        "lockId": "11111111-2222-3333-4444-555555555555",
        "kind": "command",
        "planId": "demo",
        "command": "plan approve",
        "runId": None,
        "tokenDigest": None,
        "createdByPid": owner_pid,
        "owner": {"host": socket.gethostname(), "user": "someone", "pid": owner_pid},
        "acquiredAt": "2026-12-01T10:00:00Z",
        "heartbeatAt": "2026-12-01T10:00:00Z",
    }
    data = (json.dumps(document, indent=2) + "\n").encode()
    lock_path(repo).write_bytes(data)
    return data


def _approve(repo: Path) -> tuple[int, dict[str, str], str]:
    result = run_cli("plan", "approve", "demo", "--digest", digest_of(repo), "--json", cwd=repo)
    return result.returncode, result.json().get("error", {}), result.stderr


def test_abandoned_lock_met_by_plan_approve(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    commit_all(initialized_repo)
    before = _left_command_lock(initialized_repo, dead_pid())

    code, error, stderr = _approve(initialized_repo)

    assert (code, error["code"]) == (5, "lock.abandoned")
    assert "sinsekvo run recover demo" in error["remediation"]
    assert "plan approve" in stderr
    assert lock_path(initialized_repo).read_bytes() == before


def test_ambiguous_lock_met_by_plan_record(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    before = _left_command_lock(initialized_repo, None)

    result = run_cli(
        "plan", "record", "demo", "--activity", "proposal", "--json", cwd=initialized_repo
    )

    assert result.returncode == 5
    error = result.json()["error"]
    assert error["code"] == "lock.ownership_ambiguous"
    assert "--take-over-lock 11111111-2222-3333-4444-555555555555" in error["remediation"]
    assert lock_path(initialized_repo).read_bytes() == before
    assert not (initialized_repo / "sinsekvo" / "plans" / "demo" / "metadata.json").exists()


def test_live_runner_is_named_with_its_acquisition_time(initialized_repo: Path) -> None:
    _ready(initialized_repo)
    first = start(initialized_repo).json()
    lock = json.loads(lock_path(initialized_repo).read_text())
    before = runtime_snapshot(initialized_repo)

    with living_process() as other_session:
        second = start_competing(initialized_repo, other_session)
    approval_code, approval_error, _ = _approve(initialized_repo)

    assert (second.returncode, second.json()["error"]["code"]) == (5, "lock.held")
    for text in (first["runId"], "`demo`", lock["acquiredAt"]):
        assert text in second.json()["error"]["message"]
    assert (approval_code, approval_error["code"]) == (5, "lock.held")
    assert runtime_snapshot(initialized_repo) == before

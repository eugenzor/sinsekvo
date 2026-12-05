"""The repository lock, run tokens, heartbeats and the state mutex."""

import json
import os
import subprocess
import sys
import textwrap
import time
from datetime import timedelta
from pathlib import Path

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import IncompatibleEnvironmentError, LockConflictError
from sinsekvo.persistence.lock import (
    acquire,
    command_lock,
    heartbeat,
    new_run_credentials,
    read_lock,
    release,
    require_run_lock,
    state_mutex,
    token_digest,
    verify_run_owner,
)
from tests.fixtures.runtime import MOMENT


@pytest.fixture
def layout(tmp_path: Path) -> ProjectLayout:
    layout = ProjectLayout(tmp_path)
    layout.runtime_dir.mkdir(parents=True)
    return layout


def _run_lock(layout: ProjectLayout, plan_id: str = "demo") -> tuple[str, str]:
    credentials = new_run_credentials()
    acquire(
        layout,
        kind="run",
        plan_id=plan_id,
        command="run start",
        at=MOMENT,
        run_id=credentials.run_id,
        token=credentials.token,
    )
    return credentials.run_id, credentials.token


def _lock_bytes(layout: ProjectLayout) -> bytes:
    return (layout.runtime_dir / "repository.lock").read_bytes()


def test_run_lock_content_has_no_token(layout: ProjectLayout) -> None:
    run_id, token = _run_lock(layout)

    document = json.loads(_lock_bytes(layout))

    assert list(document) == [
        "schemaVersion",
        "lockId",
        "kind",
        "planId",
        "command",
        "runId",
        "tokenDigest",
        "createdByPid",
        "owner",
        "acquiredAt",
        "heartbeatAt",
    ]
    assert document["kind"] == "run"
    assert document["planId"] == "demo"
    assert document["runId"] == run_id
    assert document["tokenDigest"] == token_digest(token)
    assert document["tokenDigest"].startswith("sha256:")
    assert set(document["owner"]) == {"host", "user", "pid"}
    assert document["owner"]["pid"] is None
    assert document["createdByPid"] == os.getpid()
    assert document["acquiredAt"] == document["heartbeatAt"] == "2026-12-03T10:00:00Z"
    assert token not in _lock_bytes(layout).decode()


def test_second_acquisition_names_the_holder_and_changes_nothing(layout: ProjectLayout) -> None:
    run_id, _ = _run_lock(layout)
    before = _lock_bytes(layout)

    with pytest.raises(LockConflictError) as caught:
        _run_lock(layout, plan_id="other")

    assert caught.value.code == "lock.held"
    assert caught.value.exit_code == 5
    assert run_id in caught.value.message
    assert "`demo`" in caught.value.message
    assert "2026-12-03T10:00:00Z" in caught.value.message
    assert _lock_bytes(layout) == before


def test_day_old_heartbeat_still_conflicts(layout: ProjectLayout) -> None:
    credentials = new_run_credentials()
    acquire(
        layout,
        kind="run",
        plan_id="demo",
        command="run start",
        at=MOMENT - timedelta(days=1),
        run_id=credentials.run_id,
        token=credentials.token,
    )
    before = _lock_bytes(layout)

    with pytest.raises(LockConflictError) as caught:
        acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)

    assert caught.value.code == "lock.held"
    assert _lock_bytes(layout) == before


def test_unreadable_lock_counts_as_held_and_is_kept(layout: ProjectLayout) -> None:
    path = layout.runtime_dir / "repository.lock"
    path.write_bytes(b"garbage")

    with pytest.raises(LockConflictError) as caught:
        acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)

    assert "unknown owner" in caught.value.message
    assert path.read_bytes() == b"garbage"
    assert read_lock(layout).present
    assert read_lock(layout).record is None


def test_missing_runtime_directory_is_not_created(tmp_path: Path) -> None:
    layout = ProjectLayout(tmp_path)

    with pytest.raises(IncompatibleEnvironmentError) as caught:
        acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)

    assert caught.value.code == "project.not_initialized"
    assert caught.value.exit_code == 4
    assert "sinsekvo init" in (caught.value.remediation or "")
    assert list(tmp_path.iterdir()) == []


def test_command_lock_is_released_on_success_and_failure(layout: ProjectLayout) -> None:
    with command_lock(layout, plan_id="demo", command="plan approve", at=MOMENT):
        assert read_lock(layout).present
    assert not read_lock(layout).present

    with (
        pytest.raises(RuntimeError),
        command_lock(layout, plan_id="demo", command="plan approve", at=MOMENT),
    ):
        raise RuntimeError("boom")
    assert not read_lock(layout).present


def test_release_removes_only_its_own_lock(layout: ProjectLayout) -> None:
    record = acquire(layout, kind="command", plan_id="demo", command="plan record", at=MOMENT)
    (layout.runtime_dir / "repository.lock").unlink()
    _run_lock(layout)
    before = _lock_bytes(layout)

    assert release(layout, record) is False
    assert _lock_bytes(layout) == before


def test_owner_verification(layout: ProjectLayout) -> None:
    run_id, token = _run_lock(layout)

    assert verify_run_owner(layout, plan_id="demo", run_id=run_id, token=token).run_id == run_id
    for plan_id, presented_run, presented_token in [
        ("demo", run_id, token + "x"),
        ("demo", "other-run", token),
        ("other", run_id, token),
    ]:
        with pytest.raises(LockConflictError) as caught:
            verify_run_owner(layout, plan_id=plan_id, run_id=presented_run, token=presented_token)
        assert caught.value.code == "lock.not_owner"


def test_no_lock_means_not_owner(layout: ProjectLayout) -> None:
    with pytest.raises(LockConflictError) as caught:
        require_run_lock(layout, plan_id="demo", run_id="any")

    assert caught.value.code == "lock.not_owner"


def test_command_lock_is_not_a_run(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)

    with pytest.raises(LockConflictError) as caught:
        require_run_lock(layout, plan_id="demo", run_id="any")

    assert caught.value.code == "lock.not_owner"


def test_heartbeat_changes_only_heartbeat_at(layout: ProjectLayout) -> None:
    run_id, token = _run_lock(layout)
    record = verify_run_owner(layout, plan_id="demo", run_id=run_id, token=token)
    before = json.loads(_lock_bytes(layout))

    heartbeat(layout, record, MOMENT + timedelta(minutes=5))

    after = json.loads(_lock_bytes(layout))
    assert after.pop("heartbeatAt") == "2026-12-03T10:05:00Z"
    before.pop("heartbeatAt")
    assert after == before


def test_wrong_token_neither_heartbeats_nor_releases(layout: ProjectLayout) -> None:
    run_id, token = _run_lock(layout)
    before = _lock_bytes(layout)

    with pytest.raises(LockConflictError):
        verify_run_owner(layout, plan_id="demo", run_id=run_id, token=token[::-1])

    assert _lock_bytes(layout) == before


_ACQUIRE = textwrap.dedent(
    """
    import sys, time
    from datetime import UTC, datetime
    from pathlib import Path
    from sinsekvo.core.paths import ProjectLayout
    from sinsekvo.errors import LockConflictError
    from sinsekvo.persistence.lock import acquire
    start = float(sys.argv[2])
    while time.time() < start:
        pass
    try:
        acquire(ProjectLayout(Path(sys.argv[1])), kind="command", plan_id="demo",
                command="plan approve", at=datetime.now(UTC).replace(microsecond=0))
    except LockConflictError:
        print("held")
    else:
        print("acquired")
    """
)


def test_exactly_one_concurrent_acquisition_succeeds(layout: ProjectLayout) -> None:
    start = time.time() + 1.5
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", _ACQUIRE, str(layout.root), str(start)],
            stdout=subprocess.PIPE,
            text=True,
        )
        for _ in range(6)
    ]
    outcomes = [process.communicate(timeout=60)[0].strip() for process in processes]

    assert sorted(outcomes) == ["acquired"] + ["held"] * 5


_HOLD_MUTEX = textwrap.dedent(
    """
    import sys, time
    from pathlib import Path
    from sinsekvo.persistence.lock import state_mutex
    with state_mutex(Path(sys.argv[1])):
        print("locked", flush=True)
        time.sleep(float(sys.argv[2]))
    """
)


def _hold_mutex(path: Path, seconds: float) -> subprocess.Popen[str]:
    process = subprocess.Popen(
        [sys.executable, "-c", _HOLD_MUTEX, str(path), str(seconds)],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "locked"
    return process


def test_second_process_waits_for_the_mutex(tmp_path: Path) -> None:
    path = tmp_path / "state.mutex"
    holder = _hold_mutex(path, 1.0)
    started = time.monotonic()

    with state_mutex(path, timeout=20):
        waited = time.monotonic() - started

    holder.wait(timeout=30)
    assert waited >= 0.5


def test_mutex_busy_after_timeout(tmp_path: Path) -> None:
    path = tmp_path / "state.mutex"
    holder = _hold_mutex(path, 5.0)
    try:
        with pytest.raises(LockConflictError) as caught, state_mutex(path, timeout=0.3):
            pass
        assert caught.value.code == "lock.busy"
        assert caught.value.exit_code == 5
    finally:
        holder.kill()
        holder.wait(timeout=30)


def test_mutex_is_free_after_the_holder_exits(tmp_path: Path) -> None:
    path = tmp_path / "state.mutex"
    holder = _hold_mutex(path, 60.0)
    holder.kill()
    holder.wait(timeout=30)

    with state_mutex(path, timeout=1):
        pass


def test_command_lock_without_a_plan(layout: ProjectLayout) -> None:
    with command_lock(layout, plan_id=None, command="update", at=MOMENT):
        document = json.loads(_lock_bytes(layout))

    assert document["kind"] == "command"
    assert document["command"] == "update"
    assert document["planId"] is None
    assert document["owner"]["pid"] == os.getpid()
    assert document["createdByPid"] == os.getpid()
    assert not (layout.runtime_dir / "repository.lock").exists()


def test_conflict_with_a_command_that_has_no_plan(layout: ProjectLayout) -> None:
    with command_lock(layout, plan_id=None, command="update", at=MOMENT):
        before = _lock_bytes(layout)
        with pytest.raises(LockConflictError) as caught:
            acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
        after = _lock_bytes(layout)

    assert caught.value.code == "lock.held"
    assert caught.value.exit_code == 5
    assert "held by `sinsekvo update` (lock" in caught.value.message
    assert "for plan" not in caught.value.message
    assert before == after


def test_run_lock_needs_a_plan(layout: ProjectLayout) -> None:
    credentials = new_run_credentials()

    with pytest.raises(ValueError, match="belongs to a plan"):
        acquire(
            layout,
            kind="run",
            plan_id=None,
            command="run start",
            at=MOMENT,
            run_id=credentials.run_id,
            token=credentials.token,
        )

"""Lock ownership: process liveness, classification, the guard and takeovers."""

import json
import os
import subprocess
import sys
import textwrap
import time
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import LockConflictError
from sinsekvo.persistence.liveness import process_exists
from sinsekvo.persistence.lock import (
    LockRecord,
    acquire,
    acquire_or_take_over,
    classify_owner,
    heartbeat,
    lock_guard,
    new_run_credentials,
    read_lock,
    release,
    take_over,
    verify_run_owner,
)
from sinsekvo.persistence.state import Route, RunRecord, save_state
from tests.fixtures.processes import dead_pid, living_process
from tests.fixtures.runtime import DIGEST, MOMENT, approved_state, runtime_paths


@pytest.fixture
def layout(tmp_path: Path) -> ProjectLayout:
    layout = ProjectLayout(tmp_path)
    layout.runtime_dir.mkdir(parents=True)
    return layout


def _lock_path(layout: ProjectLayout) -> Path:
    return layout.runtime_dir / "repository.lock"


def _rewrite(layout: ProjectLayout, **changes: Any) -> None:
    """Edit members of the lock file; ``owner_pid``, ``created_by_pid``, ``host``, dates."""
    document = json.loads(_lock_path(layout).read_text())
    if "owner_pid" in changes:
        document["owner"]["pid"] = changes["owner_pid"]
    if "created_by_pid" in changes:
        document["createdByPid"] = changes["created_by_pid"]
    if "host" in changes:
        document["owner"]["host"] = changes["host"]
    if "at" in changes:
        document["acquiredAt"] = document["heartbeatAt"] = changes["at"]
    _lock_path(layout).write_text(json.dumps(document, indent=2) + "\n")


def _run_lock(layout: ProjectLayout, owner_pid: int | None = None) -> LockRecord:
    credentials = new_run_credentials()
    return acquire(
        layout,
        kind="run",
        plan_id="demo",
        command="run start",
        at=MOMENT,
        run_id=credentials.run_id,
        token=credentials.token,
        owner_pid=owner_pid,
    )


def _record_run(layout: ProjectLayout, run_id: str, *, ended: bool) -> None:
    """Persist a state of plan ``demo`` that records ``run_id``, active or ended."""
    paths = runtime_paths(layout.root)
    state = approved_state()
    record = RunRecord(
        run_id=run_id,
        started_at="2026-12-03T10:00:00Z",
        ended_at="2026-12-03T11:00:00Z" if ended else None,
        end_reason="paused" if ended else None,
        config_digest=DIGEST,
        routing={"apply": Route(worker="sinsekvo-apply", model="opus", effort="medium")},
        assets_digest=None,
        skill_versions={},
        acknowledged_provenance=None,
    )
    state.runs = [record]
    state.run = None if ended else record.model_copy(deep=True)
    save_state(paths, state)


def _verdict(layout: ProjectLayout) -> str:
    return classify_owner(layout, read_lock(layout)).verdict


# Liveness


def test_living_process_exists() -> None:
    with living_process() as pid:
        assert process_exists(pid)
    assert process_exists(os.getpid())


def test_reaped_child_is_gone() -> None:
    assert not process_exists(dead_pid())


def test_process_of_another_user_exists() -> None:
    with mock.patch("os.kill", side_effect=PermissionError):
        assert process_exists(1)


def test_process_id_below_one_is_refused() -> None:
    with pytest.raises(ValueError):
        process_exists(0)


# Ownership and heartbeat metadata


def test_owner_process_of_a_run_is_recorded(layout: ProjectLayout) -> None:
    record = _run_lock(layout, owner_pid=4242)
    document = json.loads(_lock_path(layout).read_text())

    assert document["owner"]["pid"] == 4242
    assert document["createdByPid"] == os.getpid()
    assert record.owner.pid == 4242


def test_command_lock_records_its_own_process(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    document = json.loads(_lock_path(layout).read_text())

    assert document["owner"]["pid"] == document["createdByPid"] == os.getpid()


def test_command_lock_takes_no_owner_process(layout: ProjectLayout) -> None:
    with pytest.raises(ValueError):
        acquire(
            layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT, owner_pid=1
        )


# Classification, one test per row of the table


def test_unreadable_lock_is_ambiguous(layout: ProjectLayout) -> None:
    _lock_path(layout).write_bytes(b"garbage")
    assert _verdict(layout) == "ambiguous"


def test_lock_from_another_host_is_ambiguous(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    _rewrite(layout, host="elsewhere.example", owner_pid=dead_pid())
    assert _verdict(layout) == "ambiguous"


def test_command_lock_by_its_process(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    assert _verdict(layout) == "live"
    _rewrite(layout, owner_pid=dead_pid())
    assert _verdict(layout) == "inactive"
    _rewrite(layout, owner_pid=None)
    assert _verdict(layout) == "ambiguous"


def test_run_recorded_as_ended_is_inactive(layout: ProjectLayout) -> None:
    with living_process() as pid:
        record = _run_lock(layout, owner_pid=pid)
        _record_run(layout, record.run_id or "", ended=True)
        assert _verdict(layout) == "inactive"


def test_run_that_never_started_by_its_creator(layout: ProjectLayout) -> None:
    with living_process() as owner:
        _run_lock(layout, owner_pid=owner)
        assert _verdict(layout) == "live"
        _rewrite(layout, created_by_pid=dead_pid())
        classified = classify_owner(layout, read_lock(layout))
        assert classified.verdict == "inactive"
        assert "never started" in classified.reason
        _rewrite(layout, created_by_pid=None)
        assert _verdict(layout) == "ambiguous"


def test_active_run_by_its_owner_process(layout: ProjectLayout) -> None:
    with living_process() as owner:
        record = _run_lock(layout, owner_pid=owner)
        _record_run(layout, record.run_id or "", ended=False)
        assert _verdict(layout) == "live"
    _rewrite(layout, owner_pid=dead_pid())
    assert _verdict(layout) == "inactive"
    _rewrite(layout, owner_pid=None)
    assert _verdict(layout) == "ambiguous"


def test_unreadable_state_of_the_run(layout: ProjectLayout) -> None:
    _run_lock(layout, owner_pid=dead_pid())
    paths = runtime_paths(layout.root)
    paths.state.write_bytes(b"not json")
    assert _verdict(layout) == "inactive"
    with living_process() as owner:
        _rewrite(layout, owner_pid=owner)
        assert _verdict(layout) == "ambiguous"
    _rewrite(layout, owner_pid=None)
    assert _verdict(layout) == "ambiguous"


def test_week_old_heartbeat_changes_no_verdict(layout: ProjectLayout) -> None:
    with living_process() as owner:
        record = _run_lock(layout, owner_pid=owner)
        _record_run(layout, record.run_id or "", ended=False)
        _rewrite(layout, at="2026-11-26T10:00:00Z")
        assert _verdict(layout) == "live"
        _rewrite(layout, owner_pid=None)
        assert _verdict(layout) == "ambiguous"


# Conflicts of a command that does not take over


def test_conflict_codes_follow_the_verdict(layout: ProjectLayout) -> None:
    record = _run_lock(layout, owner_pid=dead_pid())
    _record_run(layout, record.run_id or "", ended=False)
    before = _lock_path(layout).read_bytes()

    with pytest.raises(LockConflictError) as abandoned:
        acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    assert abandoned.value.code == "lock.abandoned"
    assert "sinsekvo run recover demo" in (abandoned.value.remediation or "")

    _rewrite(layout, owner_pid=None)
    with pytest.raises(LockConflictError) as ambiguous:
        acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    assert ambiguous.value.code == "lock.ownership_ambiguous"
    assert f"--take-over-lock {record.lock_id}" in (ambiguous.value.remediation or "")
    assert record.lock_id in ambiguous.value.message
    _rewrite(layout, owner_pid=json.loads(before)["owner"]["pid"])
    assert _lock_path(layout).read_bytes() == before


# Takeover


def test_inactive_lock_is_taken_over(layout: ProjectLayout) -> None:
    old = _run_lock(layout, owner_pid=dead_pid())
    _record_run(layout, old.run_id or "", ended=False)

    acquired = acquire_or_take_over(
        layout, kind="command", plan_id="demo", command="run recover", at=MOMENT
    )

    assert acquired.replaced is not None
    assert acquired.replaced.lock_id == old.lock_id
    assert read_lock(layout).record == acquired.record


def test_live_lock_is_never_taken_over(layout: ProjectLayout) -> None:
    with living_process() as owner:
        old = _run_lock(layout, owner_pid=owner)
        _record_run(layout, old.run_id or "", ended=False)
        before = _lock_path(layout).read_bytes()
        for confirmation in (None, old.lock_id):
            with pytest.raises(LockConflictError) as caught:
                acquire_or_take_over(
                    layout,
                    kind="command",
                    plan_id="demo",
                    command="run recover",
                    at=MOMENT,
                    take_over_lock=confirmation,
                )
            assert caught.value.code == "lock.held"
        assert _lock_path(layout).read_bytes() == before


def test_ambiguous_lock_needs_its_exact_id(layout: ProjectLayout) -> None:
    old = _run_lock(layout, owner_pid=None)
    _record_run(layout, old.run_id or "", ended=False)
    before = _lock_path(layout).read_bytes()

    with pytest.raises(LockConflictError) as blocked:
        acquire_or_take_over(layout, kind="command", plan_id="demo", command="x", at=MOMENT)
    assert blocked.value.code == "lock.ownership_ambiguous"
    with pytest.raises(LockConflictError) as wrong:
        acquire_or_take_over(
            layout, kind="command", plan_id="demo", command="x", at=MOMENT, take_over_lock="other"
        )
    assert wrong.value.code == "lock.ownership_ambiguous"
    assert _lock_path(layout).read_bytes() == before

    acquired = acquire_or_take_over(
        layout, kind="command", plan_id="demo", command="x", at=MOMENT, take_over_lock=old.lock_id
    )
    assert acquired.replaced == old


def test_unreadable_lock_cannot_be_taken_over(layout: ProjectLayout) -> None:
    _lock_path(layout).write_bytes(b"garbage")

    with pytest.raises(LockConflictError) as caught:
        acquire_or_take_over(layout, kind="command", plan_id="demo", command="x", at=MOMENT)

    assert caught.value.code == "lock.ownership_ambiguous"
    assert "by hand" in (caught.value.remediation or "")
    assert _lock_path(layout).read_bytes() == b"garbage"


def test_lock_replaced_before_the_takeover(layout: ProjectLayout) -> None:
    old = _run_lock(layout, owner_pid=dead_pid())
    _record_run(layout, old.run_id or "", ended=False)
    _lock_path(layout).unlink()
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    before = _lock_path(layout).read_bytes()

    with pytest.raises(LockConflictError) as caught:
        take_over(layout, old.lock_id, old.model_copy(update={"lock_id": "x"}), confirmed=True)

    assert caught.value.code == "lock.held"
    assert _lock_path(layout).read_bytes() == before


def test_late_release_and_heartbeat_leave_the_new_lock(layout: ProjectLayout) -> None:
    credentials = new_run_credentials()
    old = acquire(
        layout,
        kind="run",
        plan_id="demo",
        command="run start",
        at=MOMENT,
        run_id=credentials.run_id,
        token=credentials.token,
        owner_pid=dead_pid(),
    )
    _record_run(layout, old.run_id or "", ended=False)
    acquire_or_take_over(layout, kind="command", plan_id="demo", command="run recover", at=MOMENT)
    after_takeover = _lock_path(layout).read_bytes()

    assert release(layout, old) is False
    with pytest.raises(LockConflictError) as beat:
        heartbeat(layout, old, MOMENT + timedelta(minutes=1))
    assert beat.value.code == "lock.not_owner"
    with pytest.raises(LockConflictError) as owner:
        verify_run_owner(layout, plan_id="demo", run_id=credentials.run_id, token=credentials.token)
    assert owner.value.code == "lock.not_owner"
    assert _lock_path(layout).read_bytes() == after_takeover


def test_guard_excludes_a_second_holder(layout: ProjectLayout) -> None:
    with lock_guard(layout):
        holder = subprocess.run(
            [
                sys.executable,
                "-c",
                textwrap.dedent(
                    """
                    import sys
                    from pathlib import Path
                    from sinsekvo.core.paths import ProjectLayout
                    from sinsekvo.errors import LockConflictError
                    from sinsekvo.persistence.lock import lock_guard
                    try:
                        with lock_guard(ProjectLayout(Path(sys.argv[1])), timeout=0.3):
                            print("entered")
                    except LockConflictError as error:
                        print(error.code)
                    """
                ),
                str(layout.root),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    assert holder.stdout.strip() == "lock.busy"
    assert list(layout.runtime_dir.iterdir()) == []


_TAKE_OVER = textwrap.dedent(
    """
    import sys, time
    from datetime import UTC, datetime
    from pathlib import Path
    from sinsekvo.core.paths import ProjectLayout
    from sinsekvo.errors import LockConflictError
    from sinsekvo.persistence.lock import acquire_or_take_over
    start = float(sys.argv[2])
    while time.time() < start:
        pass
    try:
        acquire_or_take_over(ProjectLayout(Path(sys.argv[1])), kind="command", plan_id="demo",
                             command="run recover", at=datetime.now(UTC).replace(microsecond=0))
    except LockConflictError:
        print("refused")
    else:
        print("acquired")
        time.sleep(2)
    """
)


def test_exactly_one_concurrent_takeover_succeeds(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id="demo", command="plan approve", at=MOMENT)
    _rewrite(layout, owner_pid=dead_pid())
    start = time.time() + 1.5
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", _TAKE_OVER, str(layout.root), str(start)],
            stdout=subprocess.PIPE,
            text=True,
        )
        for _ in range(6)
    ]
    outcomes = [process.communicate(timeout=60)[0].strip() for process in processes]

    assert sorted(outcomes) == ["acquired"] + ["refused"] * 5


def test_abandoned_lock_without_a_plan_is_taken_over(layout: ProjectLayout) -> None:
    acquire(layout, kind="command", plan_id=None, command="update", at=MOMENT)
    _rewrite(layout, owner_pid=dead_pid())
    state = read_lock(layout)

    assert classify_owner(layout, state).verdict == "inactive"
    acquired = acquire_or_take_over(
        layout, kind="command", plan_id=None, command="update", at=MOMENT
    )
    assert acquired.replaced is not None
    assert acquired.replaced.plan_id is None
    assert acquired.record.command == "update"
    release(layout, acquired.record)


def test_conflict_with_an_abandoned_lock_without_a_plan_keeps_the_placeholder(
    layout: ProjectLayout,
) -> None:
    acquire(layout, kind="command", plan_id=None, command="update", at=MOMENT)
    _rewrite(layout, owner_pid=dead_pid())

    with pytest.raises(LockConflictError) as caught:
        acquire(layout, kind="command", plan_id="demo", command="archive", at=MOMENT)

    assert caught.value.code == "lock.abandoned"
    assert caught.value.remediation is not None
    assert "`sinsekvo run recover <plan-id>`" in caught.value.remediation
    assert "None" not in caught.value.message

"""The repository lock, run tokens and the per-plan state mutex.

The repository lock ``sinsekvo/.runtime/repository.lock`` proves ownership
across processes. It is published complete with a hard link, so two
acquisitions cannot both succeed and nobody ever reads it half-written. A
``command`` lock lives as long as one command; a ``run`` lock lives until the
run is paused, released or invalidated. A lock is never removed or replaced
because it is old: only its holder removes it, or a takeover after the
owner was proven inactive (or the caller confirmed an ambiguous owner).

Every command that changes or removes the lock file does so inside
:func:`lock_guard`, an ``flock`` on the runtime directory. A takeover re-reads
and re-classifies the lock inside it, so a late release or heartbeat of the
former owner can never remove or overwrite its successor.

The state mutex serializes the commands of one run, which all present the
same token, with ``fcntl.flock`` on a persistent file. The kernel releases it
when its process ends, so it can never be left behind.
"""

import contextlib
import fcntl
import getpass
import hmac
import json
import os
import secrets
import socket
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import Field, ValidationError

from sinsekvo.core.atomic import atomic_write_bytes, create_exclusive_bytes
from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.fields import Sha256Value, Timestamp
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import LockConflictError, SinsekvoError
from sinsekvo.persistence.liveness import process_exists
from sinsekvo.persistence.records import RuntimeRecord
from sinsekvo.persistence.runtime import (
    RuntimePaths,
    repository_lock_path,
    require_runtime_directory,
)
from sinsekvo.persistence.state import PlanState, load_state

LOCK_SCHEMA_VERSION: Final = 1
LOCK_HELD = "lock.held"
LOCK_NOT_OWNER = "lock.not_owner"
LOCK_BUSY = "lock.busy"
LOCK_OWNERSHIP_AMBIGUOUS = "lock.ownership_ambiguous"
LOCK_ABANDONED = "lock.abandoned"

MUTEX_TIMEOUT_SECONDS = 30.0
MUTEX_POLL_SECONDS = 0.05

LockKind = Literal["run", "command"]
Verdict = Literal["live", "inactive", "ambiguous"]


class Owner(RuntimeRecord):
    """Who holds the lock; ``pid`` is the process whose life the lock follows, if known."""

    host: str
    user: str
    pid: int | None = Field(ge=1)


class LockRecord(RuntimeRecord):
    """The content of the lock file. The run token itself is never stored."""

    schema_version: Literal[1]
    lock_id: str
    kind: LockKind
    plan_id: str | None
    command: str
    run_id: str | None
    token_digest: Sha256Value | None
    created_by_pid: int | None = Field(ge=1)
    owner: Owner
    acquired_at: Timestamp
    heartbeat_at: Timestamp


@dataclass(frozen=True)
class RunCredentials:
    """What ``run start`` hands out once: the run ID and its secret token."""

    run_id: str
    token: str


def new_run_credentials() -> RunCredentials:
    return RunCredentials(run_id=str(uuid.uuid4()), token=secrets.token_urlsafe(32))


def token_digest(token: str) -> str:
    return sha256_digest(token.encode("utf-8"))


def _owner(pid: int | None) -> Owner:
    try:
        user = getpass.getuser()
    except (KeyError, OSError):
        user = str(os.getuid())
    return Owner(host=socket.gethostname(), user=user, pid=pid)


def _serialize(record: LockRecord) -> bytes:
    return (json.dumps(record.model_dump(mode="json", by_alias=True), indent=2) + "\n").encode()


@dataclass(frozen=True)
class LockState:
    """What the lock path holds: nothing, a readable record, or something unreadable."""

    present: bool
    record: LockRecord | None


def read_lock(layout: ProjectLayout) -> LockState:
    """The current lock; a file that cannot be read as a lock still counts as held."""
    path = repository_lock_path(layout)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return LockState(present=path.is_symlink(), record=None)
    except OSError:
        return LockState(present=True, record=None)
    try:
        return LockState(present=True, record=LockRecord.model_validate_json(raw))
    except ValidationError:
        return LockState(present=True, record=None)


def lock_subject(record: LockRecord) -> str:
    """What the lock was taken for: a run or command of a plan, or a command alone."""
    if record.kind == "run":
        return f"run {record.run_id} of plan `{record.plan_id}`"
    if record.plan_id is None:
        return f"`sinsekvo {record.command}`"
    return f"`sinsekvo {record.command}` for plan `{record.plan_id}`"


def describe_holder(state: LockState) -> str:
    """Who holds the lock, for messages."""
    record = state.record
    if record is None:
        return "an unknown owner (the lock file cannot be read)"
    holder = lock_subject(record)
    process = "" if record.owner.pid is None else f", process {record.owner.pid}"
    return (
        f"{holder} (lock {record.lock_id}) on {record.owner.host} as {record.owner.user}"
        f"{process}, acquired at {record.acquired_at}, last heartbeat at {record.heartbeat_at}"
    )


@dataclass(frozen=True)
class Ownership:
    """Whether the lock's owner is alive, conclusively gone, or cannot be told."""

    verdict: Verdict
    reason: str


def _by_process(pid: int | None, what: str) -> Ownership:
    if pid is None:
        return Ownership("ambiguous", f"the lock names no {what}")
    if process_exists(pid):
        return Ownership("live", f"the {what} {pid} is running")
    return Ownership("inactive", f"the {what} {pid} no longer exists")


def _plan_state(layout: ProjectLayout, plan_id: str) -> tuple[bool, PlanState | None]:
    """The state of the lock's plan, read without writing; ``False`` if it cannot be read."""
    try:
        return True, load_state(RuntimePaths.for_plan(layout, plan_id))
    except SinsekvoError:
        return False, None


def classify_owner(layout: ProjectLayout, state: LockState) -> Ownership:
    """Classify the owner of an existing lock from recorded facts only.

    Heartbeat and acquisition times are not inputs: a lock is never judged by
    its age.
    """
    record = state.record
    if record is None:
        return Ownership("ambiguous", "the lock file cannot be read")
    if record.owner.host != socket.gethostname():
        return Ownership("ambiguous", f"the lock was taken on another host, {record.owner.host}")
    if record.kind == "command" or record.plan_id is None:
        return _by_process(record.owner.pid, "owner process")
    readable, plan_state = _plan_state(layout, record.plan_id)
    if not readable:
        if record.owner.pid is not None and not process_exists(record.owner.pid):
            return Ownership("inactive", f"the owner process {record.owner.pid} no longer exists")
        return Ownership("ambiguous", f"the state of plan `{record.plan_id}` cannot be read")
    runs = [] if plan_state is None else plan_state.runs
    entry = next((run for run in runs if run.run_id == record.run_id), None)
    if entry is not None and entry.ended_at is not None:
        return Ownership("inactive", f"the state records run {record.run_id} as ended")
    active = plan_state.run if plan_state is not None else None
    if entry is None and (active is None or active.run_id != record.run_id):
        verdict = _by_process(record.created_by_pid, "process that created it")
        return Ownership(verdict.verdict, f"run {record.run_id} never started: {verdict.reason}")
    return _by_process(record.owner.pid, "owner process")


def _judge(layout: ProjectLayout, state: LockState, owner_pid: int | None) -> Ownership:
    """The classification as the caller may act on it.

    A run lock owned by the caller's own process whose ``run start`` has exited
    is ambiguous to that caller: the token may never have been printed, so the
    caller cannot tell its own interrupted start from a run it still drives,
    and only an explicit ``--take-over-lock`` resolves it.
    """
    ownership = classify_owner(layout, state)
    record = state.record
    if (
        ownership.verdict == "live"
        and owner_pid is not None
        and record is not None
        and record.kind == "run"
        and record.owner.pid == owner_pid
        and record.created_by_pid is not None
        and not process_exists(record.created_by_pid)
    ):
        return Ownership(
            "ambiguous",
            f"the lock is owned by this caller's process {owner_pid}, and the `run start` that "
            "created it has exited; its run token may never have been printed",
        )
    return ownership


def conflict_error(
    layout: ProjectLayout, state: LockState, ownership: Ownership
) -> LockConflictError:
    """The error for a lock that is in the way, by the liveness of its owner."""
    path = layout.relative(repository_lock_path(layout))
    holder = describe_holder(state)
    record = state.record
    plan = "<plan-id>" if record is None or record.plan_id is None else record.plan_id
    if ownership.verdict == "live":
        return LockConflictError(
            f"the repository lock is held by {holder}; {ownership.reason}",
            code=LOCK_HELD,
            remediation=(
                "wait until the holder pauses or releases its run; Sinsekvo never takes over a "
                f"lock whose owner is alive (lock file: {path})"
            ),
        )
    if ownership.verdict == "inactive":
        return LockConflictError(
            f"the repository lock was left by {holder}; {ownership.reason}",
            code=LOCK_ABANDONED,
            remediation=(
                f"run `sinsekvo run recover {plan}` or invoke Apply again "
                f"(`sinsekvo run start {plan}`), which take over an abandoned lock"
            ),
        )
    if record is None:
        remediation = (
            f"the lock has no readable ID, so only a human can resolve it: remove {path} by hand "
            "once you are sure no Sinsekvo command is running"
        )
    else:
        remediation = (
            "confirm that the holder is gone, then pass "
            f"`--take-over-lock {record.lock_id}` to `sinsekvo run recover {plan}` or "
            f"`sinsekvo run start {plan}`"
        )
    return LockConflictError(
        f"the repository lock is held by {holder} and its ownership cannot be established: "
        f"{ownership.reason}",
        code=LOCK_OWNERSHIP_AMBIGUOUS,
        remediation=remediation,
    )


@contextlib.contextmanager
def _flock(descriptor: int, *, timeout: float, interval: float, message: str) -> Iterator[None]:
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError as error:
            if time.monotonic() >= deadline:
                raise LockConflictError(
                    message, code=LOCK_BUSY, remediation="wait for the other command, then retry"
                ) from error
            time.sleep(interval)
    try:
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)


@contextlib.contextmanager
def lock_guard(
    layout: ProjectLayout,
    *,
    timeout: float = MUTEX_TIMEOUT_SECONDS,
    interval: float = MUTEX_POLL_SECONDS,
) -> Iterator[None]:
    """The critical section of every change and removal of the lock file.

    It is an ``flock`` on a read-only descriptor of the runtime directory: no
    file is created for it, and the kernel releases it when its process ends.
    """
    descriptor = os.open(require_runtime_directory(layout), os.O_RDONLY)
    try:
        with _flock(
            descriptor,
            timeout=timeout,
            interval=interval,
            message=f"another Sinsekvo command is changing the repository lock after {timeout:g} "
            "seconds",
        ):
            yield
    finally:
        os.close(descriptor)


def _new_record(
    layout: ProjectLayout,
    *,
    kind: LockKind,
    plan_id: str | None,
    command: str,
    at: datetime,
    run_id: str | None,
    token: str | None,
    owner_pid: int | None,
) -> LockRecord:
    if plan_id is not None:
        validate_plan_id(plan_id)
    require_runtime_directory(layout)
    if (kind == "run") != (run_id is not None and token is not None):
        raise ValueError("a run lock needs a run ID and token, and only a run lock has them")
    if kind == "run" and plan_id is None:
        raise ValueError("a run lock belongs to a plan")
    if kind == "command" and owner_pid is not None:
        raise ValueError("a command lock is owned by the command's own process")
    stamp = format_timestamp(at)
    own = os.getpid()
    return LockRecord(
        schema_version=LOCK_SCHEMA_VERSION,
        lock_id=str(uuid.uuid4()),
        kind=kind,
        plan_id=plan_id,
        command=command,
        run_id=run_id,
        token_digest=None if token is None else token_digest(token),
        created_by_pid=own,
        owner=_owner(own if kind == "command" else owner_pid),
        acquired_at=stamp,
        heartbeat_at=stamp,
    )


def _publish(layout: ProjectLayout, record: LockRecord) -> bool:
    """Create the lock file with ``record``; ``False`` if a lock already exists."""
    try:
        create_exclusive_bytes(repository_lock_path(layout), _serialize(record))
    except FileExistsError:
        return False
    return True


def acquire(
    layout: ProjectLayout,
    *,
    kind: LockKind,
    plan_id: str | None,
    command: str,
    at: datetime,
    run_id: str | None = None,
    token: str | None = None,
    owner_pid: int | None = None,
) -> LockRecord:
    """Create the lock or fail with the classified conflict; the runtime directory must exist.

    A ``command`` lock is owned by this process. A run lock is owned by
    ``owner_pid``, the long-lived process the caller names, or by nobody known.
    """
    record = _new_record(
        layout,
        kind=kind,
        plan_id=plan_id,
        command=command,
        at=at,
        run_id=run_id,
        token=token,
        owner_pid=owner_pid,
    )
    if not _publish(layout, record):
        state = read_lock(layout)
        raise conflict_error(layout, state, classify_owner(layout, state))
    return record


def take_over(
    layout: ProjectLayout,
    judged_lock_id: str,
    record: LockRecord,
    *,
    confirmed: bool,
    owner_pid: int | None = None,
) -> None:
    """Replace the judged lock with ``record`` inside the guard, or fail and change nothing.

    The lock must still carry ``judged_lock_id`` and still be ``inactive``, or
    ``ambiguous`` with ``confirmed``.
    """
    with lock_guard(layout):
        state = read_lock(layout)
        current = state.record
        if not state.present:
            if not _publish(layout, record):
                raced = read_lock(layout)
                raise conflict_error(layout, raced, classify_owner(layout, raced))
            return
        ownership = _judge(layout, state, owner_pid)
        if current is None or current.lock_id != judged_lock_id:
            raise LockConflictError(
                f"the repository lock changed before it could be taken over; it is now held by "
                f"{describe_holder(state)}",
                code=LOCK_HELD if ownership.verdict == "live" else LOCK_OWNERSHIP_AMBIGUOUS,
                remediation="run the command again to judge the current lock",
            )
        allowed = ownership.verdict == "inactive" or (
            ownership.verdict == "ambiguous" and confirmed
        )
        if not allowed:
            raise conflict_error(layout, state, ownership)
        repository_lock_path(layout).unlink()
        if not _publish(layout, record):
            raced = read_lock(layout)
            raise conflict_error(layout, raced, classify_owner(layout, raced))


@dataclass(frozen=True)
class Acquired:
    """The lock this command now holds and the lock it replaced, if it took one over."""

    record: LockRecord
    replaced: LockRecord | None


def acquire_or_take_over(
    layout: ProjectLayout,
    *,
    kind: LockKind,
    plan_id: str | None,
    command: str,
    at: datetime,
    run_id: str | None = None,
    token: str | None = None,
    owner_pid: int | None = None,
    take_over_lock: str | None = None,
) -> Acquired:
    """Acquire the lock, taking over an inactive one, or an ambiguous one named explicitly.

    ``take_over_lock`` confirms exactly one lock by its ID; it is refused for
    a live owner and for any other lock.
    """
    record = _new_record(
        layout,
        kind=kind,
        plan_id=plan_id,
        command=command,
        at=at,
        run_id=run_id,
        token=token,
        owner_pid=owner_pid,
    )
    if _publish(layout, record):
        return Acquired(record, None)
    state = read_lock(layout)
    ownership = _judge(layout, state, owner_pid)
    current = state.record
    if ownership.verdict == "live" or current is None:
        raise conflict_error(layout, state, ownership)
    if take_over_lock is not None and take_over_lock != current.lock_id:
        error = conflict_error(layout, state, ownership)
        raise LockConflictError(
            f"--take-over-lock names lock {take_over_lock}, but the repository lock is "
            f"{current.lock_id}: {error.message}",
            code=error.code,
            remediation=error.remediation,
        )
    if ownership.verdict == "ambiguous" and take_over_lock is None:
        raise conflict_error(layout, state, ownership)
    take_over(
        layout,
        current.lock_id,
        record,
        confirmed=take_over_lock is not None,
        owner_pid=owner_pid,
    )
    return Acquired(record, current)


def release(layout: ProjectLayout, record: LockRecord) -> bool:
    """Remove the lock if it is still exactly the one ``record`` describes."""
    with lock_guard(layout):
        current = read_lock(layout).record
        if current is None or current.lock_id != record.lock_id:
            return False
        repository_lock_path(layout).unlink(missing_ok=True)
        return True


@contextlib.contextmanager
def command_lock(
    layout: ProjectLayout, *, plan_id: str | None, command: str, at: datetime
) -> Iterator[LockRecord]:
    """Hold a ``command`` lock for the duration of the block, whatever its outcome."""
    record = acquire(layout, kind="command", plan_id=plan_id, command=command, at=at)
    try:
        yield record
    finally:
        release(layout, record)


def _not_owner(detail: str) -> LockConflictError:
    return LockConflictError(
        f"this command does not own the active run: {detail}",
        code=LOCK_NOT_OWNER,
        remediation="present the run ID and run token that `sinsekvo run start` printed",
    )


def require_run_lock(layout: ProjectLayout, *, plan_id: str, run_id: str) -> LockRecord:
    """The run lock of ``run_id`` for ``plan_id``; read-only commands present no token."""
    state = read_lock(layout)
    record = state.record
    if not state.present:
        raise _not_owner("no lock exists")
    if record is None or record.kind != "run":
        raise _not_owner(f"the lock is held by {describe_holder(state)}")
    if record.plan_id != plan_id or record.run_id != run_id:
        raise _not_owner(f"the lock is held by {describe_holder(state)}")
    return record


def verify_run_owner(layout: ProjectLayout, *, plan_id: str, run_id: str, token: str) -> LockRecord:
    """The run lock, if ``run_id`` and ``token`` match it; ``lock.not_owner`` otherwise."""
    record = require_run_lock(layout, plan_id=plan_id, run_id=run_id)
    expected = record.token_digest or ""
    if not hmac.compare_digest(expected, token_digest(token)):
        raise _not_owner("the run token does not match")
    return record


def heartbeat(layout: ProjectLayout, record: LockRecord, at: datetime) -> LockRecord:
    """Rewrite ``heartbeatAt`` in place if the lock is still ``record``'s; the path stays."""
    updated = record.model_copy(update={"heartbeat_at": format_timestamp(at)})
    with lock_guard(layout):
        current = read_lock(layout).record
        if current is None or current.lock_id != record.lock_id:
            raise _not_owner("the lock was replaced")
        atomic_write_bytes(repository_lock_path(layout), _serialize(updated))
    return updated


@contextlib.contextmanager
def plan_mutex(paths: RuntimePaths) -> Iterator[None]:
    """The state mutex of a plan that has a runtime directory; nothing to hold otherwise.

    A command that took a lock over holds it while it changes the state, so a
    transition of the former run that is still in flight finishes first.
    """
    if not paths.directory.is_dir():
        yield
        return
    with state_mutex(paths.mutex):
        yield


@contextlib.contextmanager
def state_mutex(
    path: Path,
    *,
    timeout: float = MUTEX_TIMEOUT_SECONDS,
    interval: float = MUTEX_POLL_SECONDS,
) -> Iterator[None]:
    """Hold an exclusive ``flock`` on ``path``, waiting up to ``timeout`` seconds."""
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        with _flock(
            descriptor,
            timeout=timeout,
            interval=interval,
            message=f"another Sinsekvo command of this run is still changing the state after "
            f"{timeout:g} seconds",
        ):
            yield
    finally:
        os.close(descriptor)

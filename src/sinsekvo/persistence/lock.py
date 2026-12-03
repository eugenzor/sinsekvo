"""The repository lock, run tokens and the per-plan state mutex.

The repository lock ``sinsekvo/.runtime/repository.lock`` proves ownership
across processes. It is published complete with a hard link, so two
acquisitions cannot both succeed and nobody ever reads it half-written. A
``command`` lock lives as long as one command; a ``run`` lock lives until the
run is paused, released or invalidated. A lock is never removed or replaced
because it is old: only its holder removes it.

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

from pydantic import ValidationError

from sinsekvo.core.atomic import atomic_write_bytes, create_exclusive_bytes
from sinsekvo.core.clock import format_timestamp
from sinsekvo.core.fields import Sha256Value, Timestamp
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import LockConflictError
from sinsekvo.persistence.records import RuntimeRecord
from sinsekvo.persistence.runtime import repository_lock_path, require_runtime_directory

LOCK_SCHEMA_VERSION: Final = 1
LOCK_HELD = "lock.held"
LOCK_NOT_OWNER = "lock.not_owner"
LOCK_BUSY = "lock.busy"

MUTEX_TIMEOUT_SECONDS = 30.0
MUTEX_POLL_SECONDS = 0.05

LockKind = Literal["run", "command"]


class Owner(RuntimeRecord):
    host: str
    user: str


class LockRecord(RuntimeRecord):
    """The content of the lock file. The run token itself is never stored."""

    schema_version: Literal[1]
    lock_id: str
    kind: LockKind
    plan_id: str
    command: str
    run_id: str | None
    token_digest: Sha256Value | None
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


def _owner() -> Owner:
    try:
        user = getpass.getuser()
    except (KeyError, OSError):
        user = str(os.getuid())
    return Owner(host=socket.gethostname(), user=user)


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


def describe_holder(state: LockState) -> str:
    """Who holds the lock, for messages."""
    record = state.record
    if record is None:
        return "an unknown owner (the lock file cannot be read)"
    holder = (
        f"run {record.run_id} of plan `{record.plan_id}`"
        if record.kind == "run"
        else f"`sinsekvo {record.command}` for plan `{record.plan_id}`"
    )
    return (
        f"{holder} on {record.owner.host} as {record.owner.user}, acquired at "
        f"{record.acquired_at}, last heartbeat at {record.heartbeat_at}"
    )


def _held_error(state: LockState, layout: ProjectLayout) -> LockConflictError:
    return LockConflictError(
        f"the repository lock is held by {describe_holder(state)}",
        code=LOCK_HELD,
        remediation=(
            "wait until the holder pauses or releases its run; Sinsekvo never takes over a "
            f"lock because it is old (lock file: {layout.relative(repository_lock_path(layout))})"
        ),
    )


def acquire(
    layout: ProjectLayout,
    *,
    kind: LockKind,
    plan_id: str,
    command: str,
    at: datetime,
    run_id: str | None = None,
    token: str | None = None,
) -> LockRecord:
    """Create the lock or fail with ``lock.held``; the runtime directory must exist."""
    validate_plan_id(plan_id)
    require_runtime_directory(layout)
    if (kind == "run") != (run_id is not None and token is not None):
        raise ValueError("a run lock needs a run ID and token, and only a run lock has them")
    stamp = format_timestamp(at)
    record = LockRecord(
        schema_version=LOCK_SCHEMA_VERSION,
        lock_id=str(uuid.uuid4()),
        kind=kind,
        plan_id=plan_id,
        command=command,
        run_id=run_id,
        token_digest=None if token is None else token_digest(token),
        owner=_owner(),
        acquired_at=stamp,
        heartbeat_at=stamp,
    )
    try:
        create_exclusive_bytes(repository_lock_path(layout), _serialize(record))
    except FileExistsError as error:
        raise _held_error(read_lock(layout), layout) from error
    return record


def release(layout: ProjectLayout, record: LockRecord) -> bool:
    """Remove the lock if it is still exactly the one ``record`` describes."""
    current = read_lock(layout).record
    if current is None or current.lock_id != record.lock_id:
        return False
    repository_lock_path(layout).unlink(missing_ok=True)
    return True


@contextlib.contextmanager
def command_lock(
    layout: ProjectLayout, *, plan_id: str, command: str, at: datetime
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
    """Rewrite ``heartbeatAt`` in place; the lock path exists throughout."""
    updated = record.model_copy(update={"heartbeat_at": format_timestamp(at)})
    atomic_write_bytes(repository_lock_path(layout), _serialize(updated))
    return updated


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
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as error:
                if time.monotonic() >= deadline:
                    raise LockConflictError(
                        f"another Sinsekvo command of this run is still changing the state "
                        f"after {timeout:g} seconds",
                        code=LOCK_BUSY,
                        remediation="wait for the other command to finish, then retry",
                    ) from error
                time.sleep(interval)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)

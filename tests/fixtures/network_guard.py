"""A guard over every Python process a test starts: no network, and a record of each process.

The guard is a directory holding ``sitecustomize.py``, placed first on
``PYTHONPATH``. Every Python process started below the test (the command
line, the fake OpenSpec, the simulated agent's helpers) imports it at start
and installs an audit hook. The hook refuses each network operation of
Python's ``socket`` layer (connecting, sending to an address, resolving a
name) by appending it to a log and raising ``PermissionError``; reading the
local host name is not a network operation and stays allowed. Each process
also appends its ``sys.orig_argv`` to a second log. With ``observe`` set,
the hook further records every file a process opens and every program it
starts, which the entry-point tests use to show that a refused value never
became a path or an argument.
"""

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

ATTEMPTS_VARIABLE = "SINSEKVO_GUARD_ATTEMPTS"
PROCESSES_VARIABLE = "SINSEKVO_GUARD_PROCESSES"
OBSERVED_VARIABLE = "SINSEKVO_GUARD_OBSERVED"
PROGRAM = "sinsekvo"

# Audit events of network operations; see the audit events table of the Python documentation.
NETWORK_EVENTS = (
    "socket.connect",
    "socket.sendto",
    "socket.sendmsg",
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "socket.gethostbyaddr",
    "socket.getnameinfo",
    "http.client.connect",
    "urllib.Request",
)
OBSERVED_EVENTS = ("open", "subprocess.Popen", "os.exec", "os.posix_spawn", "os.spawn", "os.system")

SITECUSTOMIZE = f'''"""Installed by tests/fixtures/network_guard.py; see that module."""

import json
import os
import sys

_ATTEMPTS = os.environ.get({ATTEMPTS_VARIABLE!r})
_PROCESSES = os.environ.get({PROCESSES_VARIABLE!r})
_OBSERVED = os.environ.get({OBSERVED_VARIABLE!r})
_NETWORK = frozenset({NETWORK_EVENTS!r})
_OBSERVED_EVENTS = frozenset({OBSERVED_EVENTS!r})
_busy = False


def _append(path, record):
    global _busy
    _busy = True
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.write(json.dumps(record) + "\\n")
    finally:
        _busy = False


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, (list, tuple)):
        return [_text(item) for item in value]
    return str(value)


def _hook(event, args):
    if _busy:
        return
    if event in _NETWORK:
        if _ATTEMPTS:
            _append(_ATTEMPTS, {{"event": event, "args": _text(args), "argv": sys.orig_argv}})
        raise PermissionError("network access refused by the test guard: " + event)
    if _OBSERVED and event in _OBSERVED_EVENTS:
        _append(_OBSERVED, {{"event": event, "args": _text(args), "pid": os.getpid()}})


if _ATTEMPTS:
    sys.addaudithook(_hook)
    if _PROCESSES:
        _append(_PROCESSES, {{"argv": sys.orig_argv, "pid": os.getpid()}})
'''


def _read_lines(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@dataclass(frozen=True)
class NetworkGuard:
    """The guard's directory and its logs."""

    directory: Path

    @classmethod
    def create(cls, directory: Path) -> "NetworkGuard":
        directory.mkdir(parents=True)
        (directory / "site").mkdir()
        (directory / "site" / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
        return cls(directory)

    @property
    def attempts_log(self) -> Path:
        return self.directory / "attempts.jsonl"

    @property
    def processes_log(self) -> Path:
        return self.directory / "processes.jsonl"

    @property
    def observed_log(self) -> Path:
        return self.directory / "observed.jsonl"

    def environment(self, *, observe: bool = False) -> dict[str, str]:
        """The variables that put every child Python process under the guard."""
        existing = os.environ.get("PYTHONPATH")
        site = str(self.directory / "site")
        variables = {
            "PYTHONPATH": site if not existing else f"{site}{os.pathsep}{existing}",
            ATTEMPTS_VARIABLE: str(self.attempts_log),
            PROCESSES_VARIABLE: str(self.processes_log),
        }
        if observe:
            variables[OBSERVED_VARIABLE] = str(self.observed_log)
        return variables

    def activate(self, monkeypatch: pytest.MonkeyPatch, *, observe: bool = False) -> None:
        """Guard every process the test starts from now on."""
        for name, value in self.environment(observe=observe).items():
            monkeypatch.setenv(name, value)

    def attempts(self) -> list[dict[str, Any]]:
        """Every refused network operation, oldest first."""
        return _read_lines(self.attempts_log)

    def processes(self) -> list[list[str]]:
        """The ``sys.orig_argv`` of every guarded process, in start order."""
        return [entry["argv"] for entry in _read_lines(self.processes_log)]

    def observed(self) -> list[dict[str, Any]]:
        """Every file opened and program started by an observed process."""
        return _read_lines(self.observed_log)

    def sinsekvo_invocations(self) -> list[list[str]]:
        """The arguments of each ``python -m sinsekvo`` or ``sinsekvo`` process."""
        return [
            arguments
            for argv in self.processes()
            if (arguments := sinsekvo_arguments(argv)) is not None
        ]


def sinsekvo_arguments(argv: list[str]) -> list[str] | None:
    """The command-line arguments of a Sinsekvo process, or ``None`` for another program."""
    for index in range(len(argv) - 1):
        if argv[index] == "-m" and argv[index + 1] == PROGRAM:
            return argv[index + 2 :]
    if argv and Path(argv[0]).name == PROGRAM:
        return argv[1:]
    if len(argv) > 1 and Path(argv[1]).name == PROGRAM:
        return argv[2:]
    return None


def command_paths(
    invocations: Iterable[list[str]], commands: Iterable[tuple[str, ...]]
) -> set[tuple[str, ...]]:
    """The command of each invocation: the longest known path its leading words form."""
    known = sorted(set(commands), key=len, reverse=True)
    found: set[tuple[str, ...]] = set()
    for arguments in invocations:
        for path in known:
            if tuple(arguments[: len(path)]) == path:
                found.add(path)
                break
    return found


def leaf_commands(tree: Mapping[tuple[str, ...], Any]) -> set[tuple[str, ...]]:
    """The paths of the command tree that are commands, not groups."""
    return {path for path, spec in tree.items() if path and not spec.group}

"""Execution of external programs from argument arrays, never through a shell."""

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError

DEFAULT_TIMEOUT_SECONDS = 60.0


@dataclass(frozen=True)
class CommandResult:
    """The outcome of one external command."""

    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str


def _validate_argv(argv: Sequence[str]) -> tuple[str, ...]:
    if isinstance(argv, str) or not argv:
        raise InvalidInputError(
            "a command must be a non-empty array of arguments", code="command.invalid"
        )
    for argument in argv:
        if not isinstance(argument, str) or "\0" in argument:
            raise InvalidInputError(
                "command arguments must be strings without NUL bytes", code="command.invalid"
            )
    if not argv[0]:
        raise InvalidInputError("the executable name is empty", code="command.invalid")
    return tuple(argv)


def run_command(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    env: Mapping[str, str] | None = None,
) -> CommandResult:
    """Run ``argv`` in ``cwd`` and capture its output as UTF-8 text.

    Each element reaches the program as exactly one argument. A missing
    executable or an expired timeout is an incompatible environment.
    """
    arguments = _validate_argv(argv)
    try:
        completed = subprocess.run(
            arguments,
            cwd=cwd,
            env=None if env is None else dict(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
            check=False,
        )
    except (FileNotFoundError, NotADirectoryError, PermissionError) as error:
        raise IncompatibleEnvironmentError(
            f"executable {arguments[0]!r} could not be started: {error.strerror}",
            code="command.not_found",
        ) from error
    except subprocess.TimeoutExpired as error:
        raise IncompatibleEnvironmentError(
            f"command {arguments[0]!r} did not finish within {timeout:g} seconds",
            code="command.timeout",
        ) from error
    return CommandResult(
        argv=arguments,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )

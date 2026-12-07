"""Classified errors and the exit codes they map to."""

from enum import IntEnum
from typing import ClassVar


class ExitCode(IntEnum):
    """Process exit codes shared by every command."""

    SUCCESS = 0
    UNEXPECTED = 1
    INVALID_INPUT = 2
    BLOCKED = 3
    INCOMPATIBLE_ENVIRONMENT = 4
    LOCK_CONFLICT = 5
    APPROVAL_MISMATCH = 6


class SinsekvoError(Exception):
    """A failure that a command reports with a stable code and exit status.

    ``detail`` carries what an external program printed. It is shown on stderr
    only: it never becomes part of the message, a JSON document or a stored record.
    """

    exit_code: ClassVar[ExitCode] = ExitCode.UNEXPECTED
    default_code: ClassVar[str] = "error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        remediation: str | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.remediation = remediation
        self.detail = detail


class InvalidInputError(SinsekvoError):
    """Invalid arguments, identifiers, paths, configuration or plan content."""

    exit_code = ExitCode.INVALID_INPUT
    default_code = "invalid_input"


class BlockedError(SinsekvoError):
    """A gate failed or the observed state does not allow safe continuation."""

    exit_code = ExitCode.BLOCKED
    default_code = "blocked"


class ChangeNotFoundError(BlockedError):
    """An OpenSpec change that should exist is absent."""

    default_code = "openspec.change_not_found"


class IncompatibleEnvironmentError(SinsekvoError):
    """The repository or its tooling cannot support the requested operation."""

    exit_code = ExitCode.INCOMPATIBLE_ENVIRONMENT
    default_code = "incompatible_environment"


class LockConflictError(SinsekvoError):
    """Another runner owns the repository lock."""

    exit_code = ExitCode.LOCK_CONFLICT
    default_code = "lock_conflict"


class ApprovalMismatchError(SinsekvoError):
    """The plan content differs from the approved content."""

    exit_code = ExitCode.APPROVAL_MISMATCH
    default_code = "approval_mismatch"

"""Detection of the OpenSpec executable and structured reads of its state.

Everything here only reads. Commands run from the directory that contains the
OpenSpec root, with exact change identifiers.
"""

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from sinsekvo.config import SinsekvoConfig
from sinsekvo.core.identifiers import validate_change_id
from sinsekvo.core.paths import resolve_within
from sinsekvo.core.process import DEFAULT_TIMEOUT_SECONDS, CommandResult, run_command
from sinsekvo.errors import ChangeNotFoundError, IncompatibleEnvironmentError
from sinsekvo.openspec.compat import (
    SUPPORTED_RANGE,
    Compatibility,
    Version,
    classify,
    format_tested_releases,
)
from sinsekvo.openspec.models import (
    ApplyProgress,
    ChangeList,
    ChangeStatus,
    ChangeSummary,
    ValidationItem,
    ValidationReport,
    decode,
    malformed_response,
)

INSTALL_REMEDIATION = (
    "install OpenSpec with `npm install -g @fission-ai/openspec` or set "
    "`openspec.executable` in sinsekvo/config.yaml"
)
INIT_REMEDIATION = "run `openspec init` in the repository root"
DEFAULT_SCHEMA = "spec-driven"
CHANGE_ERROR_CODE = "change_error"


def _is_change_error(document: dict[str, Any]) -> bool:
    status = document.get("status")
    return isinstance(status, list) and any(
        isinstance(entry, dict) and entry.get("code") == CHANGE_ERROR_CODE for entry in status
    )


@dataclass(frozen=True)
class ActiveChanges:
    """The active changes together with the root OpenSpec resolved."""

    changes: tuple[ChangeSummary, ...]
    root: Path

    def names(self) -> frozenset[str]:
        return frozenset(change.name for change in self.changes)


class OpenSpecAdapter:
    """A read-only view of the OpenSpec installation used by one repository."""

    def __init__(
        self,
        *,
        root: Path,
        executable: str,
        openspec_root: str,
        schema: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._root = root
        self._executable = executable
        self._schema = schema
        self._timeout = timeout
        self.openspec_dir = resolve_within(root, openspec_root)
        self._resolved_executable: Path | None = None

    @classmethod
    def from_config(cls, root: Path, config: SinsekvoConfig) -> "OpenSpecAdapter":
        return cls(
            root=root,
            executable=config.openspec.executable,
            openspec_root=config.openspec.root,
            schema=config.openspec.schema_name,
        )

    @property
    def project_dir(self) -> Path:
        """The directory that contains the OpenSpec root; commands run here."""
        return self.openspec_dir.parent

    def resolve_executable(self) -> Path:
        """Locate the configured executable on the search path or by its path."""
        if self._resolved_executable is not None:
            return self._resolved_executable
        configured = self._executable
        located: Path | None = None
        if os.sep in configured or (os.altsep is not None and os.altsep in configured):
            candidate = Path(configured)
            if not candidate.is_absolute():
                candidate = self._root / candidate
            if candidate.is_file() and os.access(candidate, os.X_OK):
                located = candidate
        else:
            found = shutil.which(configured)
            located = Path(found) if found is not None else None
        if located is None:
            raise IncompatibleEnvironmentError(
                f"OpenSpec executable {configured!r} was not found",
                code="openspec.executable_missing",
                remediation=INSTALL_REMEDIATION,
            )
        self._resolved_executable = located
        return located

    def _run(self, args: list[str]) -> CommandResult:
        return run_command(
            [str(self.resolve_executable()), *args],
            cwd=self.project_dir,
            timeout=self._timeout,
            env={**os.environ, "NO_COLOR": "1"},
        )

    def _run_json(self, args: list[str]) -> tuple[CommandResult, dict[str, Any], str]:
        command = "openspec " + " ".join(args)
        result = self._run(args)
        try:
            document = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise malformed_response(
                command, f"output is not JSON (exit code {result.returncode})"
            ) from error
        if not isinstance(document, dict):
            raise malformed_response(command, "output is not a JSON object")
        return result, document, command

    def detect_version(self) -> Version:
        """Read the release number from the executable itself."""
        result = self._run(["--version"])
        if result.returncode != 0:
            raise IncompatibleEnvironmentError(
                f"`openspec --version` failed with exit code {result.returncode}",
                code="openspec.version_unreadable",
                detail=repr((result.stderr or result.stdout).strip()),
                remediation=INSTALL_REMEDIATION,
            )
        return Version.parse(result.stdout)

    def require_supported_version(self) -> tuple[Version, Compatibility]:
        """Detect and classify the release, failing when it is unsupported."""
        version = self.detect_version()
        compatibility = classify(version)
        if compatibility is Compatibility.UNSUPPORTED:
            raise IncompatibleEnvironmentError(
                f"OpenSpec {version} is not supported; supported range is {SUPPORTED_RANGE}",
                code="openspec.unsupported_version",
                remediation=(
                    f"install a supported OpenSpec release (tested: {format_tested_releases()})"
                ),
            )
        return version, compatibility

    def list_changes(self) -> ActiveChanges:
        """The active changes and the root OpenSpec resolved."""
        result, document, command = self._run_json(["list", "--json"])
        listing = decode(ChangeList, document, command=command)
        if listing.root is None:
            raise IncompatibleEnvironmentError(
                f"OpenSpec found no root in {self.project_dir}",
                code="openspec.not_initialized",
                remediation=INIT_REMEDIATION,
            )
        if result.returncode != 0:
            raise malformed_response(command, f"exit code {result.returncode}")
        return ActiveChanges(changes=tuple(listing.changes), root=Path(listing.root.path))

    def _require_change(self, change_id: str) -> None:
        if change_id not in self.list_changes().names():
            raise ChangeNotFoundError(f"OpenSpec change {change_id!r} does not exist")

    def _run_for_change(self, change_id: str, args: list[str]) -> tuple[dict[str, Any], str]:
        result, document, command = self._run_json(args)
        if _is_change_error(document):
            raise ChangeNotFoundError(f"OpenSpec change {change_id!r} does not exist")
        if result.returncode != 0:
            raise malformed_response(command, f"exit code {result.returncode}")
        return document, command

    def change_status(self, change_id: str) -> ChangeStatus:
        """Artifact readiness of exactly the named change."""
        validate_change_id(change_id)
        document, command = self._run_for_change(
            change_id, ["status", "--change", change_id, "--json"]
        )
        status = decode(ChangeStatus, document, command=command)
        if status.change_name != change_id:
            raise malformed_response(command, f"answered for change {status.change_name!r}")
        return status

    def apply_progress(self, change_id: str) -> ApplyProgress:
        """Task progress of exactly the named change."""
        validate_change_id(change_id)
        self._require_change(change_id)
        document, command = self._run_for_change(
            change_id, ["instructions", "apply", "--change", change_id, "--json"]
        )
        progress = decode(ApplyProgress, document, command=command)
        if progress.change_name != change_id:
            raise malformed_response(command, f"answered for change {progress.change_name!r}")
        return progress

    def validate_change(self, change_id: str) -> ValidationItem:
        """Strict structural validation of exactly the named change.

        Upstream reports an unknown change as invalid rather than missing, so
        existence is confirmed first.
        """
        validate_change_id(change_id)
        self._require_change(change_id)
        _, document, command = self._run_json(
            ["validate", change_id, "--type", "change", "--strict", "--json"]
        )
        report = decode(ValidationReport, document, command=command)
        matches = [item for item in report.items if item.id == change_id and item.type == "change"]
        if len(matches) != 1:
            raise malformed_response(command, f"expected one result for change {change_id!r}")
        return matches[0]

    def require_local_root(self, active: ActiveChanges) -> None:
        """Fail unless OpenSpec resolved the root that belongs to this repository."""
        reported = active.root.resolve()
        expected = self.project_dir.resolve()
        if reported != expected:
            raise IncompatibleEnvironmentError(
                f"OpenSpec resolved its root to {reported}, not to {expected}; "
                "roots outside the repository, such as external stores, are not supported",
                code="openspec.root_mismatch",
                remediation="use a repository-local OpenSpec root",
            )

    def project_schema(self) -> str:
        """The workflow schema configured for the OpenSpec project."""
        path = self.openspec_dir / "config.yaml"
        if not path.is_file():
            return DEFAULT_SCHEMA
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
            raise IncompatibleEnvironmentError(
                f"OpenSpec configuration {path} cannot be read: {error}",
                code="openspec.config_unreadable",
                remediation=f"correct {path} so that it is a valid YAML mapping",
            ) from error
        schema = data.get("schema", DEFAULT_SCHEMA) if isinstance(data, dict) else DEFAULT_SCHEMA
        if not isinstance(schema, str):
            raise IncompatibleEnvironmentError(
                f"OpenSpec configuration {path} has a non-text `schema` value",
                code="openspec.config_unreadable",
                remediation=f"set `schema` in {path} to the name of a workflow schema",
            )
        return schema

    def require_schema(self) -> str:
        """Fail unless the OpenSpec project uses the configured workflow schema."""
        schema = self.project_schema()
        if schema != self._schema:
            raise IncompatibleEnvironmentError(
                f"OpenSpec project uses schema {schema!r}, but Sinsekvo is configured for "
                f"{self._schema!r}",
                code="openspec.schema_mismatch",
                remediation="only the spec-driven OpenSpec schema is supported",
            )
        return schema

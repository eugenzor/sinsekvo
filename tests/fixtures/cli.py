"""Running the real command line in a subprocess."""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CliResult:
    returncode: int
    stdout: str
    stderr: str

    def json(self) -> dict[str, Any]:
        """Parse stdout, which must be exactly one JSON object."""
        document = json.loads(self.stdout)
        assert isinstance(document, dict)
        return document


def console_script() -> Path:
    """The ``sinsekvo`` console script installed beside the interpreter."""
    return Path(sys.executable).parent / "sinsekvo"


def run_cli(
    *args: str,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    use_console_script: bool = False,
) -> CliResult:
    """Run ``sinsekvo`` with stdin closed and stdout and stderr captured apart."""
    command = [str(console_script())] if use_console_script else [sys.executable, "-m", "sinsekvo"]
    completed = subprocess.run(
        [*command, *args],
        cwd=cwd,
        env={**os.environ, **(env or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    return CliResult(completed.returncode, completed.stdout, completed.stderr)

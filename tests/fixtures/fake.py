"""Installing and steering the fake OpenSpec executable."""

import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).with_name("fake_openspec.py")

READ_ONLY_COMMANDS = (
    ["--version"],
    ["list", "--json"],
    ["status"],
    ["instructions", "apply"],
    ["validate"],
)


class FakeOpenSpec:
    """A fake ``openspec`` executable with scriptable behavior."""

    def __init__(self, directory: Path) -> None:
        self.bin_dir = directory / "bin"
        self.state_dir = directory / "state"
        self.bin_dir.mkdir(parents=True)
        self.state_dir.mkdir(parents=True)
        self.executable = self.bin_dir / "openspec"
        self.executable.write_text(
            "#!/bin/sh\n"
            f"exec {shlex.quote(sys.executable)} {shlex.quote(str(SCRIPT))} "
            f'{shlex.quote(str(self.state_dir))} "$@"\n',
            encoding="utf-8",
        )
        self.executable.chmod(0o755)
        self._scenario: dict[str, Any] = {}

    def _save(self) -> None:
        (self.state_dir / "scenario.json").write_text(json.dumps(self._scenario), encoding="utf-8")

    def set_version(self, version: str) -> None:
        """Make ``--version`` print ``version``."""
        self._scenario["version"] = version
        self._save()

    def set_archive_date(self, date: str) -> None:
        """Use ``date`` as the prefix of archive directories."""
        self._scenario["archive_date"] = date
        self._save()

    def override(
        self,
        *match: str,
        stdout: str = "",
        stderr: str = "",
        exit_code: int = 0,
        delay: float = 0.0,
    ) -> None:
        """Replace the response of every command whose arguments start with ``match``."""
        self._scenario.setdefault("overrides", []).append(
            {
                "match": list(match),
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": exit_code,
                "delay": delay,
            }
        )
        self._save()

    def invocations(self) -> list[list[str]]:
        """The argument lists of every invocation so far, oldest first."""
        log = self.state_dir / "invocations.jsonl"
        if not log.exists():
            return []
        return [json.loads(line)["argv"] for line in log.read_text(encoding="utf-8").splitlines()]

    def only_read_commands_were_used(self) -> bool:
        """Whether every recorded invocation is one of the read-only commands."""
        return all(
            any(argv[: len(command)] == command for command in READ_ONLY_COMMANDS)
            for argv in self.invocations()
        )


@pytest.fixture
def fake_openspec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeOpenSpec:
    """A fake ``openspec`` placed first on the search path."""
    fake = FakeOpenSpec(tmp_path / "fake-openspec")
    monkeypatch.setenv("PATH", f"{fake.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return fake

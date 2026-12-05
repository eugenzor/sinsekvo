"""The Claude Code environment that ``doctor`` inspects, isolated from the developer's own.

The override variables are removed from the environment of every test, so a
session setting of the person running the suite cannot fail it. In-process
tests pass a :class:`HostEnvironment` with temporary settings files.
Subprocess tests assume that the machine has no restricting managed settings.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.agents.overrides import OVERRIDE_VARIABLES, HostEnvironment


@pytest.fixture(autouse=True)
def _no_host_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in OVERRIDE_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


def write_settings(path: Path, document: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = document if isinstance(document, str) else json.dumps(document)
    path.write_text(text, encoding="utf-8")
    return path


def host_environment(
    root: Path,
    home: Path,
    *,
    environ: Mapping[str, str] | None = None,
    managed: Path | None = None,
) -> HostEnvironment:
    """A host whose managed settings file is ``managed`` (inside the test's directory)."""
    return HostEnvironment(
        environ=dict(environ or {}),
        home=home,
        root=root,
        managed_files=() if managed is None else (managed,),
    )

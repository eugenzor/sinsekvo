"""The builder of large plans writes the records a real run leaves, and they are consistent."""

import re
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.installer.initialize import initialize
from tests.fixtures.agent import configure_checks, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.large_plans import build_large_plan
from tests.fixtures.plans import chained_items
from tests.fixtures.repos import OPENSPEC_CONFIG

_VARIABLE = [
    (re.compile(r"sha256:[0-9a-f]{64}"), "<digest>"),
    (re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"), "<id>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"), "<time>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}"), "<date>"),
]


def _normalized(value: Any) -> Any:
    """``value`` with timestamps, durations, dates, IDs and content digests as placeholders."""
    if isinstance(value, dict):
        return {
            # A duration is the difference of two timestamps.
            key: "<seconds>" if key == "durationSeconds" else _normalized(member)
            for key, member in value.items()
        }
    if isinstance(value, list):
        return [_normalized(member) for member in value]
    if isinstance(value, str):
        for pattern, placeholder in _VARIABLE:
            value = pattern.sub(placeholder, value)
    return value


def _second_repository(tmp_path: Path, home: Path) -> Path:
    """Another repository initialized like ``initialized_repo``, beside it."""
    repo = tmp_path / "built"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    openspec = repo / "openspec"
    (openspec / "specs").mkdir(parents=True)
    (openspec / "changes" / "archive").mkdir(parents=True)
    (openspec / "config.yaml").write_text(OPENSPEC_CONFIG, encoding="utf-8")
    initialize(repo, home)
    return repo


def _json(repo: Path, *args: str) -> dict[str, Any]:
    result = run_cli(*args, "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    return result.json()


def test_built_plan_equals_a_plan_completed_through_the_command_line(
    initialized_repo: Path, home_dir: Path, tmp_path: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    last = agent.drive()
    assert last.next["disposition"] == "completed", last
    assert agent.release().returncode == 0
    built = _second_repository(tmp_path, home_dir)
    configure_checks(built)

    build_large_plan(built, 2, 2)

    for command in (("status", "demo"), ("run", "reconcile", "demo"), ("list",)):
        real = _normalized(_json(initialized_repo, *command))
        assert _normalized(_json(built, *command)) == real, command


@pytest.mark.parametrize("completed", [0, 150, 300])
def test_built_300_item_plan_is_consistent(initialized_repo: Path, completed: int) -> None:
    began = time.monotonic()
    build_large_plan(initialized_repo, 300, completed)
    elapsed = time.monotonic() - began

    report = _json(initialized_repo, "run", "reconcile", "demo")

    assert elapsed < 20.0, f"building took {elapsed:.1f} s"
    assert report["findings"] == []
    summary = report["summary"]
    assert (summary["completedItems"], summary["totalItems"]) == (completed, 300)
    assert summary["completion"] == ("confirmed" if completed == 300 else "unconfirmed")
    expected = {0: "approved", 150: "paused", 300: "completed"}[completed]
    assert (report["status"], report["approval"]) == (expected, "matches")

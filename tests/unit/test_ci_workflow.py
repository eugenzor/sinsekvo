"""The CI workflow runs the gates and pins a tested OpenSpec release."""

import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

from sinsekvo.openspec.compat import TESTED_RELEASES, Version

REPOSITORY = Path(__file__).parents[2]
WORKFLOW = REPOSITORY / ".github" / "workflows" / "ci.yml"
GATES = [
    "uv run ruff check .",
    "uv run ruff format --check .",
    "uv run mypy",
    "uv run pytest",
]


def _job() -> dict[str, Any]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    job = workflow["jobs"]["test"]
    assert isinstance(job, dict)
    return job


def test_workflow_runs_on_pushes_and_pull_requests() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))

    # YAML 1.1 reads the bare key ``on`` as the boolean true.
    triggers = workflow[True]
    assert set(triggers) == {"push", "pull_request"}
    assert workflow["permissions"] == {"contents": "read"}


def test_matrix_covers_linux_macos_and_every_supported_python() -> None:
    matrix = _job()["strategy"]["matrix"]

    assert matrix["os"] == ["ubuntu-latest", "macos-latest"]
    assert matrix["python-version"] == ["3.12", "3.13", "3.14"]
    assert _job()["runs-on"] == "${{ matrix.os }}"
    assert _job()["env"]["UV_PYTHON"] == "${{ matrix.python-version }}"


def test_lowest_matrix_python_is_the_declared_minimum() -> None:
    project = tomllib.loads((REPOSITORY / "pyproject.toml").read_text(encoding="utf-8"))

    lowest = _job()["strategy"]["matrix"]["python-version"][0]

    assert project["project"]["requires-python"] == f">={lowest}"


def test_all_four_gates_run_in_order_after_a_locked_install() -> None:
    commands = [step["run"] for step in _job()["steps"] if "run" in step]

    assert "uv sync --locked" in commands
    assert [command for command in commands if command in GATES] == GATES
    assert commands.index("uv sync --locked") < commands.index(GATES[0])


def test_contract_tests_cannot_be_skipped() -> None:
    assert _job()["env"]["SINSEKVO_REQUIRE_OPENSPEC"] == "1"


def test_pinned_openspec_release_is_a_tested_release() -> None:
    pins = re.findall(r"@fission-ai/openspec@(\S+)", WORKFLOW.read_text(encoding="utf-8"))

    assert len(pins) == 1
    assert Version.parse(pins[0]) in TESTED_RELEASES

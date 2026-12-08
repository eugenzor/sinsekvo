"""The CI workflow: the gates, every tested OpenSpec release, the minimum dependencies, the audit.

Each check reads the workflow as data. The ``*_problems`` functions return what
is wrong with a workflow document, so the tests can show that each check fails
on an altered copy.
"""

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


def _workflow() -> dict[Any, Any]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict)
    return workflow


def _job(name: str = "test") -> dict[str, Any]:
    job = _workflow()["jobs"][name]
    assert isinstance(job, dict)
    return job


def _project() -> dict[str, Any]:
    return tomllib.loads((REPOSITORY / "pyproject.toml").read_text(encoding="utf-8"))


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
    project = _project()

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
    pins = _installed_releases(_job())

    assert len(pins) == 1
    assert Version.parse(pins[0]) in TESTED_RELEASES


# OpenSpec releases

_INSTALL = re.compile(r"@fission-ai/openspec@(\$\{\{ matrix\.openspec \}\}|\S+)")


def _installed_releases(job: dict[str, Any]) -> list[str]:
    """The OpenSpec releases a job installs, with its matrix values substituted."""
    matrix = job.get("strategy", {}).get("matrix", {})
    releases: list[str] = []
    for step in job["steps"]:
        for found in _INSTALL.findall(step.get("run", "")):
            if found == "${{ matrix.openspec }}":
                releases.extend(str(value) for value in matrix["openspec"])
            else:
                releases.append(found)
    return releases


def release_problems(workflow: dict[Any, Any], tested: list[str]) -> list[str]:
    """Releases listed as tested that CI does not install, or installed but not listed."""
    installed = {r for job in workflow["jobs"].values() for r in _installed_releases(job)}
    return [
        f"{release} is listed as tested but no job installs it"
        for release in tested
        if release not in installed
    ] + [
        f"{release} is installed by CI but not listed as tested"
        for release in sorted(installed)
        if release not in tested
    ]


def _tested() -> list[str]:
    return [str(release) for release in TESTED_RELEASES]


def test_ci_releases_equal_the_tested_releases() -> None:
    assert release_problems(_workflow(), _tested()) == []


def test_a_release_listed_as_tested_without_a_job_is_named() -> None:
    assert release_problems(_workflow(), [*_tested(), "2.9.0"]) == [
        "2.9.0 is listed as tested but no job installs it"
    ]
    altered = _workflow()
    altered["jobs"]["openspec-releases"]["strategy"]["matrix"]["openspec"] = []
    assert release_problems(altered, _tested()) == [
        "2.3.0 is listed as tested but no job installs it"
    ]


def test_release_jobs_run_the_contract_tests_without_skipping() -> None:
    job = _job("openspec-releases")
    commands = [step["run"] for step in job["steps"] if "run" in step]

    assert "uv sync --locked" in commands
    assert commands[-1] == "uv run pytest -m contract"
    assert job["env"]["SINSEKVO_REQUIRE_OPENSPEC"] == "1"
    pin = _installed_releases(_job())[0]
    assert pin not in _installed_releases(job)


# The test job runs everything, nothing skipped


def matrix_job_problems(workflow: dict[Any, Any]) -> list[str]:
    job = workflow["jobs"]["test"]
    env = job["env"]
    commands = [step["run"] for step in job["steps"] if "run" in step]
    problems = [
        f"the test job does not set {name}=1"
        for name in ("SINSEKVO_REQUIRE_OPENSPEC", "SINSEKVO_REQUIRE_UV")
        if env.get(name) != "1"
    ]
    if [c for c in commands if c.startswith("uv run pytest")] != ["uv run pytest"]:
        problems.append("the test job does not run the unfiltered `uv run pytest`")
    return problems


def test_test_job_requires_openspec_and_uv_and_runs_the_whole_suite() -> None:
    assert matrix_job_problems(_workflow()) == []


def test_test_job_check_fails_on_an_altered_job() -> None:
    altered = _workflow()
    del altered["jobs"]["test"]["env"]["SINSEKVO_REQUIRE_UV"]
    for step in altered["jobs"]["test"]["steps"]:
        if step.get("run") == "uv run pytest":
            step["run"] = "uv run pytest -m 'not packaging'"

    assert matrix_job_problems(altered) == [
        "the test job does not set SINSEKVO_REQUIRE_UV=1",
        "the test job does not run the unfiltered `uv run pytest`",
    ]


# Minimum dependency versions


def minimum_problems(job: dict[str, Any], project: dict[str, Any]) -> list[str]:
    script = "\n".join(step.get("run", "") for step in job["steps"])
    lowest = project["project"]["requires-python"].removeprefix(">=")
    pytest_requirement = next(
        r for r in project["dependency-groups"]["dev"] if r.startswith("pytest")
    )
    expected = [
        f"uv venv --python {lowest} .minimum",
        "--resolution lowest-direct",
        "--no-build",
        "-r pyproject.toml",
        f'"{pytest_requirement}"',
        "uv pip install --python .minimum --no-deps .",
        ".minimum/bin/python -m pytest",
    ]
    problems = [f"the job does not run {part!r}" for part in expected if part not in script]
    if job.get("env", {}).get("SINSEKVO_REQUIRE_OPENSPEC") != "1":
        problems.append("the job does not require OpenSpec")
    return problems


def test_minimum_dependency_job_uses_the_lowest_python_and_versions() -> None:
    assert minimum_problems(_job("minimum-dependencies"), _project()) == []


def test_minimum_dependency_check_fails_on_an_altered_job() -> None:
    job = _job("minimum-dependencies")
    for step in job["steps"]:
        if "run" in step:
            step["run"] = step["run"].replace("lowest-direct", "highest")

    assert minimum_problems(job, _project()) == [
        "the job does not run '--resolution lowest-direct'"
    ]


# Dependency audit


def audit_problems(workflow: dict[Any, Any]) -> list[str]:
    commands = [step["run"] for step in workflow["jobs"]["audit"]["steps"] if "run" in step]
    if [c for c in commands if c.startswith("uv audit --locked")] != commands or not commands:
        return [f"the audit job does not audit the lock with --locked: {commands}"]
    return []


def test_audit_job_audits_the_lock_without_changing_it() -> None:
    assert audit_problems(_workflow()) == []


def test_audit_check_fails_on_an_altered_job() -> None:
    altered = _workflow()
    altered["jobs"]["audit"]["steps"][-1]["run"] = "uv audit"

    assert audit_problems(altered) == [
        "the audit job does not audit the lock with --locked: ['uv audit']"
    ]


# Classifiers and the matrix


def classifier_problems(workflow: dict[Any, Any], project: dict[str, Any]) -> list[str]:
    versions = [
        c.removeprefix("Programming Language :: Python :: ")
        for c in project["project"]["classifiers"]
        if c.startswith("Programming Language :: Python :: 3.")
    ]
    matrix = workflow["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    if versions != matrix:
        return [f"the Python classifiers {versions} differ from the matrix {matrix}"]
    return []


def test_python_classifiers_equal_the_matrix() -> None:
    assert classifier_problems(_workflow(), _project()) == []


def test_classifier_check_fails_on_an_altered_matrix() -> None:
    altered = _workflow()
    altered["jobs"]["test"]["strategy"]["matrix"]["python-version"] = ["3.12", "3.13"]

    assert classifier_problems(altered, _project()) == [
        "the Python classifiers ['3.12', '3.13', '3.14'] differ from the matrix ['3.12', '3.13']"
    ]


# Nothing is published


_FORBIDDEN = re.compile(
    r"\b(uv publish|twine|gh release|git push|git tag|npm publish|pypi-publish|upload-artifact|"
    r"softprops/action-gh-release|create-release)\b"
)


def publishing_problems(workflow: dict[Any, Any]) -> list[str]:
    problems = []
    if workflow.get("permissions") != {"contents": "read"}:
        problems.append("the workflow grants more than read access")
    for name, job in workflow["jobs"].items():
        if "permissions" in job:
            problems.append(f"job {name} sets its own permissions")
        for step in job["steps"]:
            text = f"{step.get('uses', '')}\n{step.get('run', '')}"
            if _FORBIDDEN.search(text):
                problems.append(f"job {name} publishes: {text.strip()}")
    return problems


def test_no_job_publishes_or_writes() -> None:
    assert publishing_problems(_workflow()) == []


def test_publishing_check_fails_on_an_altered_workflow() -> None:
    altered = _workflow()
    altered["jobs"]["audit"]["steps"].append({"run": "uv publish"})
    altered["jobs"]["test"]["permissions"] = {"contents": "write"}

    assert publishing_problems(altered) == [
        "job test sets its own permissions",
        "job audit publishes: uv publish",
    ]


# Action references

_EXACT_RELEASE = re.compile(r"[\w.-]+/[\w.-]+@v\d+\.\d+\.\d+")


def action_pin_problems(workflow: dict[Any, Any]) -> list[str]:
    """Every ``uses`` reference that is not pinned to an exact release tag."""
    return [
        f"job {name} uses {step['uses']}, not an exact release tag"
        for name, job in workflow["jobs"].items()
        for step in job["steps"]
        if "uses" in step and not _EXACT_RELEASE.fullmatch(step["uses"])
    ]


def test_every_action_is_pinned_to_an_exact_release_tag() -> None:
    assert action_pin_problems(_workflow()) == []


def test_action_pin_check_fails_on_an_altered_workflow() -> None:
    altered = _workflow()
    for step in altered["jobs"]["test"]["steps"]:
        if step.get("uses", "").startswith("astral-sh/setup-uv@"):
            step["uses"] = "astral-sh/setup-uv@v10"
    altered["jobs"]["audit"]["steps"][0]["uses"] = "actions/checkout"

    assert action_pin_problems(altered) == [
        "job test uses astral-sh/setup-uv@v10, not an exact release tag",
        "job audit uses actions/checkout, not an exact release tag",
    ]

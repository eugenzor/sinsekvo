"""The built wheel installed with uv into a clean environment (AC-27).

The installed command line runs from a directory outside the source tree, with
the environment's ``bin`` first on the search path and without the variables
that would let it see the source tree or an enclosing session. The fresh
repository is prepared by the real ``openspec init``.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

import sinsekvo
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.distributions import REPOSITORY, CleanInstall
from tests.fixtures.real import run_real
from tests.fixtures.release import WORKERS, claude_code_paths
from tests.fixtures.schemas import KINDS, file_name

pytestmark = [pytest.mark.contract, pytest.mark.packaging]

RESOURCES = REPOSITORY / "src" / "sinsekvo" / "resources"
TOP_LEVEL_COMMANDS = ("init", "update", "doctor", "status", "list", "archive", "plan", "run")

# Prints the installed package's file and the digest of every bundled resource
# file, read through importlib.resources, plus what the bundle loader sees.
_INSPECT = """
import hashlib, json, sinsekvo
from sinsekvo.installer.bundle import packaged_bundle
from sinsekvo.resources import resource_root

def walk(node, prefix):
    for child in node.iterdir():
        path = prefix + child.name
        if child.is_dir():
            if child.name != "__pycache__":
                yield from walk(child, path + "/")
        elif not child.name.endswith((".py", ".pyc")):
            yield path, hashlib.sha256(child.read_bytes()).hexdigest()

bundle = packaged_bundle()
print(json.dumps({
    "file": sinsekvo.__file__,
    "resources": dict(sorted(walk(resource_root(), ""))),
    "skills": [skill.name for skill in bundle.skills],
    "commands": [command.workflow for command in bundle.commands],
    "agents": [agent.name for agent in bundle.agents],
}))
"""


def _source_resources() -> dict[str, str]:
    return {
        path.relative_to(RESOURCES).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(RESOURCES.rglob("*"))
        if path.is_file() and path.suffix not in {".py", ".pyc"} and "__pycache__" not in path.parts
    }


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    directory = tmp_path / "elsewhere"
    directory.mkdir()
    assert not directory.is_relative_to(REPOSITORY)
    return directory


def _ok(completed: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert completed.returncode == 0, f"{completed.args}:\n{completed.stdout}\n{completed.stderr}"
    return completed


def test_installed_command_line_reports_its_version_and_commands(
    clean_install: CleanInstall, outside: Path
) -> None:
    version = _ok(clean_install.run("sinsekvo", "--version", cwd=outside))
    help_text = _ok(clean_install.run("sinsekvo", "--help", cwd=outside))

    assert version.stdout.strip().endswith(sinsekvo.__version__)
    for command in TOP_LEVEL_COMMANDS:
        assert command in help_text.stdout, command


def test_installed_package_is_loaded_from_the_environment(
    clean_install: CleanInstall, outside: Path
) -> None:
    inspected = json.loads(_ok(clean_install.run("python", "-c", _INSPECT, cwd=outside)).stdout)

    module = Path(inspected["file"])
    assert module.is_relative_to(clean_install.environment)
    assert not module.is_relative_to(REPOSITORY)


def test_installed_bundle_has_every_resource_with_the_source_bytes(
    clean_install: CleanInstall, outside: Path
) -> None:
    inspected = json.loads(_ok(clean_install.run("python", "-c", _INSPECT, cwd=outside)).stdout)

    assert inspected["resources"] == _source_resources()
    assert inspected["skills"] == list(SKILLS)
    assert inspected["commands"] == list(WORKFLOWS)
    assert inspected["agents"] == list(WORKERS)
    assert "templates/config.yaml" in inspected["resources"]
    for kind in KINDS:
        assert f"schemas/{file_name(kind)}" in inspected["resources"], kind


def test_init_and_doctor_in_a_fresh_openspec_repository(
    clean_install: CleanInstall, real_openspec: Path, tmp_path: Path
) -> None:
    repo = tmp_path / "fresh"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    run_real(
        real_openspec,
        repo,
        "init",
        "--tools",
        "claude",
        "--scope",
        "project",
        "--no-animation",
        ".",
    )

    init = _ok(clean_install.run("sinsekvo", "init", "--json", cwd=repo))
    doctor = _ok(clean_install.run("sinsekvo", "doctor", "--json", cwd=repo))

    summary = json.loads(init.stdout)
    assert summary["adapters"] == ["claude-code"]
    assert sorted(asset["path"] for asset in summary["assets"]) == claude_code_paths()
    config = (repo / "sinsekvo" / "config.yaml").read_bytes()
    assert config == (RESOURCES / "templates" / "config.yaml").read_bytes()
    for path in claude_code_paths():
        assert (repo / path).is_file(), path
    manifest = json.loads((repo / "sinsekvo" / ".installation.json").read_bytes())
    assert sorted(entry["path"] for entry in manifest["assets"]) == claude_code_paths()
    report = json.loads(doctor.stdout)
    assert [f for f in report["findings"] if f["severity"] == "error"] == []

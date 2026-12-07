"""The built distributions carry the bundled resources."""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from sinsekvo.config import default_config_bytes
from sinsekvo.resources import read_resource_bytes
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS

REPOSITORY = Path(__file__).parents[2]
TEMPLATE = "sinsekvo/resources/templates/config.yaml"
INDEX = "sinsekvo/resources/index.json"


def _bundle_files() -> list[str]:
    """The index and every file it lists, as paths inside the package."""
    index = json.loads(read_resource_bytes("index.json"))
    listed = [
        *(f"skills/{skill['name']}/{file}" for skill in index["skills"] for file in skill["files"]),
        *(agent["template"] for agent in index["agents"]),
        *(command["template"] for command in index["commands"]),
    ]
    return ["index.json", *listed]


@pytest.fixture(scope="module")
def distributions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the sdist and, from it, the wheel into a temporary directory."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on the search path")
    output = tmp_path_factory.mktemp("dist")
    completed = subprocess.run(
        [uv, "build", "--out-dir", str(output), str(REPOSITORY)],
        capture_output=True,
        encoding="utf-8",
        timeout=600,
        check=False,
    )
    assert completed.returncode == 0, f"uv build failed:\n{completed.stdout}\n{completed.stderr}"
    return output


def _wheel(distributions: Path) -> zipfile.ZipFile:
    (wheel,) = distributions.glob("sinsekvo-*.whl")
    return zipfile.ZipFile(wheel)


@pytest.mark.packaging
def test_wheel_contains_the_default_configuration_template(distributions: Path) -> None:
    with _wheel(distributions) as wheel:
        assert wheel.read(TEMPLATE) == default_config_bytes()


@pytest.mark.packaging
def test_wheel_contains_the_bundle(distributions: Path) -> None:
    files = _bundle_files()
    with _wheel(distributions) as wheel:
        names = set(wheel.namelist())
        assert INDEX in names
        for file in files:
            assert wheel.read(f"sinsekvo/resources/{file}") == read_resource_bytes(file), file

    assert sum(1 for file in files if file.startswith("templates/agents/")) == 5


@pytest.mark.packaging
def test_wheel_contains_the_skills_and_command_wrappers(distributions: Path) -> None:
    with _wheel(distributions) as wheel:
        names = set(wheel.namelist())
        for skill in SKILLS:
            path = f"skills/{skill}/SKILL.md"
            assert wheel.read(f"sinsekvo/resources/{path}") == read_resource_bytes(path), skill
        for workflow in WORKFLOWS:
            path = f"templates/commands/{workflow}.md"
            assert wheel.read(f"sinsekvo/resources/{path}") == read_resource_bytes(path), workflow

    assert sorted(name for name in names if name.startswith("sinsekvo/resources/skills/")) == (
        sorted(f"sinsekvo/resources/skills/{skill}/SKILL.md" for skill in SKILLS)
    )
    assert sorted(
        name for name in names if name.startswith("sinsekvo/resources/templates/commands/")
    ) == sorted(f"sinsekvo/resources/templates/commands/{workflow}.md" for workflow in WORKFLOWS)


@pytest.mark.packaging
def test_sdist_contains_the_skills_and_command_wrappers(distributions: Path) -> None:
    (sdist,) = distributions.glob("sinsekvo-*.tar.gz")
    expected = [
        *(f"skills/{skill}/SKILL.md" for skill in SKILLS),
        *(f"templates/commands/{workflow}.md" for workflow in WORKFLOWS),
    ]
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        for path in expected:
            (name,) = [n for n in names if n.endswith(f"src/sinsekvo/resources/{path}")]
            member = archive.extractfile(name)
            assert member is not None
            assert member.read() == read_resource_bytes(path), path


@pytest.mark.packaging
def test_bundle_of_the_unpacked_wheel_lists_the_skills_and_wrappers(
    distributions: Path, tmp_path: Path
) -> None:
    unpacked = tmp_path / "site"
    with _wheel(distributions) as wheel:
        for name in wheel.namelist():
            wheel.extract(name, unpacked)
    script = (
        "import json, sinsekvo; from sinsekvo.installer.bundle import packaged_bundle; "
        "b = packaged_bundle(); "
        "print(json.dumps({'file': sinsekvo.__file__, "
        "'skills': [[s.name, s.version, [f for f, _ in s.files]] for s in b.skills], "
        "'commands': [c.workflow for c in b.commands], "
        "'agents': [[a.name, a.version] for a in b.agents]}))"
    )
    working_directory = tmp_path / "elsewhere"
    working_directory.mkdir()

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=working_directory,
        env={**os.environ, "PYTHONPATH": str(unpacked)},
        capture_output=True,
        encoding="utf-8",
        check=True,
    )

    loaded = json.loads(completed.stdout)
    assert not tmp_path.is_relative_to(REPOSITORY)
    assert Path(loaded["file"]).is_relative_to(unpacked)
    assert loaded["skills"] == [[skill, "1", ["SKILL.md"]] for skill in SKILLS]
    assert loaded["commands"] == list(WORKFLOWS)
    assert [version for _, version in loaded["agents"]] == ["2"] * 5


@pytest.mark.packaging
def test_sdist_contains_the_bundle(distributions: Path) -> None:
    (sdist,) = distributions.glob("sinsekvo-*.tar.gz")
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        for file in _bundle_files():
            (name,) = [n for n in names if n.endswith(f"src/sinsekvo/resources/{file}")]
            member = archive.extractfile(name)
            assert member is not None
            assert member.read() == read_resource_bytes(file), file


@pytest.mark.packaging
def test_wheel_metadata_declares_python_floor_license_and_entry_point(
    distributions: Path,
) -> None:
    with _wheel(distributions) as wheel:
        names = wheel.namelist()
        (metadata_name,) = [name for name in names if name.endswith(".dist-info/METADATA")]
        (entry_points_name,) = [name for name in names if name.endswith("entry_points.txt")]
        metadata = wheel.read(metadata_name).decode("utf-8")
        entry_points = wheel.read(entry_points_name).decode("utf-8")

    assert "Requires-Python: >=3.12" in metadata.splitlines()
    assert "License-Expression: MIT" in metadata.splitlines()
    assert "sinsekvo = sinsekvo.cli:app" in entry_points.splitlines()
    assert any(name.endswith(".dist-info/licenses/LICENSE") for name in names)
    assert "sinsekvo/__main__.py" in names


@pytest.mark.packaging
def test_wheel_contains_no_tests_or_repository_files(distributions: Path) -> None:
    with _wheel(distributions) as wheel:
        top_level = {name.split("/")[0] for name in wheel.namelist()}

    assert top_level == {"sinsekvo", "sinsekvo-0.1.0.dist-info"}


@pytest.mark.packaging
def test_sdist_contains_the_default_configuration_template(distributions: Path) -> None:
    (sdist,) = distributions.glob("sinsekvo-*.tar.gz")
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        (template_name,) = [name for name in names if name.endswith("src/" + TEMPLATE)]
        template = archive.extractfile(template_name)
        assert template is not None
        content = template.read()
        (info_name,) = [name for name in names if name.endswith("/PKG-INFO")]
        info = archive.extractfile(info_name)
        assert info is not None
        package_info = info.read().decode("utf-8")

    assert content == default_config_bytes()
    assert "Requires-Python: >=3.12" in package_info.splitlines()


def test_resources_are_read_from_outside_the_source_tree(tmp_path: Path) -> None:
    script = (
        "import sys; from sinsekvo.config import default_config_bytes; "
        "sys.stdout.buffer.write(default_config_bytes())"
    )

    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, capture_output=True, check=True
    )

    assert not tmp_path.is_relative_to(REPOSITORY)
    assert completed.stdout == default_config_bytes()


def test_bundle_is_read_from_outside_the_source_tree(tmp_path: Path) -> None:
    script = (
        "from sinsekvo.installer.bundle import packaged_bundle; b = packaged_bundle(); "
        "print(' '.join(agent.name for agent in b.agents))"
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )

    assert completed.stdout.split() == [
        "sinsekvo-openspec-explore",
        "sinsekvo-openspec-propose",
        "sinsekvo-openspec-apply",
        "sinsekvo-verify",
        "sinsekvo-openspec-archive",
    ]

"""The built distributions carry the bundled resources."""

import json
import os
import subprocess
import sys
import tarfile
import zipfile
from email import message_from_string
from email.message import Message
from pathlib import Path

import pytest
import yaml

from sinsekvo.config import default_config_bytes
from sinsekvo.resources import read_resource_bytes
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.distributions import REPOSITORY, sdist_path, wheel_path
from tests.fixtures.release import SKILL_VERSIONS
from tests.fixtures.schemas import rendered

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


def _wheel(distributions: Path) -> zipfile.ZipFile:
    return zipfile.ZipFile(wheel_path(distributions))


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
    sdist = sdist_path(distributions)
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
    assert loaded["skills"] == [[skill, SKILL_VERSIONS[skill], ["SKILL.md"]] for skill in SKILLS]
    assert loaded["commands"] == list(WORKFLOWS)
    assert [version for _, version in loaded["agents"]] == ["2"] * 5


@pytest.mark.packaging
def test_sdist_contains_the_bundle(distributions: Path) -> None:
    sdist = sdist_path(distributions)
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
    sdist = sdist_path(distributions)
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


# Project metadata


def _metadata(distributions: Path) -> Message:
    with _wheel(distributions) as wheel:
        (name,) = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
        # METADATA is UTF-8; parsing bytes would decode the description as ASCII.
        return message_from_string(wheel.read(name).decode("utf-8"))


def _ci_python_versions() -> list[str]:
    workflow = yaml.safe_load((REPOSITORY / ".github" / "workflows" / "ci.yml").read_text())
    versions = workflow["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    return [str(version) for version in versions]


@pytest.mark.packaging
def test_wheel_metadata_is_complete(distributions: Path) -> None:
    metadata = _metadata(distributions)

    assert metadata["Name"] == "sinsekvo"
    assert metadata["Version"] == "0.1.0"
    assert metadata["Summary"]
    assert metadata["Description-Content-Type"] == "text/markdown"
    assert metadata.get_payload() == (REPOSITORY / "README.md").read_text(encoding="utf-8")
    assert metadata["License-Expression"] == "MIT"
    assert metadata.get_all("License-File") == ["LICENSE"]
    assert metadata["Requires-Python"] == ">=3.12"
    assert metadata["Author-email"]
    keywords = metadata["Keywords"].split(",")
    assert {"openspec", "agents", "orchestration", "cli"} <= set(keywords)
    urls = dict(entry.split(", ", 1) for entry in metadata.get_all("Project-URL") or [])
    assert set(urls) == {"Homepage", "Repository", "Issues", "Changelog"}
    assert all(url.startswith("https://github.com/eugenzor/sinsekvo") for url in urls.values())


@pytest.mark.packaging
def test_classifiers_match_what_is_tested(distributions: Path) -> None:
    classifiers = _metadata(distributions).get_all("Classifier") or []

    versions = [
        c.removeprefix("Programming Language :: Python :: ")
        for c in classifiers
        if c.startswith("Programming Language :: Python :: 3.")
    ]
    assert versions == _ci_python_versions()
    assert min(versions, key=lambda v: tuple(map(int, v.split(".")))) == "3.12"
    assert sorted(c for c in classifiers if c.startswith("Operating System ::")) == [
        "Operating System :: MacOS",
        "Operating System :: POSIX :: Linux",
    ]
    assert not [c for c in classifiers if c.startswith("License ::")]
    assert any(c.startswith("Development Status ::") for c in classifiers)
    assert "Intended Audience :: Developers" in classifiers
    assert any(c.startswith("Topic ::") for c in classifiers)


@pytest.mark.packaging
def test_only_the_four_runtime_dependencies_each_with_a_minimum(distributions: Path) -> None:
    requirements = _metadata(distributions).get_all("Requires-Dist") or []

    names = {}
    for requirement in requirements:
        name, _, specifier = requirement.partition(">=")
        names[name.strip().lower()] = specifier.strip()
    assert set(names) == {"typer", "pydantic", "pyyaml", "markdown-it-py"}
    assert all(names.values()), requirements


# Contents


def _source_files() -> dict[str, bytes]:
    """Every file under ``src/sinsekvo`` except caches, by its path inside the wheel."""
    source = REPOSITORY / "src"
    return {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in sorted((source / "sinsekvo").rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


@pytest.mark.packaging
def test_schemas_are_in_both_distributions(distributions: Path) -> None:
    names = rendered()
    with _wheel(distributions) as wheel:
        for name in names:
            path = f"sinsekvo/resources/schemas/{name}"
            assert wheel.read(path) == (REPOSITORY / "src" / path).read_bytes(), name
    with tarfile.open(sdist_path(distributions)) as archive:
        members = archive.getnames()
        for name in names:
            (member,) = [m for m in members if m.endswith(f"src/sinsekvo/resources/schemas/{name}")]
            extracted = archive.extractfile(member)
            assert extracted is not None
            assert extracted.read() == read_resource_bytes(f"schemas/{name}"), name


@pytest.mark.packaging
def test_wheel_built_from_the_sdist_holds_the_package_and_nothing_else(
    distributions: Path,
) -> None:
    expected = _source_files()
    with _wheel(distributions) as wheel:
        names = wheel.namelist()
        package = {n: wheel.read(n) for n in names if not n.startswith("sinsekvo-0.1.0.dist-info/")}

    assert sorted(package) == sorted(expected)
    assert package == expected


@pytest.mark.packaging
def test_sdist_carries_the_project_documents_and_no_caches(distributions: Path) -> None:
    with tarfile.open(sdist_path(distributions)) as archive:
        members = [m for m in archive.getmembers() if m.isfile()]
        names = {m.name.split("/", 1)[1]: m for m in members}
        top_level = {name: archive.extractfile(member) for name, member in names.items()}
        documents = {
            name: reader.read()
            for name, reader in top_level.items()
            if reader is not None and "/" not in name and name != "PKG-INFO"
        }

    for document in ("README.md", "LICENSE", "CHANGELOG.md", "pyproject.toml"):
        assert documents[document] == (REPOSITORY / document).read_bytes(), document
    assert {f"src/{path}" for path in _source_files()} <= set(names)
    forbidden = ("__pycache__", ".venv", ".runtime", ".pytest_cache", ".mypy_cache", "tests/")
    assert not [name for name in names if any(part in name for part in forbidden)]

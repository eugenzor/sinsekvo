"""The asset bundle: loading, rejection of broken indexes, and the bundle of this release."""

import json
import re
from pathlib import Path

import pytest

from sinsekvo.agents.router import WORKERS, Stage
from sinsekvo.core.identifiers import IdentifierKind, validate_identifier
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.installer import bundle as asset_bundle
from sinsekvo.installer.bundle import load_bundle, packaged_bundle
from sinsekvo.resources import read_resource_bytes
from tests.fixtures.bundles import (
    RELEASE_V1,
    AgentSpec,
    CommandSpec,
    SkillSpec,
    default_agents,
    use_bundle,
    write_bundle,
    write_release,
)


def _rewrite_index(directory: Path, change: dict[str, object]) -> None:
    index_path = directory / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index.update(change)
    index_path.write_text(json.dumps(index), encoding="utf-8")


def _invalid(directory: Path) -> IncompatibleEnvironmentError:
    with pytest.raises(IncompatibleEnvironmentError) as caught:
        load_bundle(directory, "9.9.9")
    assert caught.value.code == "bundle.invalid"
    return caught.value


def test_asset_identifier_kind() -> None:
    assert validate_identifier("sinsekvo-verify", IdentifierKind.ASSET) == "sinsekvo-verify"
    with pytest.raises(InvalidInputError):
        validate_identifier("a" * 65, IdentifierKind.ASSET)


def test_written_bundle_loads_to_the_given_assets(tmp_path: Path) -> None:
    bundle = write_release(tmp_path / "bundle", RELEASE_V1)

    assert bundle.package_version == "1.0.0"
    assert [skill.name for skill in bundle.skills] == [
        "sinsekvo-apply",
        "sinsekvo-verify",
        "sinsekvo-resume",
    ]
    apply_skill = bundle.skills[0]
    assert apply_skill.version == "1"
    assert dict(apply_skill.files) == RELEASE_V1.skills[0].files
    assert [agent.name for agent in bundle.agents] == [
        *WORKERS.values(),
        "sinsekvo-openspec-verify",
    ]
    assert bundle.agents[0].stage is Stage.EXPLORE
    assert bundle.agents[0].description == "Run the explore stage of one item."
    assert bundle.agents[0].instructions == "Follow the skill of the explore stage.\n"
    assert [(command.workflow, command.content) for command in bundle.commands] == [
        ("apply", b"Run the sinsekvo-apply skill.\n"),
        ("resume", b"Run the sinsekvo-resume skill.\n"),
    ]


def test_use_bundle_replaces_the_packaged_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = write_release(tmp_path / "bundle", RELEASE_V1)

    use_bundle(monkeypatch, bundle)

    assert asset_bundle.packaged_bundle() is bundle


def test_bundle_without_skills_or_commands(tmp_path: Path) -> None:
    bundle = write_bundle(tmp_path / "bundle", package_version="1.0.0")

    assert bundle.skills == ()
    assert bundle.commands == ()
    assert len(bundle.agents) == 5


def test_skill_with_a_file_in_a_subdirectory(tmp_path: Path) -> None:
    files = {"SKILL.md": b"skill\n", "references/deep/notes.md": b"notes\n"}

    bundle = write_bundle(
        tmp_path / "bundle", package_version="1", skills=[SkillSpec("multi", "3", files)]
    )

    assert dict(bundle.skills[0].files) == files
    assert bundle.skills[0].version == "3"


def test_listed_file_is_missing(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1", skills=[SkillSpec("one", "1", {"SKILL.md": b""})])
    (directory / "skills" / "one" / "SKILL.md").unlink()

    error = _invalid(directory)

    assert "skills/one/SKILL.md" in error.message


def test_missing_template_is_named(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    (directory / "templates" / "agents" / "sinsekvo-verify.md").unlink()

    assert "templates/agents/sinsekvo-verify.md" in _invalid(directory).message


@pytest.mark.parametrize("path", ["../outside.md", "/etc/passwd", "a/../../b"])
def test_path_outside_the_bundle(tmp_path: Path, path: str) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    outside = tmp_path / "outside.md"
    outside.write_text("---\ndescription: x\n---\n\nx\n", encoding="utf-8")
    _rewrite_index(
        directory,
        {"commands": [{"workflow": "explore", "version": "1", "template": path}]},
    )

    error = _invalid(directory)

    assert "commands.0.template" in error.message


@pytest.mark.parametrize("path", ["./SKILL.md", "refs//a.md", "refs/./a.md"])
def test_skill_file_path_in_non_canonical_form(tmp_path: Path, path: str) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1", skills=[SkillSpec("one", "1", {"SKILL.md": b"x"})])
    _rewrite_index(directory, {"skills": [{"name": "one", "version": "1", "files": [path]}]})

    assert "canonical form" in _invalid(directory).message


def test_skill_file_outside_the_skill_directory(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    _rewrite_index(
        directory, {"skills": [{"name": "one", "version": "1", "files": ["../../index.json"]}]}
    )

    assert "skills.0.files.0" in _invalid(directory).message


def test_duplicate_skill_name(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    skill = SkillSpec("twice", "1", {"SKILL.md": b"x"})
    write_bundle(directory, package_version="1", skills=[skill])
    entry = {"name": "twice", "version": "1", "files": ["SKILL.md"]}
    _rewrite_index(directory, {"skills": [entry, entry]})

    assert "`twice` twice" in _invalid(directory).message


def test_duplicate_template_name(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    agents = [*default_agents(), AgentSpec(name="sinsekvo-verify", stage="verify")]
    with pytest.raises(IncompatibleEnvironmentError):
        write_bundle(directory, package_version="1", agents=agents)

    assert "subagent template `sinsekvo-verify` twice" in _invalid(directory).message


def test_duplicate_command_workflow(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    command = CommandSpec("apply", "1", b"x")
    with pytest.raises(IncompatibleEnvironmentError):
        write_bundle(directory, package_version="1", commands=[command, command])

    assert "`apply` twice" in _invalid(directory).message


@pytest.mark.parametrize("version", [2, 0, None, "1"])
def test_unsupported_schema_version(tmp_path: Path, version: object) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    _rewrite_index(directory, {"schemaVersion": version})

    assert "schemaVersion" in _invalid(directory).message


@pytest.mark.parametrize(
    "change",
    [
        {"skills": [{"name": "Bad Name", "version": "1", "files": ["SKILL.md"]}]},
        {"skills": [{"name": "one", "version": "has space", "files": ["SKILL.md"]}]},
        {"skills": [{"name": "one", "version": "", "files": ["SKILL.md"]}]},
        {"skills": [{"name": "one", "version": "1", "files": []}]},
        {"agents": [{"name": "x", "stage": "deploy", "version": "1", "template": "t.md"}]},
        {"extra": True},
    ],
)
def test_invalid_index_entries(tmp_path: Path, change: dict[str, object]) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    _rewrite_index(directory, change)

    _invalid(directory)


def test_index_that_is_not_json(tmp_path: Path) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    (directory / "index.json").write_text("{", encoding="utf-8")

    assert "not valid JSON" in _invalid(directory).message


@pytest.mark.parametrize(
    "text",
    [
        "no front matter\n",
        "---\ndescription: x\nmodel: opus\n---\n\nbody\n",
        "---\ndescription: ''\n---\n\nbody\n",
        "---\ndescription: x\n---\n\n",
    ],
)
def test_invalid_template(tmp_path: Path, text: str) -> None:
    directory = tmp_path / "bundle"
    write_bundle(directory, package_version="1")
    (directory / "templates" / "agents" / "sinsekvo-verify.md").write_text(text, encoding="utf-8")

    assert "templates/agents/sinsekvo-verify.md" in _invalid(directory).message


# The bundle of this release.


def test_index_and_files_agree() -> None:
    bundle = packaged_bundle()
    index = json.loads(read_resource_bytes("index.json"))

    assert index["schemaVersion"] == 1
    for agent in index["agents"]:
        assert read_resource_bytes(agent["template"])
    versions = [
        *(skill.version for skill in bundle.skills),
        *(agent.version for agent in bundle.agents),
        *(command.version for command in bundle.commands),
    ]
    assert all(versions)


def test_templates_are_the_five_workers_bound_to_their_stages() -> None:
    bundle = packaged_bundle()

    assert {agent.stage: agent.name for agent in bundle.agents} == WORKERS
    assert len(bundle.agents) == len(WORKERS)


def test_templates_name_no_model_effort_or_command() -> None:
    for agent in packaged_bundle().agents:
        raw = read_resource_bytes(f"templates/agents/{agent.name}.md").decode("utf-8")
        assert not re.search(r"^(model|effort)\s*:", raw, re.MULTILINE), agent.name
        assert not re.search(r"\bsinsekvo\s+[a-z]", raw), agent.name
        for word in ("fable", "opus", "sonnet", "haiku"):
            assert word not in raw.lower(), agent.name


def test_template_descriptions_of_the_specification() -> None:
    descriptions = {agent.name: agent.description for agent in packaged_bundle().agents}

    assert descriptions["sinsekvo-openspec-explore"] == (
        "Explore one approved Sinsekvo item using the installed OpenSpec explore workflow."
    )
    assert descriptions["sinsekvo-verify"] == (
        "Independently verify a Sinsekvo item or completed initiative."
    )


def test_each_openspec_template_names_its_installed_skill() -> None:
    skills = {
        "sinsekvo-openspec-explore": "openspec-explore",
        "sinsekvo-openspec-propose": "openspec-propose",
        "sinsekvo-openspec-apply": "openspec-apply-change",
        "sinsekvo-openspec-archive": "openspec-archive-change",
    }
    for agent in packaged_bundle().agents:
        if agent.name in skills:
            assert f"`{skills[agent.name]}`" in agent.instructions


def test_verification_template_names_the_native_skill() -> None:
    (verify,) = [agent for agent in packaged_bundle().agents if agent.stage is Stage.VERIFY]

    assert "`sinsekvo-verify` skill" in verify.instructions
    assert "openspec-verify" not in verify.instructions
    assert "Do not modify application code or OpenSpec" in verify.instructions


def test_no_resume_asset() -> None:
    bundle = packaged_bundle()
    names = [
        *(skill.name for skill in bundle.skills),
        *(agent.name for agent in bundle.agents),
        *(command.workflow for command in bundle.commands),
    ]

    assert not [name for name in names if "resume" in name]
    assert "sinsekvo-openspec-verify" not in names

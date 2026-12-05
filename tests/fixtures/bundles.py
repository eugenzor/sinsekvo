"""Synthetic asset bundles that stand in for releases of the package.

A bundle is written to a directory in the layout of ``sinsekvo/resources``
and loaded with the real loader. :func:`use_bundle` makes the commands use it
in place of the bundle of the installed package.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from sinsekvo.agents.router import WORKERS
from sinsekvo.installer import bundle as asset_bundle
from sinsekvo.installer.bundle import Bundle, load_bundle


@dataclass(frozen=True)
class SkillSpec:
    name: str
    version: str
    files: dict[str, bytes]


@dataclass(frozen=True)
class AgentSpec:
    name: str
    stage: str
    version: str = "1"
    description: str = "A test worker."
    instructions: str = "Follow the assigned skill.\n"


@dataclass(frozen=True)
class CommandSpec:
    workflow: str
    version: str
    content: bytes


@dataclass(frozen=True)
class Release:
    """The assets of one synthetic release."""

    package_version: str
    skills: Sequence[SkillSpec] = ()
    agents: Sequence[AgentSpec] = field(default_factory=lambda: default_agents())
    commands: Sequence[CommandSpec] = ()


def default_agents(version: str = "1") -> list[AgentSpec]:
    """One minimal template for each of the five workers, bound to its stage."""
    return [
        AgentSpec(
            name=worker,
            stage=stage.value,
            version=version,
            description=f"Run the {stage.value} stage of one item.",
            instructions=f"Follow the skill of the {stage.value} stage.\n",
        )
        for stage, worker in WORKERS.items()
    ]


def skill_text(name: str, body: str) -> bytes:
    return f"---\nname: {name}\ndescription: {name} test skill\n---\n\n{body}\n".encode()


def write_bundle(
    directory: Path,
    *,
    package_version: str,
    skills: Sequence[SkillSpec] = (),
    agents: Sequence[AgentSpec] | None = None,
    commands: Sequence[CommandSpec] = (),
) -> Bundle:
    """Write a bundle below ``directory`` and load it with the real loader."""
    templates = default_agents() if agents is None else agents
    directory.mkdir(parents=True, exist_ok=True)
    for skill in skills:
        for relative, content in skill.files.items():
            path = directory / "skills" / skill.name / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    for agent in templates:
        path = directory / "templates" / "agents" / f"{agent.name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\ndescription: {agent.description}\n---\n\n{agent.instructions}", encoding="utf-8"
        )
    for command in commands:
        path = directory / "templates" / "commands" / f"{command.workflow}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(command.content)
    index = {
        "schemaVersion": 1,
        "skills": [
            {"name": skill.name, "version": skill.version, "files": list(skill.files)}
            for skill in skills
        ],
        "agents": [
            {
                "name": agent.name,
                "stage": agent.stage,
                "version": agent.version,
                "template": f"templates/agents/{agent.name}.md",
            }
            for agent in templates
        ],
        "commands": [
            {
                "workflow": command.workflow,
                "version": command.version,
                "template": f"templates/commands/{command.workflow}.md",
            }
            for command in commands
        ],
    }
    (directory / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return load_bundle(directory, package_version)


def write_release(directory: Path, release: Release) -> Bundle:
    return write_bundle(
        directory,
        package_version=release.package_version,
        skills=release.skills,
        agents=release.agents,
        commands=release.commands,
    )


def use_bundle(monkeypatch: pytest.MonkeyPatch, bundle: Bundle) -> None:
    """Make every command use ``bundle`` as the bundle of the installed package."""
    monkeypatch.setattr(asset_bundle, "packaged_bundle", lambda: bundle)


RELEASE_V1 = Release(
    package_version="1.0.0",
    skills=(
        SkillSpec(
            "sinsekvo-apply",
            "1",
            {
                "SKILL.md": skill_text("sinsekvo-apply", "Apply, version 1."),
                "references/states.md": b"States, version 1.\n",
            },
        ),
        SkillSpec("sinsekvo-verify", "1", {"SKILL.md": skill_text("sinsekvo-verify", "Verify.")}),
        SkillSpec("sinsekvo-resume", "1", {"SKILL.md": skill_text("sinsekvo-resume", "Resume.")}),
    ),
    agents=(
        *default_agents(),
        AgentSpec(name="sinsekvo-openspec-verify", stage="verify"),
    ),
    commands=(
        CommandSpec("apply", "1", b"Run the sinsekvo-apply skill.\n"),
        CommandSpec("resume", "1", b"Run the sinsekvo-resume skill.\n"),
    ),
)

RELEASE_V2 = Release(
    package_version="2.0.0",
    skills=(
        SkillSpec(
            "sinsekvo-apply",
            "2",
            {
                "SKILL.md": skill_text("sinsekvo-apply", "Apply, version 2."),
                "references/states.md": b"States, version 1.\n",
            },
        ),
        SkillSpec("sinsekvo-verify", "1", {"SKILL.md": skill_text("sinsekvo-verify", "Verify.")}),
        SkillSpec("sinsekvo-status", "1", {"SKILL.md": skill_text("sinsekvo-status", "Status.")}),
    ),
    commands=(
        CommandSpec("apply", "1", b"Run the sinsekvo-apply skill.\n"),
        CommandSpec("status", "1", b"Run the sinsekvo-status skill.\n"),
    ),
)


@pytest.fixture
def release_v1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bundle:
    """The synthetic release 1.0.0, in use as the installed bundle."""
    bundle = write_release(tmp_path / "bundle-v1", RELEASE_V1)
    use_bundle(monkeypatch, bundle)
    return bundle


def upgrade_to_v2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bundle:
    """Replace the installed bundle with the synthetic release 2.0.0."""
    bundle = write_release(tmp_path / "bundle-v2", RELEASE_V2)
    use_bundle(monkeypatch, bundle)
    return bundle

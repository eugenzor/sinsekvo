"""The asset bundle of a release: its index and every file the index lists.

The index ``resources/index.json`` is the only description of the assets a
release carries. Everything is read into memory through the resource
interface, so a wheel needs no source checkout, and a bundle written to a
temporary directory loads the same way, which is how tests simulate releases.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources.abc import Traversable
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, ValidationError

import sinsekvo
from sinsekvo.agents.router import Stage
from sinsekvo.core.frontmatter import split_front_matter
from sinsekvo.core.identifiers import IdentifierKind, validate_identifier
from sinsekvo.core.paths import validate_relative_path
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.persistence.records import RuntimeRecord, describe_validation_error
from sinsekvo.resources import resource_root

INDEX_FILE = "index.json"
SKILLS_DIRECTORY = "skills"
SUPPORTED_INDEX_VERSION = 1
VERSION_MAX_LENGTH = 32
BUNDLE_INVALID = "bundle.invalid"
BUNDLE_REMEDIATION = (
    "reinstall the Sinsekvo package; its bundled agent assets are incomplete or invalid"
)

AssetKind = Literal["skill", "agent", "command"]
ASSET_KINDS: tuple[AssetKind, ...] = ("skill", "agent", "command")


def _input_check(check: Callable[[str], object]) -> Callable[[str], str]:
    def validate(value: str) -> str:
        try:
            check(value)
        except InvalidInputError as error:
            raise ValueError(error.message) from error
        return value

    return validate


def _check_version(value: str) -> str:
    if not 1 <= len(value) <= VERSION_MAX_LENGTH:
        raise ValueError(f"version must have 1 to {VERSION_MAX_LENGTH} characters")
    if any(character.isspace() or not character.isprintable() for character in value):
        raise ValueError("version must not contain whitespace or control characters")
    return value


AssetName = Annotated[
    str,
    AfterValidator(_input_check(lambda value: validate_identifier(value, IdentifierKind.ASSET))),
]
AssetVersion = Annotated[str, AfterValidator(_check_version)]


def canonical_relative_path(value: str) -> str:
    """A relative path without traversal, written in exactly one way.

    ``a/./b`` or ``a//b`` name the same file as ``a/b``; accepting them would let
    two manifest entries, or an entry and a required file, alias one file.
    """
    validate_relative_path(value)
    if str(PurePosixPath(value)) != value or value == ".":
        raise InvalidInputError(
            f"path {value!r} is not in canonical form (no `.`, empty or trailing components)",
            code="path.invalid",
        )
    return value


BundlePath = Annotated[str, AfterValidator(_input_check(canonical_relative_path))]


class SkillEntry(RuntimeRecord):
    name: AssetName
    version: AssetVersion
    files: list[BundlePath] = Field(min_length=1)


class AgentEntry(RuntimeRecord):
    name: AssetName
    stage: Stage
    version: AssetVersion
    template: BundlePath


class CommandEntry(RuntimeRecord):
    workflow: AssetName
    version: AssetVersion
    template: BundlePath


class BundleIndex(RuntimeRecord):
    """The content of ``index.json``."""

    schema_version: int
    skills: list[SkillEntry]
    agents: list[AgentEntry]
    commands: list[CommandEntry]


@dataclass(frozen=True)
class SkillAsset:
    """A skill and its files, keyed by their path inside the skill's directory."""

    name: str
    version: str
    files: tuple[tuple[str, bytes], ...]


@dataclass(frozen=True)
class AgentTemplate:
    """A subagent template: the worker it defines, its stage and its text."""

    name: str
    stage: Stage
    version: str
    description: str
    instructions: str


@dataclass(frozen=True)
class CommandAsset:
    """A command wrapper that provides the invocation of one workflow."""

    workflow: str
    version: str
    content: bytes


@dataclass(frozen=True)
class Bundle:
    """Every asset of one release, read into memory."""

    package_version: str
    skills: tuple[SkillAsset, ...]
    agents: tuple[AgentTemplate, ...]
    commands: tuple[CommandAsset, ...]


def _invalid(message: str) -> IncompatibleEnvironmentError:
    return IncompatibleEnvironmentError(
        f"the asset bundle is invalid: {message}",
        code=BUNDLE_INVALID,
        remediation=BUNDLE_REMEDIATION,
    )


def _read(root: Traversable, relative: str) -> bytes:
    resource = root
    for part in validate_relative_path(relative).parts:
        resource = resource.joinpath(part)
    if not resource.is_file():
        raise _invalid(f"the index lists {relative}, which the bundle does not contain")
    try:
        return resource.read_bytes()
    except OSError as error:
        raise _invalid(f"{relative} cannot be read: {error}") from error


def _parse_index(root: Traversable) -> BundleIndex:
    raw = _read(root, INDEX_FILE)
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _invalid(f"{INDEX_FILE} is not valid JSON: {error}") from error
    version = data.get("schemaVersion") if isinstance(data, dict) else None
    if version != SUPPORTED_INDEX_VERSION:
        raise _invalid(
            f"{INDEX_FILE} has schemaVersion {version!r}; this release reads "
            f"{SUPPORTED_INDEX_VERSION}"
        )
    try:
        return BundleIndex.model_validate_json(raw)
    except ValidationError as error:
        raise _invalid(f"{INDEX_FILE}: {describe_validation_error(error)}") from error


def _require_unique(kind: str, names: list[str]) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise _invalid(f"the index lists the {kind} `{name}` twice")
        seen.add(name)


def _template(entry: AgentEntry, data: bytes) -> AgentTemplate:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise _invalid(f"{entry.template} is not UTF-8") from error
    front_matter = split_front_matter(text)
    fields = None if front_matter is None else front_matter.data
    if (
        front_matter is None
        or not isinstance(fields, dict)
        or set(fields) != {"description"}
        or not isinstance(fields["description"], str)
        or not fields["description"].strip()
    ):
        raise _invalid(
            f"{entry.template} must start with front matter that holds only a description"
        )
    instructions = front_matter.body.lstrip("\n")
    if not instructions.strip():
        raise _invalid(f"{entry.template} holds no instructions")
    return AgentTemplate(
        name=entry.name,
        stage=entry.stage,
        version=entry.version,
        description=fields["description"],
        instructions=instructions,
    )


def load_bundle(root: Traversable, package_version: str) -> Bundle:
    """Read the index below ``root`` and every file it lists, or fail with ``bundle.invalid``."""
    index = _parse_index(root)
    _require_unique("skill", [skill.name for skill in index.skills])
    _require_unique("subagent template", [agent.name for agent in index.agents])
    _require_unique("command wrapper", [command.workflow for command in index.commands])
    skills = []
    for skill in index.skills:
        _require_unique(f"file of skill {skill.name}:", skill.files)
        files = tuple(
            (file, _read(root, f"{SKILLS_DIRECTORY}/{skill.name}/{file}")) for file in skill.files
        )
        skills.append(SkillAsset(skill.name, skill.version, files))
    agents = tuple(_template(agent, _read(root, agent.template)) for agent in index.agents)
    commands = tuple(
        CommandAsset(command.workflow, command.version, _read(root, command.template))
        for command in index.commands
    )
    return Bundle(
        package_version=package_version,
        skills=tuple(skills),
        agents=agents,
        commands=commands,
    )


def packaged_bundle() -> Bundle:
    """The bundle of the installed package. Tests replace this one function."""
    return load_bundle(resource_root(), sinsekvo.__version__)

"""The project configuration: schema, defaults, loading and digest."""

import copy
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Final, Literal

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import resolve_within, validate_relative_path
from sinsekvo.errors import InvalidInputError
from sinsekvo.resources import DEFAULT_CONFIG_TEMPLATE, read_resource_bytes

SUPPORTED_SCHEMA_VERSION = 1
VERIFY_STAGE = "verify"
LEGACY_VERIFY_KEY = "openspec.models.verify"
MODEL_MAX_LENGTH = 128

Effort = Literal["low", "medium", "high", "xhigh", "max"]
StageName = Literal["explore", "propose", "apply", "verify", "archive"]


def _check_model(value: str) -> str:
    if not value:
        raise ValueError("model must not be empty")
    if len(value) > MODEL_MAX_LENGTH:
        raise ValueError(f"model must be at most {MODEL_MAX_LENGTH} characters")
    if any(character.isspace() or not character.isprintable() for character in value):
        raise ValueError("model must not contain whitespace or control characters")
    return value


def is_model_id(value: str) -> bool:
    """Whether ``value`` is a model identifier the configuration would accept."""
    try:
        _check_model(value)
    except ValueError:
        return False
    return True


def _check_non_empty(value: str) -> str:
    if not value.strip() or "\0" in value:
        raise ValueError("value must not be empty")
    return value


def _check_relative_path(value: str) -> str:
    try:
        validate_relative_path(value)
    except InvalidInputError as error:
        raise ValueError(error.message) from error
    return value


def _check_commands(value: list[list[str]]) -> list[list[str]]:
    for command in value:
        if not command:
            raise ValueError("each check must be a non-empty array of arguments")
        if any(not argument or "\0" in argument for argument in command):
            raise ValueError("check arguments must be non-empty strings")
    return value


def _check_repair_patterns(value: list[str]) -> list[str]:
    """Relative path patterns with ``/`` as the separator; ``..`` and ``\\`` are refused."""
    for pattern in value:
        if not pattern or pattern.strip() != pattern or "\0" in pattern:
            raise ValueError("each pattern must be a non-empty path pattern")
        if "\\" in pattern:
            raise ValueError(f"pattern {pattern!r} must use `/` as its separator")
        if pattern.startswith("/"):
            raise ValueError(f"pattern {pattern!r} must be relative to the repository root")
        if any(segment in ("", "..") for segment in pattern.split("/")):
            raise ValueError(f"pattern {pattern!r} must not have an empty or `..` segment")
    return value


ModelId = Annotated[str, AfterValidator(_check_model)]
NonEmptyText = Annotated[str, AfterValidator(_check_non_empty)]
RelativePath = Annotated[str, AfterValidator(_check_relative_path)]
CheckCommands = Annotated[list[list[str]], AfterValidator(_check_commands)]
RepairPatterns = Annotated[list[str], AfterValidator(_check_repair_patterns)]


class _Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, populate_by_name=True)


class StageModel(_Settings):
    """The requested model and reasoning effort of one stage."""

    model: ModelId
    effort: Effort


class OpenSpecModels(_Settings):
    explore: StageModel
    propose: StageModel
    apply: StageModel
    archive: StageModel


class OpenSpecSettings(_Settings):
    root: RelativePath
    executable: NonEmptyText
    profile: NonEmptyText
    schema_name: Literal["spec-driven"] = Field(alias="schema")
    models: OpenSpecModels


class AgentSettings(_Settings):
    provider: Literal["claude-code", "codex"]
    delegation: Literal["native-subagent"]


class AdaptiveRepairSettings(_Settings):
    """Which files outside an item may be repaired, and how many repairs a plan may have."""

    paths: RepairPatterns
    max_per_plan: int = Field(ge=1)


class ExecutionSettings(_Settings):
    max_attempts_per_stage: int = Field(ge=1)
    stop_on_failure: bool
    allow_dirty_worktree: bool
    archive_plan_automatically: bool
    auto_commit: bool
    adaptive_repair: AdaptiveRepairSettings


class VerificationSettings(_Settings):
    model: ModelId
    effort: Effort
    item_checks: CheckCommands
    final_checks: CheckCommands


class CodexStageModel(_Settings):
    """The Codex model and reasoning effort of one stage.

    The effort is any token: Codex's levels depend on the model and the client,
    so it is passed on unchanged.
    """

    model: ModelId
    effort: ModelId


class CodexSettings(_Settings):
    """The explicit Codex mapping. It has no defaults: Claude models never reach Codex."""

    models: dict[StageName, CodexStageModel]


class PriceRates(_Settings):
    """The rates of one model in US dollars per million tokens, each zero or greater."""

    input: float = Field(ge=0, allow_inf_nan=False)
    output: float = Field(ge=0, allow_inf_nan=False)
    cache_write: float = Field(ge=0, allow_inf_nan=False)
    cache_read: float = Field(ge=0, allow_inf_nan=False)


class SinsekvoConfig(_Settings):
    """The fully resolved ``sinsekvo/config.yaml``."""

    schema_version: Literal[1]
    openspec: OpenSpecSettings
    agent: AgentSettings
    execution: ExecutionSettings
    verification: VerificationSettings
    codex: CodexSettings | None = None
    # Rates per model identifier, exactly as a worker transcript names the model.
    pricing: dict[ModelId, PriceRates] = Field(default_factory=dict)


@dataclass(frozen=True)
class LegacyFinding:
    """A setting from an older configuration format that needs migration."""

    key: str
    message: str
    remediation: str


@dataclass(frozen=True)
class LoadedConfig:
    """A resolved configuration together with facts about its source."""

    config: SinsekvoConfig
    digest: str
    source: str
    legacy_findings: tuple[LegacyFinding, ...]
    # Dotted keys of the bundled defaults that the file omits, sorted.
    defaulted: tuple[str, ...]


def default_config_bytes() -> bytes:
    """The bundled default configuration, byte for byte."""
    return read_resource_bytes(DEFAULT_CONFIG_TEMPLATE)


def _default_data() -> dict[str, Any]:
    data = yaml.safe_load(default_config_bytes())
    if not isinstance(data, dict):
        raise RuntimeError("the bundled configuration template is not a mapping")
    return data


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, Mapping):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _lookup(data: Mapping[str, Any], *keys: str) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, Mapping) or key not in current:
            return None
        current = current[key]
    return current


def _extract_legacy(data: dict[str, Any]) -> tuple[LegacyFinding, ...]:
    models = _lookup(data, "openspec", "models")
    if not isinstance(models, dict) or VERIFY_STAGE not in models:
        return ()
    del models[VERIFY_STAGE]
    return (
        LegacyFinding(
            key=LEGACY_VERIFY_KEY,
            message=(
                f"legacy setting `{LEGACY_VERIFY_KEY}` is present and is not applied; "
                "verification is configured under `verification`"
            ),
            remediation=(
                f"move the values of `{LEGACY_VERIFY_KEY}` to `verification.model` and "
                f"`verification.effort`, then delete `{LEGACY_VERIFY_KEY}`"
            ),
        ),
    )


def _leaf_keys(data: Mapping[str, Any], prefix: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    leaves: list[tuple[str, ...]] = []
    for key, value in data.items():
        path = (*prefix, str(key))
        if isinstance(value, Mapping) and value:
            leaves.extend(_leaf_keys(value, path))
        else:
            leaves.append(path)
    return leaves


def _contains(data: Mapping[str, Any], keys: tuple[str, ...]) -> bool:
    current: Any = data
    for key in keys:
        if not isinstance(current, Mapping) or key not in current:
            return False
        current = current[key]
    return True


def _defaulted(user_data: Mapping[str, Any]) -> tuple[str, ...]:
    """The leaf settings of the bundled defaults that ``user_data`` does not set."""
    return tuple(
        sorted(
            ".".join(keys) for keys in _leaf_keys(_default_data()) if not _contains(user_data, keys)
        )
    )


def _format_validation_error(error: ValidationError) -> str:
    problems = []
    for detail in error.errors():
        location = ".".join(str(part) for part in detail["loc"]) or "<root>"
        message = detail["msg"]
        if detail["type"] == "extra_forbidden":
            message = "unknown key"
        problems.append(f"{location}: {message}")
    return "; ".join(problems)


# Settings that do not affect how a stage executes; changing them changes no provenance.
_OUTSIDE_DIGEST: Final = frozenset({"pricing"})


def config_digest(config: SinsekvoConfig) -> str:
    """A digest that depends only on the resolved values that affect execution.

    ``pricing`` is left out: rates entered during a plan must not demand an
    acknowledgement of changed provenance at the next ``run start``.
    """
    canonical = json.dumps(
        config.model_dump(mode="json", by_alias=True, exclude=set(_OUTSIDE_DIGEST)),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return sha256_digest(canonical.encode("utf-8"))


def resolve_config(user_data: Mapping[str, Any], *, source: str) -> LoadedConfig:
    """Validate ``user_data`` after filling omitted values from the defaults."""
    data = copy.deepcopy(dict(user_data))
    version = data.get("schema_version", SUPPORTED_SCHEMA_VERSION)
    if type(version) is not int or version != SUPPORTED_SCHEMA_VERSION:
        raise InvalidInputError(
            f"invalid configuration {source}: schema_version {version!r} is not supported",
            code="config.unsupported_schema_version",
            remediation=(
                f"this release reads schema_version {SUPPORTED_SCHEMA_VERSION}; "
                "an explicit migration is required"
            ),
        )
    legacy = _extract_legacy(data)
    merged = _deep_merge(_default_data(), data)
    try:
        config = SinsekvoConfig.model_validate(merged)
    except ValidationError as error:
        raise InvalidInputError(
            f"invalid configuration {source}: {_format_validation_error(error)}",
            code="config.invalid",
        ) from error
    return LoadedConfig(
        config=config,
        digest=config_digest(config),
        source=source,
        legacy_findings=legacy,
        defaulted=_defaulted(data),
    )


def default_config() -> LoadedConfig:
    """The bundled defaults as a resolved configuration."""
    return resolve_config({}, source="<bundled defaults>")


def load_config(path: Path, *, root: Path) -> LoadedConfig:
    """Read and validate a configuration file. The file is never written."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise InvalidInputError(
            f"configuration {path} cannot be read: {error}", code="config.unreadable"
        ) from error
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise InvalidInputError(
            f"configuration {path} is not valid YAML: {error}", code="config.malformed"
        ) from error
    if not isinstance(data, dict):
        raise InvalidInputError(
            f"configuration {path} must be a YAML mapping", code="config.malformed"
        )
    loaded = resolve_config(data, source=str(path))
    resolve_within(root, loaded.config.openspec.root)
    return loaded

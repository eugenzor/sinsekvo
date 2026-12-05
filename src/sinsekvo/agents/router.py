"""Resolution of each lifecycle stage to a worker, model and effort."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from sinsekvo.config import LoadedConfig, StageModel
from sinsekvo.errors import InvalidInputError

SkillOwner = Literal["openspec", "sinsekvo"]

CODEX_PROVIDER = "codex"
CODEX_MODELS_MISSING = "routing.codex_models_missing"
CLAUDE_ALIASES = frozenset({"fable", "opus", "sonnet", "haiku", "default", "inherit"})
CLAUDE_MODEL_PREFIX = "claude-"


class Stage(StrEnum):
    """The stages of one plan item, in execution order."""

    EXPLORE = "explore"
    PROPOSE = "propose"
    APPLY = "apply"
    VERIFY = "verify"
    ARCHIVE = "archive"


WORKERS: dict[Stage, str] = {
    Stage.EXPLORE: "sinsekvo-openspec-explore",
    Stage.PROPOSE: "sinsekvo-openspec-propose",
    Stage.APPLY: "sinsekvo-openspec-apply",
    Stage.VERIFY: "sinsekvo-verify",
    Stage.ARCHIVE: "sinsekvo-openspec-archive",
}


@dataclass(frozen=True)
class StageRoute:
    """Where one stage is delegated and with which requested settings."""

    stage: Stage
    worker: str
    model: str
    effort: str
    skill_owner: SkillOwner


def is_claude_alias(model: str) -> bool:
    """Whether ``model`` names a Claude model and so cannot be sent to Codex."""
    return model in CLAUDE_ALIASES or model.startswith(CLAUDE_MODEL_PREFIX)


def _stage_settings(loaded: LoadedConfig, stage: Stage) -> StageModel:
    config = loaded.config
    if stage is Stage.VERIFY:
        # Verification is configured on its own and never inherits Apply.
        return StageModel(model=config.verification.model, effort=config.verification.effort)
    models = config.openspec.models
    return {
        Stage.EXPLORE: models.explore,
        Stage.PROPOSE: models.propose,
        Stage.APPLY: models.apply,
        Stage.ARCHIVE: models.archive,
    }[stage]


def codex_unmapped_stages(loaded: LoadedConfig) -> tuple[str, ...]:
    """The stages, in execution order, without a usable entry in ``codex.models``."""
    codex = loaded.config.codex
    models = {} if codex is None else codex.models
    return tuple(
        stage.value
        for stage in Stage
        if stage.value not in models or is_claude_alias(models[stage.value].model)
    )


def codex_models_missing(stages: tuple[str, ...]) -> InvalidInputError:
    """The error for Codex stages without a usable mapping."""
    return InvalidInputError(
        "missing Codex model mappings for stages: " + ", ".join(stages),
        code=CODEX_MODELS_MISSING,
        remediation=(
            "set `model` and `effort` for every stage under `codex.models` in "
            "sinsekvo/config.yaml; Claude models are never sent to Codex"
        ),
    )


def _codex_settings(loaded: LoadedConfig) -> dict[Stage, tuple[str, str]]:
    missing = codex_unmapped_stages(loaded)
    if missing or loaded.config.codex is None:
        raise codex_models_missing(missing)
    models = loaded.config.codex.models
    return {stage: (models[stage.value].model, models[stage.value].effort) for stage in Stage}


def _claude_settings(loaded: LoadedConfig) -> dict[Stage, tuple[str, str]]:
    settings = {stage: _stage_settings(loaded, stage) for stage in Stage}
    return {stage: (value.model, value.effort) for stage, value in settings.items()}


def adapter_routes(loaded: LoadedConfig, adapter: str) -> dict[Stage, StageRoute]:
    """Resolve every stage for the definitions of ``adapter``, in execution order.

    Claude Code stages come from ``openspec.models`` and ``verification``;
    Codex stages only from ``codex.models``.
    """
    settings = _codex_settings(loaded) if adapter == CODEX_PROVIDER else _claude_settings(loaded)
    return {
        stage: StageRoute(
            stage=stage,
            worker=WORKERS[stage],
            model=settings[stage][0],
            effort=settings[stage][1],
            skill_owner="sinsekvo" if stage is Stage.VERIFY else "openspec",
        )
        for stage in Stage
    }


def resolve_routes(loaded: LoadedConfig) -> dict[Stage, StageRoute]:
    """Resolve every stage for the configured provider, in execution order."""
    return adapter_routes(loaded, loaded.config.agent.provider)

"""Resolution of each lifecycle stage to a worker, model and effort."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from sinsekvo.config import LoadedConfig, StageModel
from sinsekvo.errors import InvalidInputError

SkillOwner = Literal["openspec", "sinsekvo"]

CODEX_PROVIDER = "codex"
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


def _require_codex_models(loaded: LoadedConfig, settings: dict[Stage, StageModel]) -> None:
    missing = [
        stage.value
        for stage in Stage
        if stage.value not in loaded.explicit_stage_models or is_claude_alias(settings[stage].model)
    ]
    if missing:
        raise InvalidInputError(
            "missing Codex model mappings for stages: " + ", ".join(missing),
            code="routing.codex_models_missing",
            remediation=(
                "set an explicit Codex model for every stage under `openspec.models` and "
                "`verification.model`; Claude aliases cannot be used with Codex"
            ),
        )


def resolve_routes(loaded: LoadedConfig) -> dict[Stage, StageRoute]:
    """Resolve every stage of the active configuration, in execution order."""
    settings = {stage: _stage_settings(loaded, stage) for stage in Stage}
    if loaded.config.agent.provider == CODEX_PROVIDER:
        _require_codex_models(loaded, settings)
    return {
        stage: StageRoute(
            stage=stage,
            worker=WORKERS[stage],
            model=settings[stage].model,
            effort=settings[stage].effort,
            skill_owner="sinsekvo" if stage is Stage.VERIFY else "openspec",
        )
        for stage in Stage
    }

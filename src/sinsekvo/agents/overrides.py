"""Model and effort overrides that Claude Code exposes outside a subagent definition.

Sources, read on 2026-12-05 and checked in the installed Claude Code 2.1.332:
code.claude.com/docs/en/sub-agents, /model-config, /settings and
/managed-settings. Only what a definition's frontmatter cannot win against is
reported:

- ``CLAUDE_CODE_SUBAGENT_MODEL_FORCE`` makes Claude Code ignore the
  frontmatter model of every subagent (truthy values ``1``, ``true``,
  ``yes``, ``on`` as the binary tests them);
- ``CLAUDE_CODE_EFFORT_LEVEL`` takes precedence over the frontmatter effort;
- a non-empty ``availableModels`` restricts the frontmatter model, and a
  blocked request runs on a fallback model instead of failing;
- ``ANTHROPIC_DEFAULT_<ALIAS>_MODEL`` pins the identifier an alias resolves to.

Not reported, because a definition's own value wins or no effect on model or
effort is documented: ``CLAUDE_CODE_SUBAGENT_MODEL`` and
``CLAUDE_CODE_SUBAGENT_EFFORT`` (defaults for a definition without a value),
the session's ``model``, ``effortLevel`` and ``modelSettings``,
``CLAUDE_CODE_DISABLE_THINKING`` and ``MAX_THINKING_TOKENS``.

Sources are read independently and their precedence is not modelled: a
conflicting value in any source is reported with that source. The effective
settings of a worker are never observable here.
"""

import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sinsekvo.agents.capabilities import CLAUDE_ALIASES, effort_unsupported
from sinsekvo.agents.router import Stage, StageRoute

SourceKind = Literal["environment", "managed", "local", "project", "user"]

FORCE_MODEL = "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"
EFFORT_LEVEL = "CLAUDE_CODE_EFFORT_LEVEL"
AVAILABLE_MODELS = "availableModels"
ALIAS_PINS = {alias: f"ANTHROPIC_DEFAULT_{alias.upper()}_MODEL" for alias in sorted(CLAUDE_ALIASES)}
OVERRIDE_VARIABLES = (FORCE_MODEL, EFFORT_LEVEL, *ALIAS_PINS.values())
TRUTHY = frozenset({"1", "true", "yes", "on"})

_MANAGED_DIRECTORIES = {
    "linux": Path("/etc/claude-code"),
    "darwin": Path("/Library/Application Support/ClaudeCode"),
}
MANAGED_FILE = "managed-settings.json"
MANAGED_DROP_INS = "managed-settings.d"


def managed_settings_files(platform: str = sys.platform) -> tuple[Path, ...]:
    """The documented managed settings files of ``platform``, drop-ins in name order."""
    directory = _MANAGED_DIRECTORIES.get(platform)
    if directory is None:
        return ()
    drop_ins = directory / MANAGED_DROP_INS
    extra = sorted(drop_ins.glob("*.json")) if drop_ins.is_dir() else []
    return (directory / MANAGED_FILE, *extra)


@dataclass(frozen=True)
class HostEnvironment:
    """Where Claude Code's environment and settings come from on this machine."""

    environ: Mapping[str, str]
    home: Path
    root: Path
    managed_files: tuple[Path, ...]

    @classmethod
    def current(cls, root: Path, home: Path) -> "HostEnvironment":
        return cls(dict(os.environ), home, root, managed_settings_files())

    def settings_files(self) -> list[tuple[SourceKind, Path]]:
        return [
            *(("managed", path) for path in self.managed_files),
            ("local", self.root / ".claude" / "settings.local.json"),
            ("project", self.root / ".claude" / "settings.json"),
            ("user", self.home / ".claude" / "settings.json"),
        ]


@dataclass(frozen=True)
class Source:
    """One inspected source and the values read from it."""

    kind: SourceKind
    path: Path | None
    env: Mapping[str, str] = field(default_factory=dict)
    available_models: Sequence[str] | None = None

    @property
    def label(self) -> str:
        return "the environment" if self.path is None else str(self.path)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "path": None if self.path is None else str(self.path)}


@dataclass(frozen=True)
class Override:
    """One detected value that changes, or pins, the model or effort of some stages."""

    source: Source
    setting: str
    value: str
    stages: tuple[str, ...]
    conflict: bool
    message: str

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source.label,
            "sourceKind": self.source.kind,
            "setting": self.setting,
            "value": self.value,
            "stages": list(self.stages),
            "conflict": self.conflict,
            "message": self.message,
        }


@dataclass(frozen=True)
class Detection:
    sources: tuple[Source, ...]
    overrides: tuple[Override, ...]
    unreadable: tuple[str, ...]


def _read_settings(kind: SourceKind, path: Path) -> Source | str | None:
    """The source, ``None`` if the file is absent, or why it cannot be read."""
    if not path.exists():
        return None
    try:
        document = json.loads(path.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return f"{path} cannot be read as JSON ({error})"
    if not isinstance(document, dict):
        return f"{path} is not a JSON object"
    env = document.get("env", {})
    models = document.get(AVAILABLE_MODELS)
    if not isinstance(env, dict) or not all(isinstance(value, str) for value in env.values()):
        return f"`env` in {path} is not an object of strings"
    if models is not None and (
        not isinstance(models, list) or not all(isinstance(model, str) for model in models)
    ):
        return f"`{AVAILABLE_MODELS}` in {path} is not a list of strings"
    return Source(kind, path, {str(key): value for key, value in env.items()}, models)


def read_sources(host: HostEnvironment) -> tuple[list[Source], list[str]]:
    """Every source that exists, and a message for each that cannot be read."""
    sources = [Source("environment", None, dict(host.environ))]
    unreadable = []
    for kind, path in host.settings_files():
        result = _read_settings(kind, path)
        if isinstance(result, Source):
            sources.append(result)
        elif isinstance(result, str):
            unreadable.append(result)
    return sources, unreadable


def permits(available: Sequence[str], model: str) -> bool:
    """Whether a non-empty ``availableModels`` list lets ``model`` be requested."""
    for entry in available:
        if entry == model:
            return True
        if model in CLAUDE_ALIASES and entry.startswith(f"claude-{model}-"):
            return True
        if entry in CLAUDE_ALIASES and model.startswith(f"claude-{entry}-"):
            return True
    return False


def _stages(routes: Mapping[Stage, StageRoute], selected: Sequence[StageRoute]) -> tuple[str, ...]:
    chosen = {route.stage for route in selected}
    return tuple(stage.value for stage in routes if stage in chosen)


def _source_overrides(source: Source, routes: Mapping[Stage, StageRoute]) -> list[Override]:
    found = []
    every = list(routes.values())
    force = source.env.get(FORCE_MODEL)
    if force is not None and force.strip().lower() in TRUTHY:
        found.append(
            Override(
                source,
                FORCE_MODEL,
                force,
                _stages(routes, every),
                True,
                "Claude Code ignores the model of every subagent definition",
            )
        )
    level = source.env.get(EFFORT_LEVEL)
    if level is not None:
        differing = [route for route in every if route.effort != level]
        if differing:
            found.append(
                Override(
                    source,
                    EFFORT_LEVEL,
                    level,
                    _stages(routes, differing),
                    True,
                    f"Claude Code runs every subagent with effort `{level}` instead of the "
                    "configured effort",
                )
            )
    if source.available_models:
        blocked = [route for route in every if not permits(source.available_models, route.model)]
        if blocked:
            excluded = list(dict.fromkeys(route.model for route in blocked))
            subject = (
                f"the configured model {excluded[0]} is"
                if len(excluded) == 1
                else f"the configured models {', '.join(excluded)} are"
            )
            found.append(
                Override(
                    source,
                    AVAILABLE_MODELS,
                    ", ".join(source.available_models),
                    _stages(routes, blocked),
                    True,
                    f"{subject} not permitted, so Claude Code would substitute another model",
                )
            )
    for alias, variable in ALIAS_PINS.items():
        pinned = source.env.get(variable)
        users = [route for route in every if route.model == alias]
        if pinned is None or not users:
            continue
        lacking = [route for route in users if effort_unsupported(pinned, route.effort)]
        found.append(
            Override(
                source,
                variable,
                pinned,
                _stages(routes, lacking or users),
                bool(lacking),
                f"the alias `{alias}` resolves to `{pinned}`"
                + (", which does not support the configured effort" if lacking else ""),
            )
        )
    return found


def detect_overrides(host: HostEnvironment, routes: Mapping[Stage, StageRoute]) -> Detection:
    """Every override in the environment and the Claude Code settings files."""
    sources, unreadable = read_sources(host)
    overrides = [found for source in sources for found in _source_overrides(source, routes)]
    return Detection(tuple(sources), tuple(overrides), tuple(unreadable))

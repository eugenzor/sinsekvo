"""Bundled resources and the default configuration template."""

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from sinsekvo.config import default_config, default_config_bytes
from sinsekvo.resources import DEFAULT_CONFIG_TEMPLATE, read_resource_bytes

SPECIFICATION = Path(__file__).parents[2] / "docs" / "sinsekvo-specification-v0.5.md"

# The recorded departures of the template from the example of section 12: the path of a
# value and what the template holds there. Each one is a deviation in docs/spec-review.md.
DEPARTURES: dict[tuple[str, ...], object] = {
    ("openspec", "models", "archive", "model"): "sonnet",  # DEV-32
    ("execution", "auto_commit"): True,  # DEV-31
    ("execution", "adaptive_repair"): {  # DEV-33
        "paths": ["tests/**", "test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"],
        "max_per_plan": 5,
    },
    ("pricing",): {},  # DEV-34
}
_ABSENT = object()


def _specification_example() -> str:
    text = SPECIFICATION.read_text(encoding="utf-8")
    match = re.search(r"Example `sinsekvo/config\.yaml`:\n\n```yaml\n(.*?)```", text, re.DOTALL)
    assert match is not None
    return match.group(1)


def test_template_is_read_through_the_package() -> None:
    assert read_resource_bytes(DEFAULT_CONFIG_TEMPLATE) == default_config_bytes()
    assert default_config_bytes().startswith(b"schema_version: 1\n")


def _value_at(document: dict[str, Any], path: tuple[str, ...]) -> object:
    value: Any = document
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return _ABSENT
        value = value[key]
    return value


def _put(document: dict[str, Any], path: tuple[str, ...], value: object) -> None:
    for key in path[:-1]:
        document = document[key]
    document[path[-1]] = value


def _example_with_departures() -> dict[str, Any]:
    example: dict[str, Any] = yaml.safe_load(_specification_example())
    for path, value in DEPARTURES.items():
        assert _value_at(example, path) != value, f"{'.'.join(path)} is no departure"
        _put(example, path, value)
    return example


def _template() -> dict[str, Any]:
    template: dict[str, Any] = yaml.safe_load(default_config_bytes())
    return template


def test_template_matches_the_specification_example() -> None:
    assert _template() == _example_with_departures()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("openspec", "models", "archive", "effort"), "high"),
        (("openspec", "models", "apply", "model"), "sonnet"),
        (("execution", "max_attempts_per_stage"), 3),
        (("execution", "unrecorded_key"), True),
    ],
)
def test_an_unrecorded_difference_from_the_example_fails(
    path: tuple[str, ...], value: object
) -> None:
    altered = copy.deepcopy(_template())
    _put(altered, path, value)

    assert altered != _example_with_departures()


def test_template_parses_to_the_documented_defaults() -> None:
    assert yaml.safe_load(default_config_bytes()) == {
        "schema_version": 1,
        "openspec": {
            "root": "openspec",
            "executable": "openspec",
            "profile": "core",
            "schema": "spec-driven",
            "models": {
                "explore": {"model": "fable", "effort": "high"},
                "propose": {"model": "fable", "effort": "high"},
                "apply": {"model": "opus", "effort": "medium"},
                "archive": {"model": "sonnet", "effort": "medium"},
            },
        },
        "agent": {"provider": "claude-code", "delegation": "native-subagent"},
        "execution": {
            "max_attempts_per_stage": 2,
            "stop_on_failure": True,
            "allow_dirty_worktree": False,
            "archive_plan_automatically": False,
            "auto_commit": True,
            "adaptive_repair": {
                "paths": ["tests/**", "test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"],
                "max_per_plan": 5,
            },
        },
        "verification": {
            "model": "fable",
            "effort": "high",
            "item_checks": [],
            "final_checks": [],
        },
        "pricing": {},
    }


def test_default_configuration_resolves() -> None:
    config = default_config().config

    assert config.schema_version == 1
    assert config.openspec.root == "openspec"
    assert config.openspec.executable == "openspec"
    assert config.openspec.profile == "core"
    assert config.openspec.schema_name == "spec-driven"
    assert config.agent.provider == "claude-code"
    assert config.agent.delegation == "native-subagent"
    assert config.execution.max_attempts_per_stage == 2
    assert config.execution.stop_on_failure is True
    assert config.execution.allow_dirty_worktree is False
    assert config.execution.archive_plan_automatically is False
    assert config.execution.auto_commit is True
    assert config.execution.adaptive_repair.paths == [
        "tests/**",
        "test/**",
        "**/__tests__/**",
        "**/*.test.*",
        "**/*.spec.*",
    ]
    assert config.execution.adaptive_repair.max_per_plan == 5
    assert config.verification.item_checks == []
    assert config.verification.final_checks == []

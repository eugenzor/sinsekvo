"""Bundled resources and the default configuration template."""

import re
from pathlib import Path

import yaml

from sinsekvo.config import default_config, default_config_bytes
from sinsekvo.resources import DEFAULT_CONFIG_TEMPLATE, read_resource_bytes

SPECIFICATION = Path(__file__).parents[2] / "docs" / "sinsekvo-specification-v0.5.md"


def _specification_example() -> str:
    text = SPECIFICATION.read_text(encoding="utf-8")
    match = re.search(r"Example `sinsekvo/config\.yaml`:\n\n```yaml\n(.*?)```", text, re.DOTALL)
    assert match is not None
    return match.group(1)


def test_template_is_read_through_the_package() -> None:
    assert read_resource_bytes(DEFAULT_CONFIG_TEMPLATE) == default_config_bytes()
    assert default_config_bytes().startswith(b"schema_version: 1\n")


def test_template_matches_the_specification_example() -> None:
    assert default_config_bytes().decode("utf-8") == _specification_example()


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
                "archive": {"model": "opus", "effort": "medium"},
            },
        },
        "agent": {"provider": "claude-code", "delegation": "native-subagent"},
        "execution": {
            "max_attempts_per_stage": 2,
            "stop_on_failure": True,
            "allow_dirty_worktree": False,
            "archive_plan_automatically": False,
        },
        "verification": {
            "model": "fable",
            "effort": "high",
            "item_checks": [],
            "final_checks": [],
        },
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
    assert config.verification.item_checks == []
    assert config.verification.final_checks == []

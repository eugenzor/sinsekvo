"""The stage capability table and the detection of Claude Code overrides."""

from pathlib import Path

import pytest

from sinsekvo.agents.capabilities import effort_unsupported, stage_findings
from sinsekvo.agents.overrides import (
    HostEnvironment,
    detect_overrides,
    managed_settings_files,
    permits,
)
from sinsekvo.agents.router import Stage, StageRoute, resolve_routes
from sinsekvo.config import default_config
from tests.fixtures.host import host_environment, write_settings

ROUTES = resolve_routes(default_config())


def _route(model: str, effort: str = "high", stage: Stage = Stage.APPLY) -> StageRoute:
    return StageRoute(stage, "sinsekvo-openspec-apply", model, effort, "openspec")


def _host(tmp_path: Path, **environ: str) -> HostEnvironment:
    return host_environment(tmp_path / "repo", tmp_path / "home", environ=environ)


# Capabilities


def test_default_routing_has_no_capability_finding() -> None:
    assert [f for route in ROUTES.values() for f in stage_findings("claude-code", route)] == []


@pytest.mark.parametrize("model", ["inherit", "default"])
def test_model_that_cannot_be_requested(model: str) -> None:
    (finding,) = stage_findings("claude-code", _route(model))

    assert finding.severity == "error"
    assert "orchestrator's model" in finding.message


@pytest.mark.parametrize("model", ["claude-opus-4-6", "claude-sonnet-4-6", "claude-opus-4-6[1m]"])
def test_effort_a_model_does_not_support(model: str) -> None:
    (finding,) = stage_findings("claude-code", _route(model, "xhigh"))

    assert finding.severity == "error"
    assert "apply" in finding.message
    assert model in finding.message
    assert "xhigh" in finding.message
    assert "lower effort" in finding.message


@pytest.mark.parametrize(
    ("model", "effort"),
    [("claude-opus-4-6", "high"), ("claude-opus-5-5", "xhigh"), ("claude-fable-9-9", "max")],
)
def test_unknown_or_supported_combination_has_no_finding(model: str, effort: str) -> None:
    assert stage_findings("claude-code", _route(model, effort)) == []
    assert not effort_unsupported(model, effort)


def test_model_that_is_not_a_claude_model_is_a_warning() -> None:
    (finding,) = stage_findings("claude-code", _route("gpt-x"))

    assert finding.severity == "warning"
    assert "not confirmed" in finding.message


def test_codex_stages_are_not_checked() -> None:
    assert stage_findings("codex", _route("inherit", "xhigh")) == []


# The permit rule of availableModels


@pytest.mark.parametrize(
    ("available", "model", "permitted"),
    [
        (["opus"], "opus", True),
        (["claude-opus-5-5"], "opus", True),
        (["opus"], "claude-opus-5-5", True),
        (["sonnet", "haiku"], "opus", False),
        (["claude-sonnet-5-5"], "opus", False),
        (["gpt-x"], "gpt-x", True),
        (["opus"], "claude-opusx", False),
    ],
)
def test_permit_rule(available: list[str], model: str, permitted: bool) -> None:
    assert permits(available, model) is permitted


# One test per row of the override table


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", " On "])
def test_forced_subagent_model(tmp_path: Path, value: str) -> None:
    detection = detect_overrides(_host(tmp_path, CLAUDE_CODE_SUBAGENT_MODEL_FORCE=value), ROUTES)

    (override,) = detection.overrides
    assert override.conflict
    assert override.stages == ("explore", "propose", "apply", "verify", "archive")
    assert "ignores the model of every subagent definition" in override.message
    assert override.source.kind == "environment"


@pytest.mark.parametrize("value", ["0", "false", "", "no"])
def test_force_that_is_not_truthy(tmp_path: Path, value: str) -> None:
    assert (
        detect_overrides(_host(tmp_path, CLAUDE_CODE_SUBAGENT_MODEL_FORCE=value), ROUTES).overrides
        == ()
    )


def test_effort_level_names_the_stages_it_replaces(tmp_path: Path) -> None:
    (override,) = detect_overrides(
        _host(tmp_path, CLAUDE_CODE_EFFORT_LEVEL="high"), ROUTES
    ).overrides

    assert override.conflict
    assert override.stages == ("apply", "archive")
    assert override.value == "high"


def test_effort_level_equal_to_every_stage(tmp_path: Path) -> None:
    routes = {
        stage: StageRoute(stage, route.worker, route.model, "high", route.skill_owner)
        for stage, route in ROUTES.items()
    }

    assert (
        detect_overrides(_host(tmp_path, CLAUDE_CODE_EFFORT_LEVEL="high"), routes).overrides == ()
    )


def test_effort_level_from_a_project_settings_file(tmp_path: Path) -> None:
    host = _host(tmp_path)
    settings = write_settings(
        tmp_path / "repo" / ".claude" / "settings.json",
        {"env": {"CLAUDE_CODE_EFFORT_LEVEL": "low"}},
    )

    (override,) = detect_overrides(host, ROUTES).overrides

    assert override.source.kind == "project"
    assert override.source.label == str(settings)
    assert override.stages == ("explore", "propose", "apply", "verify", "archive")


def test_restricted_model_list(tmp_path: Path) -> None:
    host = _host(tmp_path)
    write_settings(
        tmp_path / "home" / ".claude" / "settings.json", {"availableModels": ["fable", "haiku"]}
    )

    (override,) = detect_overrides(host, ROUTES).overrides

    assert override.source.kind == "user"
    assert override.setting == "availableModels"
    assert override.stages == ("apply", "archive")
    assert "the configured model opus is not permitted" in override.message
    assert "substitute another model" in override.message
    assert override.conflict


def test_empty_model_list_is_ignored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    write_settings(tmp_path / "repo" / ".claude" / "settings.local.json", {"availableModels": []})

    assert detect_overrides(host, ROUTES).overrides == ()


def test_pinned_alias_is_information(tmp_path: Path) -> None:
    (override,) = detect_overrides(
        _host(tmp_path, ANTHROPIC_DEFAULT_OPUS_MODEL="claude-opus-5-5"), ROUTES
    ).overrides

    assert not override.conflict
    assert override.stages == ("apply", "archive")
    assert "resolves to `claude-opus-5-5`" in override.message


def test_pinned_alias_without_the_stage_effort_is_a_conflict(tmp_path: Path) -> None:
    routes = dict(ROUTES)
    routes[Stage.APPLY] = _route("opus", "xhigh")

    (override,) = detect_overrides(
        _host(tmp_path, ANTHROPIC_DEFAULT_OPUS_MODEL="claude-opus-4-6"), routes
    ).overrides

    assert override.conflict
    assert override.stages == ("apply",)


def test_pinned_alias_that_no_stage_requests(tmp_path: Path) -> None:
    assert (
        detect_overrides(_host(tmp_path, ANTHROPIC_DEFAULT_HAIKU_MODEL="x"), ROUTES).overrides == ()
    )


def test_managed_and_local_settings_are_read(tmp_path: Path) -> None:
    managed = write_settings(
        tmp_path / "etc" / "managed-settings.json",
        {"env": {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"}},
    )
    write_settings(
        tmp_path / "repo" / ".claude" / "settings.local.json",
        {"env": {"CLAUDE_CODE_EFFORT_LEVEL": "max"}},
    )
    host = host_environment(tmp_path / "repo", tmp_path / "home", managed=managed)

    detection = detect_overrides(host, ROUTES)

    assert [(o.source.kind, o.setting) for o in detection.overrides] == [
        ("managed", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"),
        ("local", "CLAUDE_CODE_EFFORT_LEVEL"),
    ]
    assert [source.kind for source in detection.sources] == ["environment", "managed", "local"]


def test_values_that_are_not_reported(tmp_path: Path) -> None:
    host = _host(
        tmp_path,
        CLAUDE_CODE_SUBAGENT_MODEL="haiku",
        CLAUDE_CODE_SUBAGENT_EFFORT="low",
        CLAUDE_CODE_DISABLE_THINKING="1",
        MAX_THINKING_TOKENS="0",
        CLAUDE_EFFORT="low",
    )
    write_settings(
        tmp_path / "home" / ".claude" / "settings.json",
        {"model": "haiku", "effortLevel": "low", "modelSettings": {}},
    )

    assert detect_overrides(host, ROUTES).overrides == ()


@pytest.mark.parametrize(
    "document",
    ["{not json", "[]", {"env": []}, {"env": {"A": 1}}, {"availableModels": "opus"}],
)
def test_unreadable_settings_file(tmp_path: Path, document: object) -> None:
    host = _host(tmp_path)
    path = write_settings(tmp_path / "repo" / ".claude" / "settings.json", document)

    detection = detect_overrides(host, ROUTES)

    (problem,) = detection.unreadable
    assert str(path) in problem
    assert detection.overrides == ()


def test_documented_managed_paths() -> None:
    assert managed_settings_files("linux")[0] == Path("/etc/claude-code/managed-settings.json")
    assert managed_settings_files("darwin")[0] == Path(
        "/Library/Application Support/ClaudeCode/managed-settings.json"
    )
    assert managed_settings_files("win32") == ()

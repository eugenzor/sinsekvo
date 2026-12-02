"""Stage routing resolution."""

from pathlib import Path

import pytest

from sinsekvo.agents.router import Stage, is_claude_alias, resolve_routes
from sinsekvo.config import LoadedConfig, default_config, load_config
from sinsekvo.errors import InvalidInputError


def _load(root: Path, text: str) -> LoadedConfig:
    path = root / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path, root=root)


def test_default_routing() -> None:
    routes = resolve_routes(default_config())

    assert list(routes) == [
        Stage.EXPLORE,
        Stage.PROPOSE,
        Stage.APPLY,
        Stage.VERIFY,
        Stage.ARCHIVE,
    ]
    assert {stage.value: (route.model, route.effort) for stage, route in routes.items()} == {
        "explore": ("fable", "high"),
        "propose": ("fable", "high"),
        "apply": ("opus", "medium"),
        "verify": ("fable", "high"),
        "archive": ("opus", "medium"),
    }


def test_worker_names_and_skill_owners() -> None:
    routes = resolve_routes(default_config())

    assert {stage.value: route.worker for stage, route in routes.items()} == {
        "explore": "sinsekvo-openspec-explore",
        "propose": "sinsekvo-openspec-propose",
        "apply": "sinsekvo-openspec-apply",
        "verify": "sinsekvo-verify",
        "archive": "sinsekvo-openspec-archive",
    }
    assert {stage.value: route.skill_owner for stage, route in routes.items()} == {
        "explore": "openspec",
        "propose": "openspec",
        "apply": "openspec",
        "verify": "sinsekvo",
        "archive": "openspec",
    }


def test_custom_apply_settings_do_not_affect_other_stages(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\n"
        "openspec:\n  models:\n    apply:\n      model: sonnet\n      effort: low\n",
    )

    routes = resolve_routes(loaded)

    assert (routes[Stage.APPLY].model, routes[Stage.APPLY].effort) == ("sonnet", "low")
    assert (routes[Stage.ARCHIVE].model, routes[Stage.ARCHIVE].effort) == ("opus", "medium")
    assert (routes[Stage.EXPLORE].model, routes[Stage.EXPLORE].effort) == ("fable", "high")


def test_omitted_verification_defaults_to_fable_high_while_apply_differs(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\n"
        "openspec:\n  models:\n    apply:\n      model: sonnet\n      effort: low\n"
        "verification:\n  item_checks: []\n",
    )

    verify = resolve_routes(loaded)[Stage.VERIFY]

    assert (verify.model, verify.effort) == ("fable", "high")


def test_verification_configured_differently_from_apply(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\n"
        "openspec:\n  models:\n    apply:\n      model: sonnet\n      effort: medium\n"
        "verification:\n  model: opus\n  effort: max\n",
    )

    routes = resolve_routes(loaded)

    assert (routes[Stage.VERIFY].model, routes[Stage.VERIFY].effort) == ("opus", "max")
    assert (routes[Stage.APPLY].model, routes[Stage.APPLY].effort) == ("sonnet", "medium")


def test_codex_with_default_models_names_every_stage(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\nagent:\n  provider: codex\n")

    with pytest.raises(InvalidInputError) as raised:
        resolve_routes(loaded)

    assert raised.value.code == "routing.codex_models_missing"
    assert raised.value.exit_code == 2
    for stage in ("explore", "propose", "apply", "verify", "archive"):
        assert stage in raised.value.message
    assert raised.value.remediation is not None


def test_codex_with_explicit_claude_alias_is_still_missing(tmp_path: Path) -> None:
    text = (
        "schema_version: 1\n"
        "agent:\n  provider: codex\n"
        "openspec:\n  models:\n"
        "    explore: {model: gpt-x, effort: high}\n"
        "    propose: {model: gpt-x, effort: high}\n"
        "    apply: {model: opus, effort: medium}\n"
        "    archive: {model: claude-opus-5-5, effort: medium}\n"
        "verification:\n  model: gpt-x\n"
    )

    with pytest.raises(InvalidInputError) as raised:
        resolve_routes(_load(tmp_path, text))

    assert raised.value.message == "missing Codex model mappings for stages: apply, archive"


def test_codex_with_explicit_models_resolves(tmp_path: Path) -> None:
    text = (
        "schema_version: 1\n"
        "agent:\n  provider: codex\n"
        "openspec:\n  models:\n"
        "    explore: {model: gpt-x, effort: high}\n"
        "    propose: {model: gpt-x, effort: high}\n"
        "    apply: {model: gpt-y, effort: medium}\n"
        "    archive: {model: gpt-y, effort: medium}\n"
        "verification:\n  model: gpt-z\n  effort: high\n"
    )

    routes = resolve_routes(_load(tmp_path, text))

    assert [route.model for route in routes.values()] == [
        "gpt-x",
        "gpt-x",
        "gpt-y",
        "gpt-z",
        "gpt-y",
    ]


@pytest.mark.parametrize("model", ["fable", "opus", "sonnet", "haiku", "claude-fable-5-2"])
def test_claude_aliases_are_recognized(model: str) -> None:
    assert is_claude_alias(model)


def test_other_models_are_not_claude_aliases() -> None:
    assert not is_claude_alias("gpt-x")

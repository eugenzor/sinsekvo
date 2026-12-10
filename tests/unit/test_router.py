"""Stage routing resolution."""

from pathlib import Path

import pytest

from sinsekvo.agents.router import (
    Stage,
    adapter_routes,
    codex_unmapped_stages,
    is_claude_alias,
    resolve_routes,
)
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
        "archive": ("sonnet", "medium"),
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
    assert (routes[Stage.ARCHIVE].model, routes[Stage.ARCHIVE].effort) == ("sonnet", "medium")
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


CODEX_MAPPING = (
    "codex:\n  models:\n"
    "    explore: {model: gpt-x, effort: high}\n"
    "    propose: {model: gpt-x, effort: high}\n"
    "    apply: {model: gpt-y, effort: medium}\n"
    "    verify: {model: gpt-z, effort: xhigh}\n"
    "    archive: {model: gpt-y, effort: ultra}\n"
)


def test_codex_with_a_claude_alias_in_the_mapping_is_still_missing(tmp_path: Path) -> None:
    text = (
        "schema_version: 1\n"
        "agent:\n  provider: codex\n"
        "codex:\n  models:\n"
        "    explore: {model: gpt-x, effort: high}\n"
        "    propose: {model: gpt-x, effort: high}\n"
        "    apply: {model: opus, effort: medium}\n"
        "    verify: {model: fable, effort: high}\n"
        "    archive: {model: claude-opus-5-5, effort: medium}\n"
    )

    with pytest.raises(InvalidInputError) as raised:
        resolve_routes(_load(tmp_path, text))

    assert raised.value.message == "missing Codex model mappings for stages: apply, verify, archive"
    assert raised.value.remediation is not None
    assert "codex.models" in raised.value.remediation


def test_codex_with_an_incomplete_mapping_names_the_missing_stages(tmp_path: Path) -> None:
    text = (
        "schema_version: 1\nagent:\n  provider: codex\n"
        "codex:\n  models:\n    explore: {model: gpt-x, effort: high}\n"
    )
    loaded = _load(tmp_path, text)

    with pytest.raises(InvalidInputError) as raised:
        resolve_routes(loaded)

    assert raised.value.code == "routing.codex_models_missing"
    assert raised.value.message.endswith("propose, apply, verify, archive")
    assert codex_unmapped_stages(loaded) == ("propose", "apply", "verify", "archive")


def test_codex_with_a_complete_mapping_resolves(tmp_path: Path) -> None:
    routes = resolve_routes(
        _load(tmp_path, "schema_version: 1\nagent:\n  provider: codex\n" + CODEX_MAPPING)
    )

    assert [(route.worker, route.model, route.effort) for route in routes.values()] == [
        ("sinsekvo-openspec-explore", "gpt-x", "high"),
        ("sinsekvo-openspec-propose", "gpt-x", "high"),
        ("sinsekvo-openspec-apply", "gpt-y", "medium"),
        ("sinsekvo-verify", "gpt-z", "xhigh"),
        ("sinsekvo-openspec-archive", "gpt-y", "ultra"),
    ]


def test_explicit_openspec_stage_models_are_not_a_codex_mapping(tmp_path: Path) -> None:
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

    with pytest.raises(InvalidInputError) as raised:
        resolve_routes(_load(tmp_path, text))

    assert raised.value.message == (
        "missing Codex model mappings for stages: explore, propose, apply, verify, archive"
    )


def test_claude_routing_ignores_a_complete_codex_mapping(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\n" + CODEX_MAPPING)

    claude = {stage.value: (r.model, r.effort) for stage, r in resolve_routes(loaded).items()}

    assert claude == {
        stage.value: (r.model, r.effort) for stage, r in resolve_routes(default_config()).items()
    }
    assert adapter_routes(loaded, "claude-code") == resolve_routes(loaded)
    assert adapter_routes(loaded, "codex")[Stage.VERIFY].model == "gpt-z"


def test_codex_adapter_routes_without_a_mapping_fail(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError) as raised:
        adapter_routes(default_config(), "codex")

    assert raised.value.code == "routing.codex_models_missing"
    assert codex_unmapped_stages(default_config()) == (
        "explore",
        "propose",
        "apply",
        "verify",
        "archive",
    )


@pytest.mark.parametrize("model", ["fable", "opus", "sonnet", "haiku", "claude-fable-5-2"])
def test_claude_aliases_are_recognized(model: str) -> None:
    assert is_claude_alias(model)


def test_other_models_are_not_claude_aliases() -> None:
    assert not is_claude_alias("gpt-x")

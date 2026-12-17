"""Loading and validating the project configuration."""

from pathlib import Path

import pytest
import yaml

from sinsekvo.config import (
    LEGACY_VERIFY_KEY,
    LoadedConfig,
    default_config,
    default_config_bytes,
    load_config,
    resolve_config,
)
from sinsekvo.errors import InvalidInputError


def _write(root: Path, text: str) -> Path:
    path = root / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _load(root: Path, text: str) -> LoadedConfig:
    return load_config(_write(root, text), root=root)


def _error(root: Path, text: str) -> InvalidInputError:
    with pytest.raises(InvalidInputError) as raised:
        _load(root, text)
    assert raised.value.exit_code == 2
    return raised.value


def test_partial_file_resolves_from_defaults(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\nopenspec:\n  models:\n    apply:\n      model: sonnet\n",
    )

    models = loaded.config.openspec.models
    assert (models.apply.model, models.apply.effort) == ("sonnet", "medium")
    assert (models.explore.model, models.explore.effort) == ("fable", "high")
    assert loaded.config.execution.max_attempts_per_stage == 2
    assert loaded.legacy_findings == ()


def test_file_written_before_automatic_commits_existed(tmp_path: Path) -> None:
    """A configuration `init` wrote earlier: no `auto_commit`, archive named as `opus`."""
    earlier = yaml.safe_load(default_config_bytes())
    del earlier["execution"]["auto_commit"]
    earlier["openspec"]["models"]["archive"]["model"] = "opus"

    loaded = _load(tmp_path, yaml.safe_dump(earlier))

    assert loaded.config.execution.auto_commit is True
    assert loaded.defaulted == ("execution.auto_commit",)
    archive = loaded.config.openspec.models.archive
    assert (archive.model, archive.effort) == ("opus", "medium")


def test_automatic_commits_can_be_turned_off(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\nexecution:\n  auto_commit: false\n")

    assert loaded.config.execution.auto_commit is False
    assert loaded.digest != default_config().digest
    assert _error(tmp_path, "schema_version: 1\nexecution:\n  auto_commit: maybe\n")


def test_loading_never_rewrites_the_file(tmp_path: Path) -> None:
    text = "# my settings\nschema_version: 1\n\nverification:\n    effort: max   # keep\n"
    path = _write(tmp_path, text)

    load_config(path, root=tmp_path)

    assert path.read_bytes() == text.encode("utf-8")


def test_unknown_key_is_named(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\nexecution:\n  retries: 3\n")

    assert error.code == "config.invalid"
    assert "execution.retries: unknown key" in error.message


def test_unknown_top_level_key_is_named(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\ntelemetry: true\n")

    assert "telemetry: unknown key" in error.message


@pytest.mark.parametrize("version", ["2", "0", '"1"', "true", "1.0"])
def test_unsupported_schema_version_requires_migration(tmp_path: Path, version: str) -> None:
    error = _error(tmp_path, f"schema_version: {version}\n")

    assert error.code == "config.unsupported_schema_version"
    assert error.remediation is not None
    assert "explicit migration" in error.remediation


def test_malformed_yaml_is_rejected(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: [1\n")

    assert error.code == "config.malformed"


@pytest.mark.parametrize("text", ["- a\n- b\n", "just text\n", ""])
def test_non_mapping_is_rejected(tmp_path: Path, text: str) -> None:
    error = _error(tmp_path, text)

    assert error.code == "config.malformed"


def test_unsafe_yaml_tag_constructs_nothing(tmp_path: Path) -> None:
    marker = tmp_path / "executed"
    text = f'schema_version: 1\nhack: !!python/object/apply:pathlib.Path.touch ["{marker}"]\n'

    error = _error(tmp_path, text)

    assert error.code == "config.malformed"
    assert not marker.exists()


@pytest.mark.parametrize("value", ["0", "-1", "1.5", '"2"', "true"])
def test_invalid_attempt_limit_is_rejected(tmp_path: Path, value: str) -> None:
    error = _error(tmp_path, f"schema_version: 1\nexecution:\n  max_attempts_per_stage: {value}\n")

    assert "execution.max_attempts_per_stage" in error.message


def test_unsupported_effort_lists_the_supported_values(tmp_path: Path) -> None:
    error = _error(
        tmp_path, "schema_version: 1\nopenspec:\n  models:\n    apply:\n      effort: extreme\n"
    )

    assert "openspec.models.apply.effort" in error.message
    for effort in ("low", "medium", "high", "xhigh", "max"):
        assert f"'{effort}'" in error.message


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_every_supported_effort_is_accepted(tmp_path: Path, effort: str) -> None:
    loaded = _load(tmp_path, f"schema_version: 1\nverification:\n  effort: {effort}\n")

    assert loaded.config.verification.effort == effort


@pytest.mark.parametrize("model", ['""', '"two words"', '"tab\\tinside"', '"line\\nbreak"'])
def test_empty_or_whitespace_model_is_rejected(tmp_path: Path, model: str) -> None:
    error = _error(tmp_path, f"schema_version: 1\nverification:\n  model: {model}\n")

    assert "verification.model" in error.message


def test_full_model_identifier_passes_through(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\nopenspec:\n  models:\n    apply:\n      model: claude-opus-5-5[1m]\n",
    )

    assert loaded.config.openspec.models.apply.model == "claude-opus-5-5[1m]"


def test_checks_are_argument_arrays(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\nverification:\n"
        '  item_checks:\n    - ["uv", "run", "pytest", "-q"]\n'
        '  final_checks:\n    - ["uv", "run", "ruff", "check", "."]\n',
    )

    assert loaded.config.verification.item_checks == [["uv", "run", "pytest", "-q"]]
    assert loaded.config.verification.final_checks == [["uv", "run", "ruff", "check", "."]]


@pytest.mark.parametrize(
    "checks",
    ['["uv run pytest -q"]', "uv run pytest -q", "[[]]", '[["uv", ""]]', '[["uv", 3]]'],
)
def test_checks_that_are_not_argument_arrays_are_rejected(tmp_path: Path, checks: str) -> None:
    error = _error(tmp_path, f"schema_version: 1\nverification:\n  item_checks: {checks}\n")

    assert "verification.item_checks" in error.message


@pytest.mark.parametrize("root", ["../other", "/abs/openspec", "a/../../b"])
def test_openspec_root_must_stay_inside_the_repository(tmp_path: Path, root: str) -> None:
    error = _error(tmp_path, f"schema_version: 1\nopenspec:\n  root: {root}\n")

    assert "openspec.root" in error.message


def test_openspec_root_symlink_escaping_the_repository_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "specs-link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(InvalidInputError) as raised:
        _load(root, "schema_version: 1\nopenspec:\n  root: specs-link\n")

    assert raised.value.code == "path.escapes_root"


def test_other_openspec_schema_is_rejected(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\nopenspec:\n  schema: tdd\n")

    assert "openspec.schema" in error.message


def test_wrong_value_type_is_rejected(tmp_path: Path) -> None:
    error = _error(tmp_path, 'schema_version: 1\nexecution:\n  stop_on_failure: "yes"\n')

    assert "execution.stop_on_failure" in error.message


def test_unknown_provider_is_rejected(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\nagent:\n  provider: gemini\n")

    assert "agent.provider" in error.message


def test_unreadable_file_is_invalid_input(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputError) as raised:
        load_config(tmp_path / "missing.yaml", root=tmp_path)

    assert raised.value.code == "config.unreadable"


LEGACY = (
    "schema_version: 1\n"
    "openspec:\n"
    "  models:\n"
    "    apply:\n"
    "      model: sonnet\n"
    "      effort: low\n"
    "    verify:\n"
    "      model: haiku\n"
    "      effort: low\n"
)


def test_legacy_verify_override_is_reported_and_not_applied(tmp_path: Path) -> None:
    loaded = _load(tmp_path, LEGACY)

    assert (loaded.config.verification.model, loaded.config.verification.effort) == (
        "fable",
        "high",
    )
    assert len(loaded.legacy_findings) == 1
    finding = loaded.legacy_findings[0]
    assert finding.key == LEGACY_VERIFY_KEY == "openspec.models.verify"
    assert "openspec.models.verify" in finding.message
    assert "verification.model" in finding.remediation


def test_legacy_verify_override_is_left_in_the_file(tmp_path: Path) -> None:
    path = _write(tmp_path, LEGACY)

    load_config(path, root=tmp_path)

    assert path.read_bytes() == LEGACY.encode("utf-8")


CODEX_MODELS = (
    "codex:\n  models:\n"
    "    explore: {model: gpt-6.2-sol, effort: high}\n"
    "    propose: {model: gpt-6.2-sol, effort: high}\n"
    "    apply: {model: gpt-6.1-terra, effort: medium}\n"
    "    verify: {model: gpt-6.2-sol, effort: ultra}\n"
    "    archive: {model: gpt-6.1-terra, effort: medium}\n"
)


def test_complete_codex_mapping_loads(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\n" + CODEX_MODELS)

    assert loaded.config.codex is not None
    models = loaded.config.codex.models
    assert sorted(models) == ["apply", "archive", "explore", "propose", "verify"]
    assert (models["apply"].model, models["apply"].effort) == ("gpt-6.1-terra", "medium")
    assert models["verify"].effort == "ultra"


def test_default_configuration_has_no_codex_mapping() -> None:
    assert default_config().config.codex is None
    assert b"codex" not in default_config_bytes()


def test_codex_entry_without_effort_is_named(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\ncodex:\n  models:\n    apply: {model: gpt-x}\n")

    assert error.code == "config.invalid"
    assert "codex.models.apply.effort" in error.message


def test_codex_unknown_stage_is_named(tmp_path: Path) -> None:
    error = _error(
        tmp_path, "schema_version: 1\ncodex:\n  models:\n    deploy: {model: x, effort: y}\n"
    )

    assert "codex.models.deploy" in error.message


@pytest.mark.parametrize("value", ["''", "'has space'"])
def test_codex_identifiers_must_be_tokens(tmp_path: Path, value: str) -> None:
    error = _error(
        tmp_path,
        f"schema_version: 1\ncodex:\n  models:\n    apply: {{model: gpt-x, effort: {value}}}\n",
    )

    assert "codex.models.apply.effort" in error.message


def test_codex_mapping_changes_the_digest(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\n" + CODEX_MODELS)

    assert loaded.digest != default_config().digest


def test_defaulted_lists_exactly_the_omitted_leaf_keys(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\n"
        "openspec:\n  root: openspec\n  executable: openspec\n  profile: core\n"
        "  schema: spec-driven\n  models:\n"
        "    explore: {model: fable, effort: high}\n"
        "    propose: {model: fable, effort: high}\n"
        "    apply: {model: sonnet}\n"
        "    archive: {model: opus, effort: medium}\n"
        "agent: {provider: claude-code, delegation: native-subagent}\n"
        "execution:\n  max_attempts_per_stage: 3\n  stop_on_failure: true\n"
        "  allow_dirty_worktree: false\n"
        "verification: {model: fable, effort: high, item_checks: [], final_checks: []}\n",
    )

    assert loaded.defaulted == (
        "execution.adaptive_repair.max_per_plan",
        "execution.adaptive_repair.paths",
        "execution.archive_plan_automatically",
        "execution.auto_commit",
        "openspec.models.apply.effort",
        "pricing",
    )


def test_defaulted_of_a_complete_file_is_empty() -> None:
    assert resolve_config(yaml.safe_load(default_config_bytes()), source="x").defaulted == ()


def test_defaulted_of_the_bundled_defaults_alone() -> None:
    defaulted = default_config().defaulted

    assert "verification.item_checks" in defaulted
    assert "openspec.models.apply.model" in defaulted
    assert "schema_version" in defaulted
    assert all(not key.startswith("codex") for key in defaulted)


DEFAULT_REPAIR_PATTERNS = ["tests/**", "test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"]


def test_adaptive_repair_defaults() -> None:
    repair = default_config().config.execution.adaptive_repair

    assert repair.paths == DEFAULT_REPAIR_PATTERNS
    assert repair.max_per_plan == 5


def test_file_written_before_adaptive_repair_existed(tmp_path: Path) -> None:
    earlier = yaml.safe_load(default_config_bytes())
    del earlier["execution"]["adaptive_repair"]
    text = yaml.safe_dump(earlier)
    path = _write(tmp_path, text)

    loaded = load_config(path, root=tmp_path)

    assert loaded.config.execution.adaptive_repair.paths == DEFAULT_REPAIR_PATTERNS
    assert loaded.config.execution.adaptive_repair.max_per_plan == 5
    assert loaded.defaulted == (
        "execution.adaptive_repair.max_per_plan",
        "execution.adaptive_repair.paths",
    )
    assert loaded.digest == default_config().digest
    assert path.read_bytes() == text.encode("utf-8")


def test_project_patterns_replace_the_default_list(tmp_path: Path) -> None:
    loaded = _load(
        tmp_path,
        "schema_version: 1\nexecution:\n  adaptive_repair:\n"
        '    paths: ["spec/**", "features/**"]\n',
    )

    assert loaded.config.execution.adaptive_repair.paths == ["spec/**", "features/**"]
    assert loaded.config.execution.adaptive_repair.max_per_plan == 5


def test_empty_pattern_list_turns_adaptive_repair_off(tmp_path: Path) -> None:
    loaded = _load(tmp_path, "schema_version: 1\nexecution:\n  adaptive_repair:\n    paths: []\n")

    assert loaded.config.execution.adaptive_repair.paths == []


@pytest.mark.parametrize(
    "pattern", ['"../other/**"', '"/etc/**"', '""', '"tests\\\\**"', '"tests//x"', '" tests/**"']
)
def test_unsafe_repair_pattern_is_named(tmp_path: Path, pattern: str) -> None:
    error = _error(
        tmp_path, f"schema_version: 1\nexecution:\n  adaptive_repair:\n    paths: [{pattern}]\n"
    )

    assert "execution.adaptive_repair.paths" in error.message


@pytest.mark.parametrize("value", ["0", "-1", "2.5", '"5"', "true"])
def test_invalid_repair_limit_is_named(tmp_path: Path, value: str) -> None:
    error = _error(
        tmp_path, f"schema_version: 1\nexecution:\n  adaptive_repair:\n    max_per_plan: {value}\n"
    )

    assert "execution.adaptive_repair.max_per_plan" in error.message


_RATES = "{input: 10, output: 50, cache_write: 12.5, cache_read: 1}"


def test_pricing_is_empty_by_default() -> None:
    assert default_config().config.pricing == {}


def test_pricing_entry_resolves_its_four_rates(tmp_path: Path) -> None:
    loaded = _load(tmp_path, f"schema_version: 1\npricing:\n  claude-opus-5-5: {_RATES}\n")

    rates = loaded.config.pricing["claude-opus-5-5"]
    assert (rates.input, rates.output, rates.cache_write, rates.cache_read) == (10, 50, 12.5, 1)


def test_file_written_before_pricing_existed(tmp_path: Path) -> None:
    earlier = yaml.safe_load(default_config_bytes())
    del earlier["pricing"]
    text = yaml.safe_dump(earlier)
    path = _write(tmp_path, text)

    loaded = load_config(path, root=tmp_path)

    assert loaded.config.pricing == {}
    assert loaded.defaulted == ("pricing",)
    assert path.read_bytes() == text.encode("utf-8")


def test_missing_rate_is_named(tmp_path: Path) -> None:
    error = _error(
        tmp_path,
        "schema_version: 1\npricing:\n  opus: {input: 1, output: 1, cache_write: 1}\n",
    )

    assert "pricing.opus.cache_read" in error.message


@pytest.mark.parametrize("value", ["-1", "-0.5", '"10"', "true", "false", ".nan", ".inf"])
def test_rate_that_is_not_a_non_negative_number_is_named(tmp_path: Path, value: str) -> None:
    error = _error(
        tmp_path,
        "schema_version: 1\npricing:\n"
        f"  opus: {{input: 1, output: {value}, cache_write: 1, cache_read: 1}}\n",
    )

    assert "pricing.opus.output" in error.message


def test_unknown_rate_name_is_named(tmp_path: Path) -> None:
    error = _error(
        tmp_path,
        "schema_version: 1\npricing:\n"
        "  opus: {input: 1, output: 1, cache_write: 1, cache_read: 1, batch: 1}\n",
    )

    assert "pricing.opus.batch" in error.message


@pytest.mark.parametrize("model", ['"two words"', '""', '"tab\\there"'])
def test_invalid_pricing_model_identifier_is_named(tmp_path: Path, model: str) -> None:
    error = _error(tmp_path, f"schema_version: 1\npricing:\n  {model}: {_RATES}\n")

    assert "pricing." in error.message


def test_pricing_entry_that_is_not_a_mapping_is_named(tmp_path: Path) -> None:
    error = _error(tmp_path, "schema_version: 1\npricing:\n  opus: 10\n")

    assert "pricing.opus" in error.message

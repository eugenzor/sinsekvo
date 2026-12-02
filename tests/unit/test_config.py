"""Loading and validating the project configuration."""

from pathlib import Path

import pytest

from sinsekvo.config import LEGACY_VERIFY_KEY, LoadedConfig, load_config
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
    assert loaded.explicit_stage_models == frozenset({"apply"})
    assert loaded.legacy_findings == ()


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
    assert "verify" not in loaded.explicit_stage_models


def test_legacy_verify_override_is_left_in_the_file(tmp_path: Path) -> None:
    path = _write(tmp_path, LEGACY)

    load_config(path, root=tmp_path)

    assert path.read_bytes() == LEGACY.encode("utf-8")

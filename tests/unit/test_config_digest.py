"""The configuration digest."""

import re
from pathlib import Path

from sinsekvo.config import default_config, default_config_bytes, load_config


def _digest(root: Path, text: str) -> str:
    path = root / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return load_config(path, root=root).digest


def test_digest_has_the_sha256_form() -> None:
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", default_config().digest)


def test_template_file_and_bundled_defaults_share_a_digest(tmp_path: Path) -> None:
    assert _digest(tmp_path, default_config_bytes().decode("utf-8")) == default_config().digest


def test_omitted_defaults_do_not_change_the_digest(tmp_path: Path) -> None:
    assert _digest(tmp_path, "schema_version: 1\n") == default_config().digest


def test_comments_key_order_and_whitespace_do_not_change_the_digest(tmp_path: Path) -> None:
    first = (
        "schema_version: 1\n"
        "verification:\n  model: opus\n  effort: max\n"
        "execution:\n  max_attempts_per_stage: 3\n"
    )
    second = (
        "# reordered and commented\n"
        "execution:\n"
        "    max_attempts_per_stage: 3   # three tries\n"
        "\n"
        "verification: {effort: max, model: opus}\n"
        "schema_version: 1\n"
    )

    assert _digest(tmp_path, first) == _digest(tmp_path, second)


def test_any_resolved_value_change_changes_the_digest(tmp_path: Path) -> None:
    baseline = default_config().digest
    variants = [
        "schema_version: 1\nopenspec:\n  models:\n    apply:\n      effort: high\n",
        "schema_version: 1\nverification:\n  model: opus\n",
        "schema_version: 1\nexecution:\n  allow_dirty_worktree: true\n",
        'schema_version: 1\nverification:\n  item_checks:\n    - ["pytest"]\n',
        "schema_version: 1\nopenspec:\n  executable: /opt/openspec\n",
    ]

    digests = [_digest(tmp_path, text) for text in variants]

    assert baseline not in digests
    assert len(set(digests)) == len(digests)


def test_one_repair_pattern_changes_the_digest(tmp_path: Path) -> None:
    first = 'schema_version: 1\nexecution:\n  adaptive_repair:\n    paths: ["tests/**"]\n'
    second = 'schema_version: 1\nexecution:\n  adaptive_repair:\n    paths: ["test/**"]\n'

    assert _digest(tmp_path, first) != _digest(tmp_path, second)


def test_omitted_repair_settings_give_the_default_digest(tmp_path: Path) -> None:
    text = "schema_version: 1\nexecution:\n  auto_commit: true\n"

    assert _digest(tmp_path, text) == default_config().digest


# The digest of the bundled defaults before `pricing` existed.
DIGEST_BEFORE_PRICING = "sha256:612710fcb7f86323ef3fdfcce9b8e5db83ed76b565da4e5118df0c7f09da29fa"


def test_bundled_default_digest_is_unchanged_by_pricing() -> None:
    assert default_config().digest == DIGEST_BEFORE_PRICING


def test_rates_do_not_change_the_digest(tmp_path: Path) -> None:
    first = _digest(
        tmp_path,
        "schema_version: 1\npricing:\n"
        "  claude-opus-5-5: {input: 10, output: 50, cache_write: 12.5, cache_read: 1}\n",
    )
    second = _digest(
        tmp_path,
        "schema_version: 1\npricing:\n"
        "  claude-opus-5-5: {input: 15, output: 75, cache_write: 18.75, cache_read: 1.5}\n"
        "  claude-sonnet-5-5: {input: 3, output: 15, cache_write: 3.75, cache_read: 0.3}\n",
    )

    assert first == second == default_config().digest

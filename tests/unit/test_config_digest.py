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

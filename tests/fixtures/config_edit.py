"""Editing one nested value of ``sinsekvo/config.yaml``."""

from pathlib import Path
from typing import Any

import yaml


def set_config(repo: Path, keys: tuple[str, ...], value: Any) -> None:
    """Set the value at ``keys`` in ``sinsekvo/config.yaml``, keeping every other value."""
    path = repo / "sinsekvo" / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    node = data
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

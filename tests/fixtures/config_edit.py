"""Editing ``sinsekvo/config.yaml`` and synchronizing the installation afterwards."""

from pathlib import Path
from typing import Any

import yaml

from sinsekvo.core.clock import utc_now
from sinsekvo.installer.update import update


def synchronize(repo: Path) -> None:
    """Run ``sinsekvo update`` in process, as a user does after editing the configuration."""
    result = update(
        repo, check=False, migrate_legacy_verify=False, take_over_lock=None, at=utc_now()
    )
    assert result.failure is None, result.to_json()


def set_config(repo: Path, keys: tuple[str, ...], value: Any, *, sync: bool = True) -> None:
    """Set the value at ``keys`` in ``sinsekvo/config.yaml``, keeping every other value.

    With ``sync`` the managed assets are synchronized afterwards; a test that edits
    the configuration during a run, while the run holds the lock, passes ``False``.
    """
    path = repo / "sinsekvo" / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    node = data
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    if sync:
        synchronize(repo)

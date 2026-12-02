"""Atomic file replacement."""

import os
from pathlib import Path

import pytest

from sinsekvo.core.atomic import atomic_write_bytes


def _names(directory: Path) -> list[str]:
    return sorted(entry.name for entry in directory.iterdir())


def test_new_file_is_created_without_leftovers(tmp_path: Path) -> None:
    target = tmp_path / "state.json"

    atomic_write_bytes(target, b"new")

    assert target.read_bytes() == b"new"
    assert _names(tmp_path) == ["state.json"]


def test_existing_file_is_replaced_without_leftovers(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"old content")

    atomic_write_bytes(target, b"new")

    assert target.read_bytes() == b"new"
    assert _names(tmp_path) == ["state.json"]


def test_existing_mode_is_kept(tmp_path: Path) -> None:
    target = tmp_path / "script"
    target.write_bytes(b"old")
    target.chmod(0o750)

    atomic_write_bytes(target, b"new")

    assert target.stat().st_mode & 0o777 == 0o750


def test_new_file_mode_follows_the_umask(tmp_path: Path) -> None:
    previous = os.umask(0o027)
    try:
        target = tmp_path / "fresh"
        atomic_write_bytes(target, b"data")
    finally:
        os.umask(previous)

    assert target.stat().st_mode & 0o777 == 0o640


def test_failed_replacement_leaves_the_original_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"original")

    def fail(self: Path, destination: Path) -> Path:
        raise OSError("disk went away")

    monkeypatch.setattr(Path, "replace", fail)

    with pytest.raises(OSError, match="disk went away"):
        atomic_write_bytes(target, b"new")

    assert target.read_bytes() == b"original"
    assert _names(tmp_path) == ["state.json"]


def test_failed_write_leaves_the_original_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"original")

    def fail(descriptor: int) -> None:
        raise OSError("cannot flush")

    monkeypatch.setattr(os, "fsync", fail)

    with pytest.raises(OSError, match="cannot flush"):
        atomic_write_bytes(target, b"new")

    assert target.read_bytes() == b"original"
    assert _names(tmp_path) == ["state.json"]

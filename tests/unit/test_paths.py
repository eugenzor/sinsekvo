"""Root discovery, the project layout and path containment."""

from pathlib import Path

import pytest

from sinsekvo.core.paths import (
    ProjectLayout,
    assert_contained,
    find_repository_root,
    resolve_within,
)
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError


def test_root_is_found_from_a_subdirectory_by_openspec_directory(tmp_path: Path) -> None:
    (tmp_path / "openspec").mkdir()
    nested = tmp_path / "src" / "pkg"
    nested.mkdir(parents=True)

    assert find_repository_root(nested) == tmp_path.resolve()


def test_root_is_found_by_sinsekvo_configuration(tmp_path: Path) -> None:
    (tmp_path / "sinsekvo").mkdir()
    (tmp_path / "sinsekvo" / "config.yaml").write_text("schema_version: 1\n")
    nested = tmp_path / "a"
    nested.mkdir()

    assert find_repository_root(nested) == tmp_path.resolve()


def test_root_is_found_by_git_entry(git_repo: Path) -> None:
    nested = git_repo / "deep" / "er"
    nested.mkdir(parents=True)

    assert find_repository_root(nested) == git_repo.resolve()


def test_nearest_root_wins(tmp_path: Path) -> None:
    (tmp_path / "openspec").mkdir()
    inner = tmp_path / "inner"
    (inner / "openspec").mkdir(parents=True)

    assert find_repository_root(inner) == inner.resolve()


def test_missing_root_is_an_incompatible_environment(tmp_path: Path) -> None:
    with pytest.raises(IncompatibleEnvironmentError) as raised:
        find_repository_root(tmp_path)

    assert raised.value.exit_code == 4
    assert raised.value.remediation is not None


def test_layout_paths(tmp_path: Path) -> None:
    layout = ProjectLayout(tmp_path)

    assert layout.sinsekvo_dir == tmp_path / "sinsekvo"
    assert layout.plans_dir == tmp_path / "sinsekvo" / "plans"
    assert layout.archive_dir == tmp_path / "sinsekvo" / "archive"
    assert layout.runtime_dir == tmp_path / "sinsekvo" / ".runtime"
    assert layout.config_path == tmp_path / "sinsekvo" / "config.yaml"
    assert layout.installation_manifest_path == tmp_path / "sinsekvo" / ".installation.json"
    assert layout.gitignore_path == tmp_path / ".gitignore"
    assert layout.directories() == (
        layout.sinsekvo_dir,
        layout.plans_dir,
        layout.archive_dir,
        layout.runtime_dir,
    )
    assert layout.relative(layout.runtime_dir) == "sinsekvo/.runtime"


def test_relative_path_inside_root_is_accepted(tmp_path: Path) -> None:
    assert resolve_within(tmp_path, "openspec") == tmp_path / "openspec"
    assert resolve_within(tmp_path, "a/b/c.md") == tmp_path / "a" / "b" / "c.md"


@pytest.mark.parametrize("candidate", ["../other", "a/../../b", "..", "a/.."])
def test_parent_traversal_is_rejected(tmp_path: Path, candidate: str) -> None:
    with pytest.raises(InvalidInputError) as raised:
        resolve_within(tmp_path, candidate)

    assert raised.value.code == "path.traversal"
    assert raised.value.exit_code == 2


@pytest.mark.parametrize("candidate", ["/etc/passwd", "C:\\Windows", "\\\\server\\share\\x"])
def test_absolute_path_is_rejected(tmp_path: Path, candidate: str) -> None:
    with pytest.raises(InvalidInputError) as raised:
        resolve_within(tmp_path, candidate)

    assert raised.value.code == "path.absolute"


@pytest.mark.parametrize("candidate", ["", " a", "a ", "a\0b"])
def test_malformed_path_is_rejected(tmp_path: Path, candidate: str) -> None:
    with pytest.raises(InvalidInputError) as raised:
        resolve_within(tmp_path, candidate)

    assert raised.value.code == "path.invalid"


def test_symlink_escaping_the_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(InvalidInputError) as raised:
        resolve_within(root, "link/file.txt")

    assert raised.value.code == "path.escapes_root"
    assert list(outside.iterdir()) == []


def test_symlink_staying_inside_the_root_is_accepted(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "real").mkdir(parents=True)
    (root / "link").symlink_to(root / "real", target_is_directory=True)

    assert resolve_within(root, "link/file.txt") == root / "link" / "file.txt"


def test_assert_contained_accepts_the_root_itself(tmp_path: Path) -> None:
    assert_contained(tmp_path, tmp_path)

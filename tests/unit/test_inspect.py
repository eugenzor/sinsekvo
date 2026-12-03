"""Filesystem inspection of the OpenSpec tree."""

from pathlib import Path

import pytest

from sinsekvo.errors import InvalidInputError
from sinsekvo.openspec.inspect import (
    ArchivedChange,
    active_changes,
    archived_changes,
    base_capabilities,
    find_archives,
)
from tests.fixtures.repos import add_archive, add_change


def _spec(openspec: Path, capability: str) -> None:
    path = openspec / "specs" / capability / "spec.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Specification\n", encoding="utf-8")


def test_active_changes_exclude_the_archive(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-002-api")
    add_change(openspec_repo, "sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-sv-demo-000-setup")
    changes = openspec_repo / "openspec" / "changes"
    (changes / "notes.txt").write_text("not a change", encoding="utf-8")
    (changes / ".hidden").mkdir()

    assert active_changes(openspec_repo / "openspec") == ["sv-demo-001-model", "sv-demo-002-api"]


def test_no_changes_directory(tmp_path: Path) -> None:
    assert active_changes(tmp_path) == []
    assert archived_changes(tmp_path) == []
    assert find_archives(tmp_path, "sv-demo-001-model") == []
    assert base_capabilities(tmp_path) == []


def test_exact_dated_archive_match(openspec_repo: Path) -> None:
    expected = add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")

    assert find_archives(openspec_repo / "openspec", "sv-demo-001-model") == [expected]


def test_similar_names_are_not_matched(openspec_repo: Path) -> None:
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model-extra")
    add_archive(openspec_repo, "2026-11-30-other-sv-demo-001-model")
    add_archive(openspec_repo, "sv-demo-001-model")
    add_archive(openspec_repo, "20261130-sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-2026-12-01-sv-demo-001-model")
    archive = openspec_repo / "openspec" / "changes" / "archive"
    (archive / "2026-12-02-sv-demo-001-model").write_text("a file", encoding="utf-8")

    assert find_archives(openspec_repo / "openspec", "sv-demo-001-model") == []


def test_multiple_archives_of_the_same_change_are_all_returned(openspec_repo: Path) -> None:
    later = add_archive(openspec_repo, "2026-12-01-sv-demo-001-model")
    earlier = add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")

    assert find_archives(openspec_repo / "openspec", "sv-demo-001-model") == [earlier, later]


def test_archive_lookup_rejects_malicious_identifiers(openspec_repo: Path) -> None:
    with pytest.raises(InvalidInputError):
        find_archives(openspec_repo / "openspec", ".*")


def test_capability_paths_including_nested_ones(openspec_repo: Path) -> None:
    openspec = openspec_repo / "openspec"
    _spec(openspec, "user-auth")
    _spec(openspec, "identity/roles")
    (openspec / "specs" / "empty-directory").mkdir()
    (openspec / "specs" / "spec.md").write_text("stray file", encoding="utf-8")

    assert base_capabilities(openspec) == ["identity/roles", "user-auth"]


def test_empty_specs_directory(openspec_repo: Path) -> None:
    assert base_capabilities(openspec_repo / "openspec") == []


def test_archived_changes_are_listed_with_their_directories(openspec_repo: Path) -> None:
    later = add_archive(openspec_repo, "2026-12-01-sv-demo-002-api")
    earlier = add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")

    assert archived_changes(openspec_repo / "openspec") == [
        ArchivedChange("sv-demo-001-model", earlier),
        ArchivedChange("sv-demo-002-api", later),
    ]


def test_a_change_archived_twice_is_listed_twice(openspec_repo: Path) -> None:
    second = add_archive(openspec_repo, "2026-12-02-sv-demo-001-model")
    first = add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")

    assert archived_changes(openspec_repo / "openspec") == [
        ArchivedChange("sv-demo-001-model", first),
        ArchivedChange("sv-demo-001-model", second),
    ]


def test_archive_names_without_a_dated_safe_identifier_are_left_out(openspec_repo: Path) -> None:
    add_archive(openspec_repo, "notes")
    add_archive(openspec_repo, "2026-11-30-Bad_Name")
    add_archive(openspec_repo, "20261130-sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-")
    archive = openspec_repo / "openspec" / "changes" / "archive"
    (archive / "2026-11-30-sv-demo-003-ui").write_text("a file", encoding="utf-8")

    assert archived_changes(openspec_repo / "openspec") == []


def test_missing_archive_directory_lists_nothing(openspec_repo: Path) -> None:
    (openspec_repo / "openspec" / "changes" / "archive").rmdir()

    assert archived_changes(openspec_repo / "openspec") == []


def test_lookup_by_identifier_agrees_with_the_enumeration(openspec_repo: Path) -> None:
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")
    add_archive(openspec_repo, "2026-12-02-sv-demo-001-model")
    add_archive(openspec_repo, "2026-12-01-sv-demo-002-api")
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model-extra")
    add_archive(openspec_repo, "2026-11-30-other-sv-demo-001-model")
    openspec = openspec_repo / "openspec"

    listed = archived_changes(openspec)

    assert len(listed) == 5
    for change_id in {change.change_id for change in listed}:
        assert find_archives(openspec, change_id) == [
            change.directory for change in listed if change.change_id == change_id
        ]
    assert len(find_archives(openspec, "sv-demo-001-model")) == 2

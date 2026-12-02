"""The idempotent .gitignore update."""

from pathlib import Path

import pytest

from sinsekvo.installer.initialize import ensure_gitignore_entry

ENTRY = b"sinsekvo/.runtime/"


def test_missing_file_is_created(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"

    assert ensure_gitignore_entry(path) == "created"
    assert path.read_bytes() == ENTRY + b"\n"


def test_entry_is_appended_and_previous_lines_are_unchanged(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"# build output\ndist/\n*.pyc\n")

    assert ensure_gitignore_entry(path) == "updated"
    assert path.read_bytes() == b"# build output\ndist/\n*.pyc\n" + ENTRY + b"\n"


def test_file_without_a_trailing_line_break(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"dist/")

    assert ensure_gitignore_entry(path) == "updated"
    assert path.read_bytes() == b"dist/\n" + ENTRY + b"\n"


def test_crlf_line_endings_are_kept(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"dist/\r\nbuild/\r\n")

    assert ensure_gitignore_entry(path) == "updated"
    assert path.read_bytes() == b"dist/\r\nbuild/\r\n" + ENTRY + b"\r\n"


def test_crlf_file_without_a_trailing_line_break(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"dist/\r\nbuild/")

    ensure_gitignore_entry(path)

    assert path.read_bytes() == b"dist/\r\nbuild/\r\n" + ENTRY + b"\r\n"


def test_empty_file(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"")

    assert ensure_gitignore_entry(path) == "updated"
    assert path.read_bytes() == ENTRY + b"\n"


@pytest.mark.parametrize(
    "existing",
    [
        b"sinsekvo/.runtime/\n",
        b"sinsekvo/.runtime\n",
        b"/sinsekvo/.runtime/\n",
        b"/sinsekvo/.runtime\n",
        b"dist/\n  sinsekvo/.runtime/  \nbuild/\n",
        b"dist/\r\nsinsekvo/.runtime/\r\n",
        b"dist/\nsinsekvo/.runtime/",
    ],
)
def test_equivalent_existing_entry_leaves_the_file_unchanged(
    tmp_path: Path, existing: bytes
) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(existing)

    assert ensure_gitignore_entry(path) == "unchanged"
    assert path.read_bytes() == existing


@pytest.mark.parametrize(
    "similar",
    [b"sinsekvo/\n", b"# sinsekvo/.runtime/\n", b"sinsekvo/.runtime/cache\n", b".runtime/\n"],
)
def test_similar_lines_do_not_count_as_the_entry(tmp_path: Path, similar: bytes) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(similar)

    assert ensure_gitignore_entry(path) == "updated"
    assert path.read_bytes() == similar + ENTRY + b"\n"


def test_entry_appears_exactly_once_after_repeated_runs(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"dist/\n")

    outcomes = [ensure_gitignore_entry(path) for _ in range(4)]

    assert outcomes == ["updated", "unchanged", "unchanged", "unchanged"]
    assert path.read_bytes().count(ENTRY) == 1


def test_bytes_that_are_not_utf8_are_preserved(tmp_path: Path) -> None:
    path = tmp_path / ".gitignore"
    path.write_bytes(b"caf\xe9/\n")

    ensure_gitignore_entry(path)

    assert path.read_bytes() == b"caf\xe9/\n" + ENTRY + b"\n"

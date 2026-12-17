"""Read-only Git queries in temporary repositories."""

import ast
import subprocess
from pathlib import Path

import pytest

import sinsekvo
from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.execution import worktree
from sinsekvo.execution.worktree import (
    StatusEntry,
    all_status_arguments,
    all_uncommitted_changes,
    is_work_tree,
    listed_files,
    parse_porcelain,
    status_arguments,
    uncommitted_changes,
)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def committed(git_repo: Path) -> Path:
    (git_repo / "src").mkdir()
    (git_repo / "src" / "app.py").write_text("print('app')\n")
    (git_repo / "README.md").write_text("Readme\n")
    (git_repo / ".gitignore").write_text("build/\n")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "--quiet", "-m", "initial")
    return git_repo


def test_clean_tree_has_no_changes(committed: Path) -> None:
    assert is_work_tree(committed)
    assert uncommitted_changes(committed, "demo") == []


def test_modified_untracked_and_ignored(committed: Path) -> None:
    (committed / "src" / "app.py").write_text("print('changed')\n")
    (committed / "notes.txt").write_text("new\n")
    (committed / "build").mkdir()
    (committed / "build" / "out.bin").write_bytes(b"\0")

    assert uncommitted_changes(committed, "demo") == [
        StatusEntry(" M", "src/app.py"),
        StatusEntry("??", "notes.txt"),
    ]


def test_staged_rename_keeps_its_source(committed: Path) -> None:
    _git(committed, "mv", "README.md", "GUIDE.md")

    assert uncommitted_changes(committed, "demo") == [StatusEntry("R ", "GUIDE.md", "README.md")]


def test_plan_and_runtime_directories_are_excluded(committed: Path) -> None:
    for relative in (
        "sinsekvo/plans/demo/plan.md",
        "sinsekvo/.runtime/demo/state.json",
        "sinsekvo/plans/other/plan.md",
    ):
        path = committed / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")

    assert uncommitted_changes(committed, "demo") == [
        StatusEntry("??", "sinsekvo/plans/other/plan.md")
    ]


def test_status_does_not_write_the_index(committed: Path) -> None:
    index = committed / ".git" / "index"
    (committed / "src" / "app.py").write_text("print('changed')\n")
    before = index.read_bytes()

    uncommitted_changes(committed, "demo")

    assert index.read_bytes() == before


def test_listed_files_are_tracked_and_unignored(committed: Path) -> None:
    (committed / "notes.txt").write_text("new\n")
    (committed / "build").mkdir()
    (committed / "build" / "out.bin").write_bytes(b"\0")

    assert listed_files(committed) == [".gitignore", "README.md", "notes.txt", "src/app.py"]


def test_outside_a_work_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    plain = tmp_path / "plain"
    plain.mkdir()

    assert not is_work_tree(plain)
    with pytest.raises(IncompatibleEnvironmentError) as caught:
        uncommitted_changes(plain, "demo")
    assert caught.value.code == "git.failed"
    assert caught.value.detail is not None and "not a git repository" in caught.value.detail
    assert "not a git repository" not in caught.value.message


def test_porcelain_parsing() -> None:
    output = " M a b.txt\0R  new.txt\0old.txt\0?? dir/x\0"

    assert parse_porcelain(output) == [
        StatusEntry(" M", "a b.txt"),
        StatusEntry("R ", "new.txt", "old.txt"),
        StatusEntry("??", "dir/x"),
    ]
    with pytest.raises(IncompatibleEnvironmentError):
        parse_porcelain("garbage\0")


def test_status_arguments() -> None:
    assert status_arguments("demo") == (
        "git",
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--",
        ".",
        ":(exclude)sinsekvo/plans/demo",
        ":(exclude)sinsekvo/.runtime",
    )


def _string_constants(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def test_only_the_worktree_module_names_git_and_only_read_commands() -> None:
    package = Path(sinsekvo.__file__).parent
    naming_git = sorted(
        path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if "git" in _string_constants(path)
    )

    assert naming_git == ["execution/worktree.py"]
    assert [
        argv[1]
        for argv in (worktree.WORK_TREE_ARGS, worktree.STATUS_ARGS, worktree.LIST_FILES_ARGS)
    ] == ["rev-parse", "status", "ls-files"]
    subcommands = {
        "rev-parse",
        "status",
        "ls-files",
        "add",
        "commit",
        "reset",
        "clean",
        "checkout",
        "stash",
        "restore",
        "rm",
        "mv",
        "switch",
        "merge",
        "rebase",
        "push",
        "fetch",
        "pull",
        "update-index",
        "write-tree",
    }
    used = set(_string_constants(package / "execution" / "worktree.py")) & subcommands
    assert used == {"rev-parse", "status", "ls-files"}


def test_full_status_lists_the_plan_directory(committed: Path) -> None:
    for relative in ("sinsekvo/plans/demo/plan.md", "sinsekvo/.runtime/demo/state.json"):
        path = committed / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")

    assert all_uncommitted_changes(committed) == [StatusEntry("??", "sinsekvo/plans/demo/plan.md")]


def test_full_status_arguments_are_still_git_status() -> None:
    assert all_status_arguments() == (
        "git",
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--",
        ".",
        ":(exclude)sinsekvo/.runtime",
    )

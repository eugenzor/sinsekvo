"""Self-tests of the repository fixtures."""

import shutil
from pathlib import Path

from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_archive, add_change, add_skill, snapshot_tree


def test_git_repo_is_an_empty_repository(git_repo: Path) -> None:
    assert (git_repo / ".git").is_dir()
    assert [entry.name for entry in git_repo.iterdir()] == [".git"]


def test_openspec_repo_has_a_minimal_root(openspec_repo: Path) -> None:
    openspec = openspec_repo / "openspec"

    assert (openspec / "config.yaml").read_text(encoding="utf-8") == "schema: spec-driven\n"
    assert (openspec / "specs").is_dir()
    assert (openspec / "changes" / "archive").is_dir()
    assert not (openspec_repo / "sinsekvo").exists()


def test_home_dir_redirects_the_home_directory(home_dir: Path) -> None:
    assert Path.home() == home_dir
    assert list(home_dir.iterdir()) == []


def test_fake_openspec_is_first_on_the_search_path(fake_openspec: FakeOpenSpec) -> None:
    assert shutil.which("openspec") == str(fake_openspec.executable)


def test_helpers_create_changes_archives_and_skills(openspec_repo: Path, tmp_path: Path) -> None:
    change = add_change(openspec_repo, "sv-demo-001-model", tasks_done=1, tasks_total=3)
    archive = add_archive(openspec_repo, "2026-11-30-sv-demo-000-setup")
    skill = add_skill(tmp_path / "skills", "openspec-explore")

    assert (change / "proposal.md").is_file()
    assert (change / "specs" / "demo" / "spec.md").is_file()
    assert (change / "tasks.md").read_text(encoding="utf-8").count("- [x]") == 1
    assert (change / "tasks.md").read_text(encoding="utf-8").count("- [ ]") == 2
    assert archive.parent.name == "archive"
    assert skill.read_text(encoding="utf-8").startswith("---\nname: openspec-explore\n")


def test_snapshot_captures_files_directories_and_links(tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "file.txt").write_bytes(b"data")
    (tmp_path / "link").symlink_to(tmp_path / "dir")

    assert snapshot_tree(tmp_path) == {
        "dir": "<dir>",
        "dir/file.txt": b"data",
        "link": f"<link:{tmp_path / 'dir'}>",
    }

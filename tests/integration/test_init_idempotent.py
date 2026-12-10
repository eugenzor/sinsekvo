"""Initialization is idempotent across the whole repository tree."""

from pathlib import Path

from sinsekvo.config import default_config_bytes, load_config
from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import install_required_skills, snapshot_tree


def test_running_init_twice_leaves_an_identical_tree(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(home_dir / ".claude" / "skills")
    install_required_skills(openspec_repo / ".agents" / "skills")
    (openspec_repo / ".gitignore").write_bytes(b"dist/\n")
    (openspec_repo / "README.md").write_bytes(b"# Project\n")

    first = run_cli("init", cwd=openspec_repo)
    after_first = snapshot_tree(openspec_repo)
    home_after_first = snapshot_tree(home_dir)
    second = run_cli("init", cwd=openspec_repo)

    assert (first.returncode, second.returncode) == (0, 0)
    assert snapshot_tree(openspec_repo) == after_first
    assert snapshot_tree(home_dir) == home_after_first
    assert (openspec_repo / ".gitignore").read_bytes() == b"dist/\nsinsekvo/.runtime/\n"
    assert (openspec_repo / ".gitignore").read_bytes().count(b"sinsekvo/.runtime/") == 1


def test_fresh_repository_gets_directories_and_exact_default_configuration(
    initialized_repo: Path,
) -> None:
    sinsekvo = initialized_repo / "sinsekvo"

    assert sorted(entry.name for entry in sinsekvo.iterdir()) == [
        ".installation.json",
        ".runtime",
        "archive",
        "config.yaml",
        "plans",
    ]
    assert (sinsekvo / "config.yaml").read_bytes() == default_config_bytes()
    models = load_config(sinsekvo / "config.yaml", root=initialized_repo).config.openspec.models
    assert (models.explore.model, models.explore.effort) == ("fable", "high")
    assert (models.propose.model, models.propose.effort) == ("fable", "high")
    assert (models.apply.model, models.apply.effort) == ("opus", "medium")
    assert (models.archive.model, models.archive.effort) == ("sonnet", "medium")


def test_initialized_fixture_is_healthy(initialized_repo: Path) -> None:
    result = run_cli("doctor", "--json", cwd=initialized_repo)

    assert result.returncode == 0
    assert result.json()["ok"] is True
    assert run_cli("update", "--check", cwd=initialized_repo).returncode == 0

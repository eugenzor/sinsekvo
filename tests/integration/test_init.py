"""Base initialization of a repository."""

import json
from pathlib import Path

import pytest

from sinsekvo.config import default_config_bytes
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError, SinsekvoError
from sinsekvo.installer.initialize import initialize
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import install_required_skills, snapshot_tree

DIRECTORIES = ["sinsekvo/", "sinsekvo/plans/", "sinsekvo/archive/", "sinsekvo/.runtime/"]


@pytest.fixture
def ready_repo(openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec) -> Path:
    """An OpenSpec repository with a compatible fake OpenSpec and installed skills."""
    install_required_skills(home_dir / ".claude" / "skills")
    return openspec_repo


def _refused(repo: Path, home: Path, error_type: type[SinsekvoError]) -> SinsekvoError:
    """Run init expecting ``error_type`` and verify the repository is untouched."""
    before = snapshot_tree(repo)
    with pytest.raises(error_type) as raised:
        initialize(repo, home)
    assert snapshot_tree(repo) == before
    return raised.value


def test_fresh_repository(ready_repo: Path, home_dir: Path) -> None:
    result = initialize(ready_repo, home_dir)

    for directory in DIRECTORIES:
        assert (ready_repo / directory).is_dir()
    assert (ready_repo / "sinsekvo" / "config.yaml").read_bytes() == default_config_bytes()
    assert result.root == ready_repo
    assert result.config_path == "sinsekvo/config.yaml"
    assert result.created == (*DIRECTORIES, "sinsekvo/config.yaml")
    assert result.existing == ()
    assert result.gitignore == "created"
    assert (result.openspec_version, result.openspec_compatibility) == ("2.2.0", "tested")
    assert result.warnings == ()


def test_run_from_a_subdirectory(ready_repo: Path, home_dir: Path) -> None:
    nested = ready_repo / "src" / "package"
    nested.mkdir(parents=True)

    result = initialize(nested, home_dir)

    assert result.root == ready_repo
    assert (ready_repo / "sinsekvo" / "config.yaml").is_file()
    assert not (nested / "sinsekvo").exists()


def test_second_run_reports_everything_as_existing(ready_repo: Path, home_dir: Path) -> None:
    initialize(ready_repo, home_dir)

    result = initialize(ready_repo, home_dir)

    assert result.created == ()
    assert result.existing == (*DIRECTORIES, "sinsekvo/config.yaml")
    assert result.gitignore == "unchanged"


def test_customized_configuration_is_preserved(ready_repo: Path, home_dir: Path) -> None:
    initialize(ready_repo, home_dir)
    config = ready_repo / "sinsekvo" / "config.yaml"
    custom = b"# tuned by hand\nschema_version: 1\nverification:\n  effort: max\n"
    config.write_bytes(custom)

    initialize(ready_repo, home_dir)

    assert config.read_bytes() == custom


def test_existing_plans_archives_and_runtime_data_are_preserved(
    ready_repo: Path, home_dir: Path
) -> None:
    initialize(ready_repo, home_dir)
    plan = ready_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.parent.mkdir()
    plan.write_bytes(b"# Demo\r\n- [ ] Complete\r\n")
    state = ready_repo / "sinsekvo" / ".runtime" / "demo" / "state.json"
    state.parent.mkdir()
    state.write_text("{}", encoding="utf-8")
    (ready_repo / "sinsekvo" / "archive" / "2026-01-01-old").mkdir()
    before = snapshot_tree(ready_repo)

    initialize(ready_repo, home_dir)

    assert snapshot_tree(ready_repo) == before


def test_missing_directories_are_recreated_without_touching_the_rest(
    ready_repo: Path, home_dir: Path
) -> None:
    initialize(ready_repo, home_dir)
    (ready_repo / "sinsekvo" / "archive").rmdir()

    result = initialize(ready_repo, home_dir)

    assert result.created == ("sinsekvo/archive/",)
    assert (ready_repo / "sinsekvo" / "archive").is_dir()


def test_invalid_existing_configuration_changes_nothing(ready_repo: Path, home_dir: Path) -> None:
    (ready_repo / "sinsekvo").mkdir()
    (ready_repo / "sinsekvo" / "config.yaml").write_text(
        "schema_version: 1\nexecution:\n  retries: 3\n", encoding="utf-8"
    )

    error = _refused(ready_repo, home_dir, InvalidInputError)

    assert error.exit_code == 2
    assert "execution.retries: unknown key" in error.message


@pytest.mark.parametrize("occupied", ["sinsekvo", "sinsekvo/plans", "sinsekvo/.runtime"])
def test_file_occupying_a_layout_path_changes_nothing(
    ready_repo: Path, home_dir: Path, occupied: str
) -> None:
    path = ready_repo / occupied
    path.parent.mkdir(exist_ok=True)
    path.write_text("in the way", encoding="utf-8")

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.exit_code == 4
    assert error.code == "init.path_conflict"
    assert f"{occupied} exists but is not a directory" in error.message


def test_directory_occupying_the_configuration_path(ready_repo: Path, home_dir: Path) -> None:
    (ready_repo / "sinsekvo" / "config.yaml").mkdir(parents=True)

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert "sinsekvo/config.yaml exists but is not a regular file" in error.message


@pytest.mark.parametrize("linked", ["sinsekvo", "sinsekvo/plans", "sinsekvo/.runtime"])
def test_layout_symlink_escaping_the_repository_writes_nothing(
    ready_repo: Path, home_dir: Path, tmp_path: Path, linked: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    link = ready_repo / linked
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside, target_is_directory=True)

    error = _refused(ready_repo, home_dir, InvalidInputError)

    assert error.exit_code == 2
    assert error.code == "path.escapes_root"
    assert list(outside.iterdir()) == []
    assert not (ready_repo / ".gitignore").exists()


def test_gitignore_symlink_escaping_the_repository_writes_nothing(
    ready_repo: Path, home_dir: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside-gitignore"
    outside.write_text("keep\n", encoding="utf-8")
    (ready_repo / ".gitignore").symlink_to(outside)

    error = _refused(ready_repo, home_dir, InvalidInputError)

    assert error.code == "path.escapes_root"
    assert outside.read_text(encoding="utf-8") == "keep\n"


def test_layout_symlink_inside_the_repository_is_accepted(ready_repo: Path, home_dir: Path) -> None:
    (ready_repo / "data").mkdir()
    (ready_repo / "sinsekvo").symlink_to(ready_repo / "data", target_is_directory=True)

    initialize(ready_repo, home_dir)

    assert (ready_repo / "data" / "config.yaml").is_file()


def test_openspec_executable_missing_creates_nothing(
    ready_repo: Path, home_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/nonexistent-directory")

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.exit_code == 4
    assert error.code == "openspec.executable_missing"
    assert error.remediation is not None
    assert "npm install -g @fission-ai/openspec" in error.remediation


def test_unsupported_openspec_version_creates_nothing(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("1.9.0")

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.code == "openspec.unsupported_version"
    assert "1.9.0" in error.message
    assert ">=2.2.0, <3.0.0" in error.message


def test_openspec_not_initialized_creates_nothing(
    git_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    error = _refused(git_repo, home_dir, IncompatibleEnvironmentError)

    assert error.code == "openspec.not_initialized"
    assert error.message == "OpenSpec is not initialized: openspec/ does not exist"
    assert error.remediation == "run `openspec init` in the repository root"


def test_outside_any_repository(tmp_path: Path, home_dir: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    error = _refused(plain, home_dir, IncompatibleEnvironmentError)

    assert error.code == "repository.not_found"


def test_malformed_openspec_output_creates_nothing(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.override("list", "--json", stdout="garbage")

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.code == "openspec.malformed_response"


def test_external_openspec_root_creates_nothing(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    fake_openspec.override(
        "list", "--json", stdout=json.dumps({"changes": [], "root": {"path": str(tmp_path)}})
    )

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.code == "openspec.root_mismatch"


def test_other_openspec_schema_creates_nothing(ready_repo: Path, home_dir: Path) -> None:
    (ready_repo / "openspec" / "config.yaml").write_text("schema: tdd\n", encoding="utf-8")

    error = _refused(ready_repo, home_dir, IncompatibleEnvironmentError)

    assert error.code == "openspec.schema_mismatch"


def test_missing_workflow_skills_are_only_a_warning(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    result = initialize(openspec_repo, home_dir)

    assert (openspec_repo / "sinsekvo" / "config.yaml").is_file()
    (warning,) = result.warnings
    assert warning.startswith(
        "required OpenSpec workflow skills are not installed: openspec-explore, openspec-propose"
    )
    assert "`sinsekvo doctor`" in warning


def test_untested_openspec_release_is_a_warning(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("2.5.0")

    result = initialize(ready_repo, home_dir)

    assert (result.openspec_version, result.openspec_compatibility) == ("2.5.0", "untested")
    assert result.warnings == (
        "OpenSpec 2.5.0 has not been tested with this Sinsekvo release (tested: 2.2.0, 2.3.0)",
    )


def test_openspec_and_skill_directories_are_never_modified(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(ready_repo / ".agents" / "skills")
    before = (
        snapshot_tree(ready_repo / "openspec"),
        snapshot_tree(ready_repo / ".agents"),
        snapshot_tree(home_dir),
    )

    initialize(ready_repo, home_dir)
    initialize(ready_repo, home_dir)

    assert (
        snapshot_tree(ready_repo / "openspec"),
        snapshot_tree(ready_repo / ".agents"),
        snapshot_tree(home_dir),
    ) == before
    assert fake_openspec.invocations() != []
    assert fake_openspec.only_read_commands_were_used()


def test_configured_executable_is_used_on_later_runs(
    ready_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize(ready_repo, home_dir)
    (ready_repo / "sinsekvo" / "config.yaml").write_text(
        f"schema_version: 1\nopenspec:\n  executable: {fake_openspec.executable}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PATH", "/nonexistent-directory")

    result = initialize(ready_repo, home_dir)

    assert result.openspec_version == "2.2.0"

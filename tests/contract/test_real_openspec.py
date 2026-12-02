"""The adapter against the real OpenSpec executable."""

import datetime
from pathlib import Path

import pytest

from sinsekvo.config import default_config
from sinsekvo.errors import ChangeNotFoundError
from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.openspec.compat import Compatibility, classify
from sinsekvo.openspec.inspect import active_changes, base_capabilities, find_archives
from tests.fixtures.real import run_real
from tests.fixtures.repos import add_change, snapshot_tree

pytestmark = pytest.mark.contract

CHANGE = "sv-demo-001-model"


def _adapter(repo: Path, executable: Path) -> OpenSpecAdapter:
    return OpenSpecAdapter(
        root=repo, executable=str(executable), openspec_root="openspec", schema="spec-driven"
    )


def _new_change(
    repo: Path,
    executable: Path,
    change_id: str,
    *,
    tasks_done: int = 1,
    tasks_total: int = 2,
    with_specs: bool = True,
) -> None:
    run_real(executable, repo, "new", "change", change_id)
    add_change(
        repo, change_id, tasks_done=tasks_done, tasks_total=tasks_total, with_specs=with_specs
    )


def test_default_configuration_finds_the_executable(real_repo: Path, real_openspec: Path) -> None:
    adapter = OpenSpecAdapter.from_config(real_repo, default_config().config)

    assert adapter.resolve_executable() == real_openspec


def test_version_is_detected_and_supported(real_repo: Path, real_openspec: Path) -> None:
    adapter = _adapter(real_repo, real_openspec)

    version, compatibility = adapter.require_supported_version()

    assert version == adapter.detect_version()
    assert compatibility is classify(version)
    assert compatibility is not Compatibility.UNSUPPORTED


def test_fresh_repository_has_a_local_spec_driven_root(
    real_repo: Path, real_openspec: Path
) -> None:
    adapter = _adapter(real_repo, real_openspec)

    active = adapter.list_changes()

    assert active.changes == ()
    assert active.root.resolve() == real_repo.resolve()
    adapter.require_local_root(active)
    assert adapter.require_schema() == "spec-driven"
    assert active_changes(adapter.openspec_dir) == []
    assert base_capabilities(adapter.openspec_dir) == []


def test_structured_reads_of_a_change(real_repo: Path, real_openspec: Path) -> None:
    _new_change(real_repo, real_openspec, CHANGE, tasks_done=1, tasks_total=2)
    adapter = _adapter(real_repo, real_openspec)

    active = adapter.list_changes()
    status = adapter.change_status(CHANGE)
    progress = adapter.apply_progress(CHANGE)
    validation = adapter.validate_change(CHANGE)

    assert [(c.name, c.completed_tasks, c.total_tasks) for c in active.changes] == [(CHANGE, 1, 2)]
    assert status.change_name == CHANGE
    assert status.schema_name == "spec-driven"
    assert status.is_complete is False
    assert status.apply_requires == ["tasks"]
    assert {artifact.id: artifact.status for artifact in status.artifacts} == {
        "proposal": "done",
        "specs": "done",
        "design": "ready",
        "tasks": "done",
    }
    assert (progress.progress.total, progress.progress.complete, progress.progress.remaining) == (
        2,
        1,
        1,
    )
    assert [task.done for task in progress.tasks] == [True, False]
    assert validation.valid is True
    assert validation.issues == []
    assert active_changes(adapter.openspec_dir) == [CHANGE]


def test_strict_validation_reports_a_change_without_deltas(
    real_repo: Path, real_openspec: Path
) -> None:
    _new_change(real_repo, real_openspec, CHANGE, with_specs=False)

    validation = _adapter(real_repo, real_openspec).validate_change(CHANGE)

    assert validation.valid is False
    assert [issue.level for issue in validation.issues] == ["ERROR"]
    assert "at least one delta" in validation.issues[0].message


@pytest.mark.parametrize("operation", ["change_status", "apply_progress", "validate_change"])
def test_unknown_change_is_reported_as_missing(
    real_repo: Path, real_openspec: Path, operation: str
) -> None:
    _new_change(real_repo, real_openspec, CHANGE)

    with pytest.raises(ChangeNotFoundError):
        getattr(_adapter(real_repo, real_openspec), operation)("sv-demo-999-absent")


def test_reads_leave_the_repository_untouched(real_repo: Path, real_openspec: Path) -> None:
    _new_change(real_repo, real_openspec, CHANGE)
    adapter = _adapter(real_repo, real_openspec)
    before = snapshot_tree(real_repo)

    adapter.require_supported_version()
    adapter.require_local_root(adapter.list_changes())
    adapter.change_status(CHANGE)
    adapter.apply_progress(CHANGE)
    adapter.validate_change(CHANGE)

    assert snapshot_tree(real_repo) == before


def test_archive_is_found_by_date_and_exact_identifier(
    real_repo: Path, real_openspec: Path
) -> None:
    _new_change(real_repo, real_openspec, CHANGE, tasks_done=2, tasks_total=2)
    adapter = _adapter(real_repo, real_openspec)
    earliest = datetime.datetime.now().astimezone().date()

    run_real(real_openspec, real_repo, "archive", CHANGE, "--yes")

    latest = datetime.datetime.now().astimezone().date()
    archives = find_archives(adapter.openspec_dir, CHANGE)
    assert len(archives) == 1
    assert archives[0].name in {
        f"{earliest.isoformat()}-{CHANGE}",
        f"{latest.isoformat()}-{CHANGE}",
    }
    assert (archives[0] / "proposal.md").is_file()
    assert active_changes(adapter.openspec_dir) == []
    assert adapter.list_changes().changes == ()
    assert base_capabilities(adapter.openspec_dir) == ["demo"]

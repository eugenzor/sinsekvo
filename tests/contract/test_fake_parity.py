"""The fake OpenSpec answers like the real one for the reads Sinsekvo decodes."""

from pathlib import Path
from typing import Any

import pytest

from sinsekvo.openspec.adapter import OpenSpecAdapter
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.real import run_real
from tests.fixtures.repos import add_change

pytestmark = pytest.mark.contract

PARTIAL = "sv-demo-001-model"
COMPLETE = "sv-demo-002-api"
WITHOUT_SPECS = "sv-demo-003-ui"


def _populate(repo: Path) -> None:
    add_change(repo, PARTIAL, tasks_done=1, tasks_total=3)
    add_change(repo, COMPLETE, tasks_done=2, tasks_total=2)
    add_change(repo, WITHOUT_SPECS, tasks_done=0, tasks_total=1, with_specs=False)


def _observe(repo: Path, executable: Path) -> dict[str, Any]:
    adapter = OpenSpecAdapter(
        root=repo, executable=str(executable), openspec_root="openspec", schema="spec-driven"
    )
    active = adapter.list_changes()
    observed: dict[str, Any] = {
        "changes": sorted(
            (c.name, c.completed_tasks, c.total_tasks, c.status) for c in active.changes
        ),
        "root_is_repository": active.root.resolve() == repo.resolve(),
    }
    for change in (PARTIAL, COMPLETE, WITHOUT_SPECS):
        status = adapter.change_status(change)
        progress = adapter.apply_progress(change)
        validation = adapter.validate_change(change)
        observed[change] = {
            "status": status.model_dump(exclude={"change_root"}),
            "progress": progress.model_dump(),
            "valid": validation.valid,
            "issue_levels": [issue.level for issue in validation.issues],
        }
    return observed


def test_fake_and_real_executables_decode_to_the_same_values(
    real_openspec: Path,
    real_repo: Path,
    openspec_repo: Path,
    fake_openspec: FakeOpenSpec,
) -> None:
    for change in (PARTIAL, COMPLETE, WITHOUT_SPECS):
        run_real(real_openspec, real_repo, "new", "change", change)
    _populate(real_repo)
    _populate(openspec_repo)

    real = _observe(real_repo, real_openspec)
    fake = _observe(openspec_repo, fake_openspec.executable)

    assert fake == real

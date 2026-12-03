"""The fake OpenSpec answers like the real one, and archives and merges specs like it."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.openspec.deltas import base_requirements, confirm_spec_updates
from sinsekvo.openspec.inspect import find_archives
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


FOUR_OPERATIONS = "sv-demo-004-four"
SYNCED = "sv-demo-005-synced"
SPEC_FREE = "sv-demo-006-free"

BASE_SPEC = """# demo Specification

## Purpose

Demonstrates the four delta operations against an existing capability.

## Requirements

### Requirement: Bravo
The system SHALL do bravo.

#### Scenario: Bravo works
- **WHEN** bravo is invoked
- **THEN** it works

### Requirement: Charlie
The system SHALL do charlie.

#### Scenario: Charlie works
- **WHEN** charlie is invoked
- **THEN** it works

### Requirement: Delta
The system SHALL do delta.

#### Scenario: Delta works
- **WHEN** delta is invoked
- **THEN** it works
"""

FOUR_DELTA = """## ADDED Requirements

### Requirement: Echo
The system SHALL do echo.

#### Scenario: Echo works
- **WHEN** echo is invoked
- **THEN** it works

```text
### Requirement: Fake
```

## MODIFIED Requirements

### Requirement: Bravo
The system SHALL do bravo better.<SP>

#### Scenario: Bravo works
- **WHEN** bravo is invoked
- **THEN** it works better

## REMOVED Requirements

### Requirement: Charlie
**Reason**: It is obsolete.
**Migration**: None.

## RENAMED Requirements

- FROM: `### Requirement: Delta`
- TO: `### Requirement: Foxtrot`
""".replace("<SP>", "   ")

GOLF = """### Requirement: Golf
The system SHALL do golf.

#### Scenario: Golf works
- **WHEN** golf is invoked
- **THEN** it works
"""


def _run_tool(executable: Path, repo: Path, *args: str) -> None:
    completed = subprocess.run(
        [str(executable), *args],
        cwd=repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, f"{args}: {completed.stdout}\n{completed.stderr}"


def _create(executable: Path, repo: Path, change_id: str, delta: str | None) -> Path:
    _run_tool(executable, repo, "new", "change", change_id)
    change = add_change(repo, change_id, tasks_done=1, tasks_total=1, with_specs=False)
    if delta is None:
        with (change / ".openspec.yaml").open("a", encoding="utf-8") as metadata:
            metadata.write("skip_specs: true\n")
    else:
        spec = change / "specs" / "demo" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(delta, encoding="utf-8")
    return change


def _drive(executable: Path, repo: Path) -> dict[str, Any]:
    specs = repo / "openspec" / "specs"
    (specs / "demo").mkdir(parents=True, exist_ok=True)
    (specs / "demo" / "spec.md").write_text(BASE_SPEC, encoding="utf-8")
    openspec_dir = repo / "openspec"

    _create(executable, repo, FOUR_OPERATIONS, FOUR_DELTA)
    _run_tool(executable, repo, "archive", FOUR_OPERATIONS, "--yes")

    _create(executable, repo, SYNCED, "## ADDED Requirements\n\n" + GOLF)
    base = specs / "demo" / "spec.md"
    base.write_text(base.read_text(encoding="utf-8") + "\n" + GOLF, encoding="utf-8")
    _run_tool(executable, repo, "archive", SYNCED, "--yes")

    _create(executable, repo, SPEC_FREE, None)
    _run_tool(executable, repo, "archive", SPEC_FREE, "--yes", "--json")

    observed: dict[str, Any] = {}
    for change_id in (FOUR_OPERATIONS, SYNCED, SPEC_FREE):
        (archive,) = find_archives(openspec_dir, change_id)
        confirmation = confirm_spec_updates(archive, specs)
        observed[change_id] = {
            "confirmed": confirmation.confirmed,
            "notApplicable": confirmation.not_applicable,
            "capabilities": confirmation.capabilities,
            "problems": [problem.describe() for problem in confirmation.problems],
        }
        assert not (openspec_dir / "changes" / change_id).exists()
    observed["requirements"] = [
        (block.name, block.body) for block in base_requirements(base.read_text(encoding="utf-8"))
    ]
    return observed


def test_fake_and_real_archive_and_confirm_alike(
    real_openspec: Path,
    real_repo: Path,
    openspec_repo: Path,
    fake_openspec: FakeOpenSpec,
) -> None:
    real = _drive(real_openspec, real_repo)
    fake = _drive(fake_openspec.executable, openspec_repo)

    assert fake == real
    assert all(real[change]["confirmed"] for change in (FOUR_OPERATIONS, SYNCED, SPEC_FREE))
    assert real[SPEC_FREE]["notApplicable"] is True
    assert [name for name, _ in real["requirements"]] == ["Bravo", "Foxtrot", "Echo", "Golf"]


def test_base_spec_edited_after_a_real_archive_is_unconfirmed(
    real_openspec: Path, real_repo: Path
) -> None:
    specs = real_repo / "openspec" / "specs"
    (specs / "demo").mkdir(parents=True, exist_ok=True)
    (specs / "demo" / "spec.md").write_text(BASE_SPEC, encoding="utf-8")
    _create(real_openspec, real_repo, FOUR_OPERATIONS, FOUR_DELTA)
    _run_tool(real_openspec, real_repo, "archive", FOUR_OPERATIONS, "--yes")
    base = specs / "demo" / "spec.md"
    base.write_text(
        base.read_text(encoding="utf-8").replace("SHALL do echo.", "SHALL do echo twice."),
        encoding="utf-8",
    )
    (archive,) = find_archives(real_repo / "openspec", FOUR_OPERATIONS)

    confirmation = confirm_spec_updates(archive, specs)

    assert [(problem.capability, problem.requirement) for problem in confirmation.problems] == [
        ("demo", "Echo")
    ]

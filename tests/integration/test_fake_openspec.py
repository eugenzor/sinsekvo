"""The fake OpenSpec executable behaves like the shapes recorded in the design."""

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_change


def _run(fake: FakeOpenSpec, repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(fake.executable), *args], cwd=repo, capture_output=True, text=True, check=False
    )


def _json(fake: FakeOpenSpec, repo: Path, *args: str) -> dict[str, Any]:
    document = json.loads(_run(fake, repo, *args).stdout)
    assert isinstance(document, dict)
    return document


def test_default_version(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    result = _run(fake_openspec, openspec_repo, "--version")

    assert (result.returncode, result.stdout) == (0, "2.2.0\n")


def test_list_shape(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    add_change(openspec_repo, "demo-change", tasks_done=1, tasks_total=2)
    add_change(openspec_repo, "done-change", tasks_done=2, tasks_total=2)
    add_change(openspec_repo, "empty-change", tasks_done=0, tasks_total=0)

    document = _json(fake_openspec, openspec_repo, "list", "--json")

    assert document["root"] == {"path": str(openspec_repo), "source": "nearest"}
    assert [
        (change["name"], change["completedTasks"], change["totalTasks"], change["status"])
        for change in document["changes"]
    ] == [
        ("demo-change", 1, 2, "in-progress"),
        ("done-change", 2, 2, "complete"),
        ("empty-change", 0, 0, "no-tasks"),
    ]
    assert all(isinstance(change["lastModified"], str) for change in document["changes"])


def test_list_without_a_root(fake_openspec: FakeOpenSpec, git_repo: Path) -> None:
    result = _run(fake_openspec, git_repo, "list", "--json")
    document = json.loads(result.stdout)

    assert result.returncode == 1
    assert document["root"] is None
    assert document["status"][0]["code"] == "no_openspec_root"


def test_status_shape(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    add_change(openspec_repo, "demo-change")

    document = _json(fake_openspec, openspec_repo, "status", "--change", "demo-change", "--json")

    assert document["changeName"] == "demo-change"
    assert document["schemaName"] == "spec-driven"
    assert document["changeRoot"] == str(openspec_repo / "openspec" / "changes" / "demo-change")
    assert document["isComplete"] is False
    assert document["applyRequires"] == ["tasks"]
    assert [(a["id"], a["status"], a["requires"]) for a in document["artifacts"]] == [
        ("proposal", "done", []),
        ("specs", "done", ["proposal"]),
        ("design", "ready", ["proposal"]),
        ("tasks", "done", ["specs", "design"]),
    ]


def test_status_of_an_unknown_change(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    add_change(openspec_repo, "demo-change")

    result = _run(fake_openspec, openspec_repo, "status", "--change", "nope", "--json")
    document = json.loads(result.stdout)

    assert result.returncode == 1
    assert document["status"][0]["code"] == "change_error"
    assert "Change 'nope' not found" in document["status"][0]["message"]


def test_apply_instructions_shape(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    change = add_change(openspec_repo, "demo-change", tasks_done=1, tasks_total=2)

    document = _json(
        fake_openspec, openspec_repo, "instructions", "apply", "--change", "demo-change", "--json"
    )

    assert document["progress"] == {"total": 2, "complete": 1, "remaining": 1}
    assert document["state"] == "ready"
    assert document["tasks"] == [
        {
            "id": "1",
            "description": "1.1 Task 1",
            "done": True,
            "sourcePath": str(change / "tasks.md"),
            "line": 3,
        },
        {
            "id": "2",
            "description": "1.2 Task 2",
            "done": False,
            "sourcePath": str(change / "tasks.md"),
            "line": 4,
        },
    ]


def test_apply_instructions_report_all_done(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    add_change(openspec_repo, "demo-change", tasks_done=2, tasks_total=2)

    document = _json(
        fake_openspec, openspec_repo, "instructions", "apply", "--change", "demo-change", "--json"
    )

    assert document["state"] == "all_done"


def test_validate_shape(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    add_change(openspec_repo, "demo-change")

    result = _run(
        fake_openspec, openspec_repo, "validate", "demo-change", "--type", "change", "--strict",
        "--json",
    )  # fmt: skip
    document = json.loads(result.stdout)

    assert result.returncode == 0
    assert document["items"] == [
        {"id": "demo-change", "type": "change", "valid": True, "issues": [], "durationMs": 1}
    ]
    assert document["summary"]["totals"] == {"items": 1, "passed": 1, "failed": 0}


def test_validate_reports_an_unknown_change_as_invalid(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    result = _run(
        fake_openspec, openspec_repo, "validate", "nope", "--type", "change", "--strict", "--json"
    )
    document = json.loads(result.stdout)

    assert result.returncode == 1
    assert document["items"][0]["valid"] is False
    assert document["items"][0]["issues"][0]["level"] == "ERROR"


def test_archive_moves_the_change_under_a_dated_name(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    add_change(openspec_repo, "demo-change")
    fake_openspec.set_archive_date("2026-11-30")

    result = _run(fake_openspec, openspec_repo, "archive", "demo-change", "--yes")

    changes = openspec_repo / "openspec" / "changes"
    assert result.returncode == 0
    assert not (changes / "demo-change").exists()
    assert (changes / "archive" / "2026-11-30-demo-change" / "proposal.md").is_file()


def test_version_override(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    fake_openspec.set_version("1.9.3")

    assert _run(fake_openspec, openspec_repo, "--version").stdout == "1.9.3\n"


def test_response_override(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    fake_openspec.override("list", "--json", stdout="not json", stderr="boom\n", exit_code=7)

    result = _run(fake_openspec, openspec_repo, "list", "--json")

    assert (result.returncode, result.stdout, result.stderr) == (7, "not json", "boom\n")


def test_delay_override(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    fake_openspec.override("--version", stdout="2.2.0\n", delay=0.3)

    started = time.monotonic()
    _run(fake_openspec, openspec_repo, "--version")

    assert time.monotonic() - started >= 0.3


def test_unknown_command_fails(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    result = _run(fake_openspec, openspec_repo, "frobnicate")

    assert result.returncode == 1
    assert "unknown command" in result.stderr


def test_invocations_are_logged(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    add_change(openspec_repo, "demo-change")
    _run(fake_openspec, openspec_repo, "--version")
    _run(fake_openspec, openspec_repo, "list", "--json")

    assert fake_openspec.invocations() == [["--version"], ["list", "--json"]]
    assert fake_openspec.only_read_commands_were_used()

    _run(fake_openspec, openspec_repo, "archive", "demo-change", "--yes")

    assert not fake_openspec.only_read_commands_were_used()


DELTA = """## ADDED Requirements

### Requirement: Echo
The system SHALL do echo.

```text
### Requirement: Fake
```

## MODIFIED Requirements

### Requirement: Bravo
The system SHALL do bravo better.

## REMOVED Requirements

### Requirement: Charlie
**Reason**: obsolete

## RENAMED Requirements

- FROM: `### Requirement: Delta`
- TO: `### Requirement: Foxtrot`
"""

BASE = """# demo Specification

## Purpose

Demo.

## Requirements

### Requirement: Bravo
The system SHALL do bravo.

### Requirement: Charlie
The system SHALL do charlie.

### Requirement: Delta
The system SHALL do delta.
"""


def _delta_change(repo: Path, name: str, delta: str = DELTA) -> Path:
    change = add_change(repo, name, tasks_done=1, tasks_total=1, with_specs=False)
    spec = change / "specs" / "demo" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(delta, encoding="utf-8")
    return change


def test_new_change_creates_the_metadata(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    result = _run(fake_openspec, openspec_repo, "new", "change", "sv-demo-001-x")

    change = openspec_repo / "openspec" / "changes" / "sv-demo-001-x"
    assert result.returncode == 0
    assert sorted(path.name for path in change.iterdir()) == [".openspec.yaml"]
    lines = (change / ".openspec.yaml").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "schema: spec-driven"
    assert lines[1].startswith("created: ")


def test_new_change_refuses_an_existing_change(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    add_change(openspec_repo, "sv-demo-001-x")
    before = (openspec_repo / "openspec" / "changes" / "sv-demo-001-x" / "proposal.md").read_bytes()

    result = _run(fake_openspec, openspec_repo, "new", "change", "sv-demo-001-x")

    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert (
        openspec_repo / "openspec" / "changes" / "sv-demo-001-x" / "proposal.md"
    ).read_bytes() == before


def test_archive_merges_all_four_operations(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    fake_openspec.set_archive_date("2026-12-03")
    (openspec_repo / "openspec" / "specs" / "demo").mkdir()
    (openspec_repo / "openspec" / "specs" / "demo" / "spec.md").write_text(BASE, encoding="utf-8")
    _delta_change(openspec_repo, "sv-demo-002-y")

    document = _json(fake_openspec, openspec_repo, "archive", "sv-demo-002-y", "--yes", "--json")

    archive_path = openspec_repo / "openspec" / "changes" / "archive" / "2026-12-03-sv-demo-002-y"
    assert document == {
        "archive": {
            "change": "sv-demo-002-y",
            "archivedAs": "2026-12-03-sv-demo-002-y",
            "path": str(archive_path),
            "specsUpdated": True,
            "totals": {"added": 1, "modified": 1, "removed": 1, "renamed": 1},
        },
        "root": {"path": str(openspec_repo), "source": "nearest"},
    }
    merged = (openspec_repo / "openspec" / "specs" / "demo" / "spec.md").read_text(encoding="utf-8")
    assert merged == (
        "# demo Specification\n\n## Purpose\n\nDemo.\n\n## Requirements\n\n"
        "### Requirement: Bravo\nThe system SHALL do bravo better.\n\n"
        "### Requirement: Foxtrot\nThe system SHALL do delta.\n\n"
        "### Requirement: Echo\nThe system SHALL do echo.\n\n"
        "```text\n### Requirement: Fake\n```\n"
    )
    assert (archive_path / "specs" / "demo" / "spec.md").read_text(encoding="utf-8") == DELTA


def test_archive_creates_a_new_capability_with_the_upstream_skeleton(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    _delta_change(
        openspec_repo, "sv-demo-003-z", "## ADDED Requirements\n\n### Requirement: A\nA.\n"
    )

    _run(fake_openspec, openspec_repo, "archive", "sv-demo-003-z", "--yes")

    assert (openspec_repo / "openspec" / "specs" / "demo" / "spec.md").read_text() == (
        "# demo Specification\n\n## Purpose\n\nTBD - created by archiving change sv-demo-003-z. "
        "Update Purpose after archive.\n\n## Requirements\n\n### Requirement: A\nA.\n"
    )


def test_archive_does_not_add_a_synced_requirement_twice(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    delta = "## ADDED Requirements\n\n### Requirement: A\nA.\n"
    _delta_change(openspec_repo, "sv-demo-004-w", delta)
    spec = openspec_repo / "openspec" / "specs" / "demo" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text("# demo Specification\n\n## Requirements\n\n### Requirement: A\nA.\n")
    before = spec.read_bytes()

    document = _json(fake_openspec, openspec_repo, "archive", "sv-demo-004-w", "--yes", "--json")

    assert document["archive"]["totals"]["added"] == 0
    assert spec.read_bytes() == before


def test_archive_of_a_spec_free_change(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    change = add_change(openspec_repo, "sv-demo-005-v", with_specs=False)
    (change / ".openspec.yaml").write_text("schema: spec-driven\nskip_specs: true\n")

    document = _json(fake_openspec, openspec_repo, "archive", "sv-demo-005-v", "--yes", "--json")

    assert document["archive"]["specsUpdated"] is False
    assert "totals" not in document["archive"]
    assert not (openspec_repo / "openspec" / "specs" / "demo").exists()


def test_archive_of_a_missing_change_as_json(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    result = _run(fake_openspec, openspec_repo, "archive", "nope", "--yes", "--json")

    assert result.returncode == 1
    document = json.loads(result.stdout)
    assert document["archive"] is None
    assert document["status"][0]["code"] == "archive_change_not_found"


def test_validate_accepts_any_delta_header(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    _delta_change(
        openspec_repo, "sv-demo-006-u", "## REMOVED Requirements\n\n### Requirement: C\nGone.\n"
    )

    document = _json(
        fake_openspec, openspec_repo, "validate", "sv-demo-006-u", "--type", "change", "--json"
    )

    assert document["items"][0]["valid"] is True


def test_spec_free_change_validates_and_reports_skipped_specs(
    fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    change = add_change(
        openspec_repo, "sv-demo-007-t", with_specs=False, tasks_done=1, tasks_total=1
    )
    (change / ".openspec.yaml").write_text("schema: spec-driven\nskip_specs: true\n")
    (change / "design.md").write_text("# Design\n")

    validation = _json(
        fake_openspec, openspec_repo, "validate", "sv-demo-007-t", "--type", "change", "--json"
    )
    status = _json(fake_openspec, openspec_repo, "status", "--change", "sv-demo-007-t", "--json")

    item = validation["items"][0]
    assert item["valid"] is True
    assert [issue["level"] for issue in item["issues"]] == ["INFO"]
    assert {artifact["id"]: artifact["status"] for artifact in status["artifacts"]}["specs"] == (
        "skipped"
    )
    assert status["isComplete"] is True


def test_actor_is_logged(fake_openspec: FakeOpenSpec, openspec_repo: Path) -> None:
    _run(fake_openspec, openspec_repo, "list", "--json")
    subprocess.run(
        [str(fake_openspec.executable), "new", "change", "sv-demo-008-s"],
        cwd=openspec_repo,
        capture_output=True,
        check=False,
        env={**os.environ, "FAKE_OPENSPEC_ACTOR": "agent"},
    )

    assert fake_openspec.invocations_by(None) == [["list", "--json"]]
    assert fake_openspec.invocations_by("agent") == [["new", "change", "sv-demo-008-s"]]
    assert fake_openspec.only_read_commands_were_used()
    assert not fake_openspec.only_read_commands_were_used("agent")

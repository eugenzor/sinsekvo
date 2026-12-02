"""The fake OpenSpec executable behaves like the shapes recorded in the design."""

import json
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

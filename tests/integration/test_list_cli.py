"""``sinsekvo list``: discovery, verified counts, indicators, times and both forms."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.core.clock import format_timestamp
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.reporting.listing import list_plans
from tests.fixtures.agent import SimulatedAgent, configure, configure_checks, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import commit_all, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plans import chained_items, render_plan, write_plan
from tests.fixtures.reconciling import complete_through, plan_file, set_checkbox
from tests.fixtures.snapshots import tree_snapshot


def _list(repo: Path, *flags: str, env: dict[str, str] | None = None) -> CliResult:
    return run_cli("list", *flags, cwd=repo, env=env)


def _entries(repo: Path) -> list[dict[str, Any]]:
    result = _list(repo, "--json")
    assert result.returncode == 0, result.stderr
    plans = result.json()["plans"]
    assert isinstance(plans, list)
    return plans


def _entry(repo: Path, plan_id: str = "demo") -> dict[str, Any]:
    return next(entry for entry in _entries(repo) if entry["id"] == plan_id)


def _row(repo: Path, plan_id: str = "demo", **env: str) -> str:
    result = _list(repo, env=env or None)
    assert result.returncode == 0, result.stderr
    return next(line for line in result.stdout.splitlines() if line.split()[0] == plan_id)


def _stamp(**delta: float) -> str:
    return format_timestamp(datetime.now(UTC) - timedelta(**delta))


def _metadata(repo: Path, plan_id: str, created: str, updated: str) -> None:
    (repo / "sinsekvo" / "plans" / plan_id / "metadata.json").write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "planId": plan_id,
                "createdAt": created,
                "updatedAt": updated,
                "exploration": None,
                "proposalRevisions": [],
                "completion": None,
            },
            indent=2,
        )
        + "\n"
    )


def _agent_for(repo: Path, fake: FakeOpenSpec, plan_id: str, items: int) -> SimulatedAgent:
    write_plan(repo, plan_id, render_plan(plan_id, chained_items(items, plan_id)))
    commit_all(repo)
    agent = SimulatedAgent(repo, fake, plan_id=plan_id, in_process=True)
    assert agent.approve().returncode == 0
    assert agent.start().returncode == 0
    return agent


def _completed(repo: Path, fake: FakeOpenSpec, items: int = 1) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(items))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    return agent


# Discovery


def test_mix_of_plans(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure_checks(initialized_repo)
    write_plan(initialized_repo, "pending", render_plan("pending", chained_items(2, "pending")))
    done = _agent_for(initialized_repo, fake_openspec, "done", 1)
    assert done.drive().next["disposition"] == "completed"
    assert done.release().returncode == 0
    gone = _agent_for(initialized_repo, fake_openspec, "gone", 1)
    assert gone.drive().next["disposition"] == "completed"
    assert gone.release().returncode == 0
    assert run_cli("archive", "gone", cwd=initialized_repo).returncode == 0
    halted = _agent_for(initialized_repo, fake_openspec, "halted", 2)
    halted.end_session()

    entries = {entry["id"]: entry for entry in _entries(initialized_repo)}

    assert set(entries) == {"pending", "done", "halted"}
    assert entries["pending"]["status"] == "proposed"
    assert entries["done"]["status"] == "completed"
    assert entries["halted"]["status"] == "interrupted"
    assert _row(initialized_repo, "halted").endswith("interrupted")


def test_interrupted_archive_is_listed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    state = initialized_repo / "sinsekvo" / ".runtime" / "demo" / "state.json"
    document = json.loads(state.read_text())
    document["status"] = "archived"
    document["archive"] = {"path": "sinsekvo/archive/2026-12-05-demo", "archivedAt": _stamp()}
    state.write_text(json.dumps(document, indent=2) + "\n")

    entry = _entry(initialized_repo)

    assert entry["status"] == "completed"
    assert entry["diagnostic"]["code"] == "archive.pending"
    assert _row(initialized_repo).endswith("archive pending")


# Verified counts


def test_two_of_four(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(4))
    complete_through(agent, "002")

    assert "2/4 items" in _row(initialized_repo)
    entry = _entry(initialized_repo)
    assert (entry["completedItems"], entry["totalItems"]) == (2, 4)


def test_never_started(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo, chained_items(39))

    assert "0/39 items" in _row(initialized_repo)


def test_unverified_checkmark(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "002", checked=True)

    entry = _entry(initialized_repo)

    assert entry["completedItems"] == 1
    assert entry["diagnostic"]["code"] == "plan.checkbox_without_completion"
    assert _row(initialized_repo).endswith("discrepancy")


def test_removed_checkmark(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    before = plan_file(initialized_repo).read_bytes()

    entry = _entry(initialized_repo)

    assert entry["completedItems"] == 0
    assert entry["diagnostic"]["code"] == "plan.checkbox_missing"
    assert _row(initialized_repo).endswith("discrepancy")
    assert plan_file(initialized_repo).read_bytes() == before


# Completion


def test_accepted_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)

    entry = _entry(initialized_repo)
    row = _row(initialized_repo, TZ="UTC")

    completed_at = entry["completedAt"]
    assert entry["status"] == "completed"
    assert completed_at.endswith("Z")
    day = datetime.fromisoformat(completed_at)
    assert row.split()[1:] == ["\N{CHECK MARK}", "Complete", f"{day.day}/{day.month}/{day.year}"]


def test_final_verification_failed(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure(initialized_repo, execution={"max_attempts_per_stage": 1})
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    agent.script[("final", "verify", 1)] = "fail"
    agent.drive()

    row = _row(initialized_repo)

    assert "2/2 items" in row
    assert row.endswith("blocked")
    assert "Complete" not in row
    assert _entry(initialized_repo)["completedAt"] is None


def test_final_verification_pending(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    agent.advance_to(None, "verify")

    row = _row(initialized_repo)

    assert "2/2 items" in row
    assert row.endswith("verification pending")


# Times


def test_relative_steps(initialized_repo: Path) -> None:
    for plan_id, delta in (
        ("p30s", {"seconds": 30}),
        ("p12m", {"minutes": 12, "seconds": 20}),
        ("p3h", {"hours": 3, "minutes": 5}),
        ("p2d", {"days": 2, "hours": 1}),
    ):
        write_plan(initialized_repo, plan_id, render_plan(plan_id, chained_items(1, plan_id)))
        _metadata(initialized_repo, plan_id, _stamp(days=5), _stamp(**delta))

    rows = _list(initialized_repo).stdout.splitlines()[1:]

    assert [row.split()[0] for row in rows] == ["p30s", "p12m", "p3h", "p2d"]
    assert [" ".join(row.split()[3:]) for row in rows] == [
        "just now",
        "12m ago",
        "3h ago",
        "2d ago",
    ]


def test_local_timezone(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime" / "demo")
    metadata = plan_file(initialized_repo).parent / "metadata.json"
    document = json.loads(metadata.read_text())
    # A fixed completion needs a creation before it, whatever today's date is.
    document["createdAt"] = "2026-12-09T09:00:00Z"
    document["completion"]["completedAt"] = "2026-12-09T22:30:00Z"
    document["updatedAt"] = "2026-12-09T22:30:00Z"
    metadata.write_text(json.dumps(document, indent=2) + "\n")

    row = _row(initialized_repo, TZ="Pacific/Kiritimati")

    assert row.endswith("10/12/2026")
    assert _entry(initialized_repo)["completedAt"] == "2026-12-09T22:30:00Z"


def test_plan_without_recorded_times(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    assert _row(initialized_repo).endswith(" -")
    entry = _entry(initialized_repo)
    assert (entry["createdAt"], entry["updatedAt"]) == (None, None)


# Text form


def test_ascii_terminal(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)

    result = _list(initialized_repo, env={"PYTHONIOENCODING": "ascii"})

    assert result.returncode == 0, result.stderr
    assert "[x] Complete" in result.stdout


def test_empty_repository(initialized_repo: Path) -> None:
    text = _list(initialized_repo)
    structured = _list(initialized_repo, "--json")

    assert (text.returncode, text.stdout) == (0, "No plans found.\n")
    assert (structured.returncode, structured.json()["plans"]) == (0, [])


def test_only_archived_plans(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    assert run_cli("archive", "demo", cwd=initialized_repo).returncode == 0

    assert _list(initialized_repo).stdout == "No plans found.\n"
    assert _entries(initialized_repo) == []


# Drafts, invalid and unknown plans


def test_exploration_draft(initialized_repo: Path) -> None:
    directory = initialized_repo / "sinsekvo" / "plans" / "demo"
    directory.mkdir(parents=True)
    (directory / "exploration.md").write_text("# Exploring\n")
    _metadata(initialized_repo, "demo", _stamp(hours=2), _stamp(hours=2))

    row = _row(initialized_repo)
    entry = _entry(initialized_repo)

    assert row.split()[1:] == ["Exploring", "2h", "ago"]
    assert (entry["status"], entry["completedItems"], entry["totalItems"]) == (
        "exploring",
        None,
        None,
    )


def test_invalid_plan(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", invalid_plan("completion-after-paragraph.md"))

    result = _list(initialized_repo, "--json")

    assert result.returncode == 0
    entry = result.json()["plans"][0]
    assert (entry["status"], entry["completedItems"], entry["totalItems"]) == (
        "invalid",
        None,
        None,
    )
    assert entry["diagnostic"]["code"] == "plan.invalid"
    assert _row(initialized_repo).split()[1] == "invalid"


def test_unknown_progress_in_a_new_clone(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo, chained_items(5))
    set_checkbox(initialized_repo, "001", checked=True)
    set_checkbox(initialized_repo, "002", checked=True)

    entry = _entry(initialized_repo)

    assert "?/5 items" in _row(initialized_repo)
    assert (entry["status"], entry["completedItems"], entry["totalItems"]) == ("unknown", None, 5)
    assert entry["diagnostic"]["code"] == "state.missing"


def test_completed_plan_in_a_new_clone(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec, items=2)
    recorded = _entry(initialized_repo)["completedAt"]
    shutil.rmtree(initialized_repo / "sinsekvo" / ".runtime" / "demo")

    entry = _entry(initialized_repo)

    assert (entry["status"], entry["completedAt"]) == ("completed", recorded)
    assert "Complete" in _row(initialized_repo)


def test_invalid_directory_name(initialized_repo: Path) -> None:
    (initialized_repo / "sinsekvo" / "plans" / "Not_A_Plan").mkdir(parents=True)

    entry = _entry(initialized_repo, "Not_A_Plan")

    assert (entry["status"], entry["diagnostic"]["code"]) == ("invalid", "identifier.invalid")


# Read-only behavior and the JSON form


def test_listing_during_execution(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "archive")
    before = tree_snapshot(initialized_repo)

    text = _list(initialized_repo)
    structured = _list(initialized_repo, "--json")

    assert (text.returncode, structured.returncode) == (0, 0)
    text_ids = [line.split()[0] for line in text.stdout.splitlines()[1:]]
    assert text_ids == [entry["id"] for entry in structured.json()["plans"]] == ["demo"]
    assert tree_snapshot(initialized_repo) == before


def test_listing_does_not_move_activity_time(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0

    first = _entries(initialized_repo)
    second = _entries(initialized_repo)

    assert [entry["updatedAt"] for entry in first] == [entry["updatedAt"] for entry in second]


def test_paused_plan_entry(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0

    entry = _entry(initialized_repo)

    assert set(entry) == {
        "id",
        "status",
        "completedItems",
        "totalItems",
        "createdAt",
        "updatedAt",
        "completedAt",
    }
    assert (entry["status"], entry["completedItems"], entry["totalItems"]) == ("paused", 1, 3)
    assert entry["completedAt"] is None
    assert entry["createdAt"].endswith("Z") and entry["updatedAt"].endswith("Z")


def test_each_plan_file_is_read_at_most_twice(
    initialized_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(30):
        plan_id = f"plan-{number:02d}"
        write_plan(initialized_repo, plan_id, render_plan(plan_id, chained_items(2, plan_id)))
    reads: dict[str, int] = {}
    original = Path.read_bytes

    def counting(path: Path) -> bytes:
        if path.name == "plan.md":
            key = path.parent.name
            reads[key] = reads.get(key, 0) + 1
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", counting)

    rows = list_plans(Workspace.discover(initialized_repo))

    assert len(rows) == 30
    assert max(reads.values()) <= 2


def test_one_listing_of_pending_interrupted_completed_and_archived_plans(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    """AC-29: scope, verified counts, relative activity, completion date and order at once."""
    configure_checks(initialized_repo)
    write_plan(initialized_repo, "idle", render_plan("idle", chained_items(2, "idle")))
    _metadata(initialized_repo, "idle", _stamp(days=1), _stamp(hours=2, minutes=5))
    done = _agent_for(initialized_repo, fake_openspec, "done", 1)
    assert done.drive().next["disposition"] == "completed"
    assert done.release().returncode == 0
    gone = _agent_for(initialized_repo, fake_openspec, "gone", 1)
    assert gone.drive().next["disposition"] == "completed"
    assert gone.release().returncode == 0
    assert run_cli("archive", "gone", cwd=initialized_repo).returncode == 0
    wip = _agent_for(initialized_repo, fake_openspec, "wip", 3)
    complete_through(wip, "001")
    wip.end_session()

    entries = _entries(initialized_repo)
    text = _list(initialized_repo, env={"TZ": "UTC"})

    assert [entry["id"] for entry in entries] == ["wip", "idle", "done"]
    summary = {
        entry["id"]: (entry["status"], entry["completedItems"], entry["totalItems"])
        for entry in entries
    }
    assert summary == {
        "wip": ("interrupted", 1, 3),
        "idle": ("proposed", 0, 2),
        "done": ("completed", 1, 1),
    }
    completed_at = entries[2]["completedAt"]
    assert completed_at is not None
    assert completed_at.endswith("Z")
    assert entries[0]["completedAt"] is None
    assert entries[1]["completedAt"] is None
    assert text.returncode == 0, text.stderr
    rows = text.stdout.splitlines()[1:]
    assert [row.split()[0] for row in rows] == ["wip", "idle", "done"]
    assert rows[0].split()[1:6] == ["1/3", "items", "just", "now", "interrupted"]
    assert rows[1].split()[1:5] == ["0/2", "items", "2h", "ago"]
    day = datetime.fromisoformat(completed_at)
    assert rows[2].split()[1:] == [
        "\N{CHECK MARK}",
        "Complete",
        f"{day.day}/{day.month}/{day.year}",
    ]
    assert "gone" not in text.stdout

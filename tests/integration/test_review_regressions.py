"""Regressions found by the independent review of item 004."""

import json
import shutil
import time
from pathlib import Path

from tests.fixtures.agent import configure, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.crash import EVENT_APPEND, KILLED, STATE_WRITE, start_delayed
from tests.fixtures.engine import events_of, lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.reconciling import plan_file


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def test_completed_plan_edited_afterwards_is_never_reopened(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    path = plan_file(initialized_repo)
    path.write_bytes(path.read_bytes().replace(b"# Demo plan", b"# Demo plan, edited"))
    state_before = (_runtime(initialized_repo) / "state.json").read_bytes()

    recovered = agent.cli("run", "recover", "demo", "--json")
    archived = agent.cli("archive", "demo", "--json")
    started = agent.start()

    assert recovered.returncode == 3
    assert [f["code"] for f in recovered.json()["findings"]] == ["approval.digest_mismatch"]
    assert (archived.returncode, archived.json()["error"]["code"]) == (3, "archive.not_completed")
    assert (started.returncode, started.json()["status"]) == (0, "completed")
    assert (_runtime(initialized_repo) / "state.json").read_bytes() == state_before
    assert path.is_file()


def test_takeover_waits_for_a_transition_in_flight(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.next()
    marker = tmp_path / "in-flight"
    old = start_delayed(
        STATE_WRITE,
        3,
        marker,
        "run",
        "transition",
        "demo",
        "001",
        "--run-id",
        agent.run_id,
        "--run-token",
        agent.token,
        "--expected-revision",
        str(offered["stateRevision"]),
        "--stage",
        "explore",
        "--outcome",
        "started",
        cwd=initialized_repo,
    )
    deadline = time.monotonic() + 60
    while not marker.exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    agent.end_session()
    successor = agent.new_session()

    started = successor.start()
    old.communicate(timeout=60)

    assert started.returncode == 0, started.stderr
    assert old.returncode == 0
    state = state_of(initialized_repo)
    assert state["run"]["runId"] == successor.run_id
    revisions = [event["stateRevision"] for event in events_of(initialized_repo)]
    assert revisions == list(range(1, state["stateRevision"] + 1))
    assert [event["type"] for event in events_of(initialized_repo)][-3:] == [
        "stage.started",
        "run.interrupted",
        "run.started",
    ]


def test_automatic_archive_without_an_owner_process(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1), start=False)
    started = agent.cli("run", "start", "demo", "--json")
    assert started.returncode == 0, started.stderr
    agent.run_id, agent.token = started.json()["runId"], started.json()["runToken"]

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    assert state_of(initialized_repo)["status"] == "archived"
    assert not plan_file(initialized_repo).exists()


def test_same_session_after_its_run_start_was_killed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)
    agent.crash_on("start", EVENT_APPEND, "after")
    assert agent.start().returncode == KILLED
    lock_id = json.loads(lock_path(initialized_repo).read_text())["lockId"]

    refused = agent.start()
    confirmed = agent.start("--take-over-lock", lock_id)

    assert (refused.returncode, refused.json()["error"]["code"]) == (
        5,
        "lock.ownership_ambiguous",
    )
    assert "run token may never have been printed" in refused.json()["error"]["message"]
    assert confirmed.returncode == 0, confirmed.stderr
    assert agent.drive().next["disposition"] == "completed"


def test_plan_directory_moved_by_hand_is_recorded_by_recovery(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    assert agent.release().returncode == 0
    destination = initialized_repo / "sinsekvo" / "archive" / "2026-12-01-demo"
    destination.parent.mkdir(exist_ok=True)
    shutil.move(plan_file(initialized_repo).parent, destination)

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 0, result.stderr
    assert [r["code"] for r in result.json()["repairs"]] == ["archive.pending"]
    state = state_of(initialized_repo)
    assert (state["status"], state["archive"]["path"]) == (
        "archived",
        "sinsekvo/archive/2026-12-01-demo",
    )


def test_malformed_event_log_does_not_break_the_views(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    (_runtime(initialized_repo) / "state.json").unlink()
    events = _runtime(initialized_repo) / "events.jsonl"
    lines = [json.loads(line) for line in events.read_text().splitlines()]
    for line in lines:
        if line["type"] == "run.started":
            line["data"] = {}
    events.write_text("".join(json.dumps(line) + "\n" for line in lines))

    for command in (["status", "demo", "--json"], ["run", "reconcile", "demo", "--json"]):
        result = run_cli(*command, cwd=initialized_repo)
        assert result.returncode == 0, result.stderr
    listed = run_cli("list", "--json", cwd=initialized_repo).json()["plans"][0]
    assert (listed["status"], listed["diagnostic"]["code"]) == ("unknown", "state.missing")


def test_read_only_views_leave_a_missing_event_missing(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec)
    events = _runtime(initialized_repo) / "events.jsonl"
    events.write_bytes(b"".join(events.read_bytes().splitlines(keepends=True)[:-1]))
    before = events.read_bytes()
    revision = state_of(initialized_repo)["stateRevision"]

    status = run_cli("status", "demo", "--json", cwd=initialized_repo)
    for command in (["list", "--json"], ["run", "reconcile", "demo", "--json"]):
        assert run_cli(*command, cwd=initialized_repo).returncode == 0

    assert status.json()["persisted"]["stateRevision"] == revision
    assert [f["code"] for f in status.json()["drift"]] == ["events.missing"]
    assert events.read_bytes() == before

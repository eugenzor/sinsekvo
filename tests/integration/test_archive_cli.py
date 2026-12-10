"""``sinsekvo archive``, the archived status and the automatic archive policy."""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tests.fixtures.agent import SimulatedAgent, configure, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.crash import KILLED, METADATA_WRITE, PLAN_MOVE, STATE_WRITE, run_crashing
from tests.fixtures.engine import events_of, lock_path, state_of, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.reconciling import archive_dirs, complete_through, set_checkbox
from tests.fixtures.snapshots import content_snapshot

KIRITIMATI = "Pacific/Kiritimati"


def _plans(repo: Path) -> Path:
    return repo / "sinsekvo" / "plans"


def _archive(repo: Path) -> Path:
    return repo / "sinsekvo" / "archive"


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def _completed(repo: Path, fake: FakeOpenSpec, items: int = 2) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(items))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    return agent


def _archive_cli(repo: Path, *, tz: str = KIRITIMATI) -> CliResult:
    return run_cli("archive", "demo", "--json", cwd=repo, env={"TZ": tz})


def _local_dates(tz: str) -> set[str]:
    now = datetime.now(UTC)
    return {now.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d")}


# Archive command


def test_completed_plan_is_archived(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    before_dates = _local_dates(KIRITIMATI)
    plan_files = content_snapshot(_plans(initialized_repo) / "demo")
    openspec_before = content_snapshot(initialized_repo / "openspec")

    result = _archive_cli(initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    dates = before_dates | _local_dates(KIRITIMATI)
    assert document["archivePath"] in {f"sinsekvo/archive/{date}-demo" for date in dates}
    assert (document["planId"], document["status"], document["changed"]) == (
        "demo",
        "archived",
        True,
    )
    assert document["archivedAt"] == state_of(initialized_repo)["archive"]["archivedAt"]
    assert not (_plans(initialized_repo) / "demo").exists()
    archived = initialized_repo / document["archivePath"]
    assert content_snapshot(archived) == plan_files
    assert (archived / "plan.md").read_bytes().count(b"- [x] Complete") == 2
    for name in ("plan.md", "metadata.json", "report.md"):
        assert (archived / name).is_file()
    assert content_snapshot(initialized_repo / "openspec") == openspec_before
    for name in ("state.json", "events.jsonl", "evidence", "intents"):
        assert (_runtime(initialized_repo) / name).exists()
    state = state_of(initialized_repo)
    assert (state["status"], state["archive"]["path"]) == ("archived", document["archivePath"])
    assert events_of(initialized_repo)[-1]["type"] == "plan.archived"
    assert not lock_path(initialized_repo).exists()


def test_unknown_plan(initialized_repo: Path) -> None:
    result = run_cli("archive", "nothing", "--json", cwd=initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (2, "plan.not_found")


def _refused(repo: Path) -> None:
    before = content_snapshot(_plans(repo))
    result = _archive_cli(repo)
    assert (result.returncode, result.json()["error"]["code"]) == (3, "archive.not_completed")
    assert content_snapshot(_plans(repo)) == before
    assert not lock_path(repo).exists()


def test_incomplete_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0

    _refused(initialized_repo)


def test_blocked_final_verification(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure(initialized_repo, execution={"max_attempts_per_stage": 1})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("final", "verify", 1)] = "fail"
    agent.drive()
    assert agent.release().returncode == 0

    _refused(initialized_repo)


def test_never_approved_plan(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    _refused(initialized_repo)


def test_completed_plan_with_a_removed_checkmark(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _completed(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=False)

    result = _archive_cli(initialized_repo)

    assert result.returncode == 0, result.stderr
    plan = (initialized_repo / result.json()["archivePath"] / "plan.md").read_bytes()
    assert plan.count(b"- [x] Complete") == 2


def test_completed_plan_with_a_contradicted_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _completed(initialized_repo, fake_openspec)
    shutil.rmtree(archive_dirs(initialized_repo, "sv-demo-001-step")[0])
    before = content_snapshot(_plans(initialized_repo))

    result = _archive_cli(initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (3, "archive.not_completed")
    assert "item.completion_contradicted" in result.json()["error"]["message"]
    assert content_snapshot(_plans(initialized_repo)) == before


# Lock


def test_run_still_active(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.drive()
    before = content_snapshot(_plans(initialized_repo))

    result = _archive_cli(initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (5, "lock.held")
    assert content_snapshot(_plans(initialized_repo)) == before
    assert agent.release().returncode == 0


# Collisions


def test_destination_exists(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    for date in _local_dates("UTC"):
        (_archive(initialized_repo) / f"{date}-demo").mkdir(parents=True)
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = _archive_cli(initialized_repo, tz="UTC")

    assert (result.returncode, result.json()["error"]["code"]) == (3, "archive.collision")
    assert content_snapshot(initialized_repo / "sinsekvo") == before
    assert state_of(initialized_repo)["status"] == "completed"


def test_same_plan_id_archived_earlier(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    (_archive(initialized_repo) / "2026-11-01-demo").mkdir(parents=True)

    result = _archive_cli(initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (3, "archive.collision")
    assert "sinsekvo/archive/2026-11-01-demo" in result.json()["error"]["message"]
    assert (_plans(initialized_repo) / "demo").is_dir()


# Recovery from an interrupted move


def _crash_archive(repo: Path, target: str) -> None:
    killed = run_crashing(target, "before", 1, "archive", "demo", "--json", cwd=repo)
    assert killed.returncode == KILLED, killed.stderr
    lock_path(repo).unlink()


def test_killed_before_the_move(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    _crash_archive(initialized_repo, PLAN_MOVE)
    assert state_of(initialized_repo)["status"] == "archived"
    assert (_plans(initialized_repo) / "demo").is_dir()

    result = _archive_cli(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert result.json()["changed"] is True
    assert result.json()["archivePath"] == state_of(initialized_repo)["archive"]["path"]
    assert not (_plans(initialized_repo) / "demo").exists()


def test_killed_after_the_intent(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    _crash_archive(initialized_repo, STATE_WRITE)
    intent = _runtime(initialized_repo) / "intents" / "plan-archive.json"
    recorded = intent.read_bytes()
    assert state_of(initialized_repo)["status"] == "completed"

    result = _archive_cli(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert intent.read_bytes() == recorded
    assert result.json()["archivePath"] == json.loads(recorded)["preOperation"]["destination"]


def test_both_directories_after_an_interruption(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _completed(initialized_repo, fake_openspec)
    _crash_archive(initialized_repo, PLAN_MOVE)
    destination = initialized_repo / state_of(initialized_repo)["archive"]["path"]
    shutil.copytree(_plans(initialized_repo) / "demo", destination)
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = _archive_cli(initialized_repo)

    assert (result.returncode, result.json()["error"]["code"]) == (3, "archive.collision")
    assert content_snapshot(initialized_repo / "sinsekvo") == before


def test_interrupted_move_finished_by_recovery_on_a_later_day(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed(initialized_repo, fake_openspec)
    _crash_archive(initialized_repo, PLAN_MOVE)
    state_path = _runtime(initialized_repo) / "state.json"
    old = "sinsekvo/archive/2026-01-01-demo"
    recorded = state_of(initialized_repo)["archive"]["path"]
    state_path.write_text(state_path.read_text().replace(recorded, old))
    intent = _runtime(initialized_repo) / "intents" / "plan-archive.json"
    intent.write_text(intent.read_text().replace(recorded, old))

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 0, result.stderr
    assert [repair["code"] for repair in result.json()["repairs"]] == ["archive.pending"]
    assert (initialized_repo / old / "plan.md").is_file()
    assert not (_plans(initialized_repo) / "demo").exists()


def test_interrupted_move_finished_by_run_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed(initialized_repo, fake_openspec)
    _crash_archive(initialized_repo, PLAN_MOVE)

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert (result.json()["status"], result.json()["runId"]) == ("archived", None)
    assert not (_plans(initialized_repo) / "demo").exists()


def test_archive_without_runtime_state(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    shutil.rmtree(_runtime(initialized_repo))

    result = _archive_cli(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert (initialized_repo / result.json()["archivePath"] / "plan.md").is_file()
    assert not _runtime(initialized_repo).exists()


# Archived status


def test_apply_on_an_archived_plan(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _completed(initialized_repo, fake_openspec)
    path = _archive_cli(initialized_repo).json()["archivePath"]
    before = content_snapshot(initialized_repo / "sinsekvo")

    result = agent.start()

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["status"], document["archivePath"], document["runId"]) == (
        "archived",
        path,
        None,
    )
    assert content_snapshot(initialized_repo / "sinsekvo") == before


def test_plan_id_reused(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    assert _archive_cli(initialized_repo).returncode == 0
    write_demo_plan(initialized_repo, chained_items(1, "demo"))
    state_before = (_runtime(initialized_repo) / "state.json").read_bytes()

    result = run_cli(
        "plan",
        "approve",
        "demo",
        "--digest",
        "sha256:" + "0" * 64,
        "--json",
        cwd=initialized_repo,
    )

    assert (result.returncode, result.json()["error"]["code"]) == (3, "plan.archived")
    assert (_runtime(initialized_repo) / "state.json").read_bytes() == state_before


def test_repeated_archive(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed(initialized_repo, fake_openspec)
    first = _archive_cli(initialized_repo).json()
    before = content_snapshot(initialized_repo / "sinsekvo")

    again = _archive_cli(initialized_repo)

    assert again.returncode == 0, again.stderr
    assert (again.json()["archivePath"], again.json()["changed"]) == (first["archivePath"], False)
    assert first["commit"] == {"message": "Archive plan demo"}
    assert again.json()["commit"] is None
    assert content_snapshot(initialized_repo / "sinsekvo") == before


# Automatic archive policy


def test_policy_enabled(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))

    last = agent.drive()

    assert last.next["disposition"] == "completed"
    assert last.next["archivePath"].startswith("sinsekvo/archive/")
    assert (initialized_repo / last.next["archivePath"] / "plan.md").is_file()
    assert state_of(initialized_repo)["status"] == "archived"
    revision = state_of(initialized_repo)["stateRevision"]
    transition = agent.transition(None, "verify", "started", revision=revision)
    assert (transition.returncode, transition.json()["error"]["code"]) == (
        2,
        "transition.invalid",
    )
    released = agent.release()
    assert released.returncode == 0, released.stderr
    assert state_of(initialized_repo)["run"] is None
    assert state_of(initialized_repo)["status"] == "archived"


def test_policy_disabled(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))

    last = agent.drive()

    assert (last.next["disposition"], last.next["archivePath"]) == ("completed", None)
    assert (_plans(initialized_repo) / "demo" / "plan.md").is_file()


def test_killed_between_acceptance_and_automatic_archive(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.open(None, "verify")
    agent.crash_on("transition", METADATA_WRITE, "after")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == KILLED
    assert state_of(initialized_repo)["status"] == "completed"
    agent.end_session()

    result = agent.new_session().start()

    assert result.returncode == 0, result.stderr
    assert result.json()["status"] == "archived"
    assert not (_plans(initialized_repo) / "demo").exists()

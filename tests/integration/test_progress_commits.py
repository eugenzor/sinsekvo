"""The commit announcements of ``run start``, ``run transition`` and ``archive``.

The command line only names a commit and its message. These tests read the
answers and the records; the commits themselves are made by the agent and
are covered by the end-to-end tests.
"""

import re
import shutil
from pathlib import Path

import pytest

from tests.fixtures.agent import (
    GitLog,
    SimulatedAgent,
    Step,
    configure,
    configure_checks,
    prepare,
)
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import commit_all, git, state_of, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import ItemSpec, chained_items

ITEM_MESSAGES = [f"Step {number} (sv-demo-{number:03d}-step)" for number in (1, 2, 3)]
FINAL_MESSAGE = "Final report (demo)"
ARCHIVE_MESSAGE = "Archive plan demo"


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def _dirty(repo: Path, fake: FakeOpenSpec, items: int = 1) -> tuple[SimulatedAgent, CliResult]:
    """A plan whose first start records the developer's uncommitted file as the baseline."""
    agent = prepare(repo, fake, chained_items(items), start=False)
    (repo / "notes.txt").write_text("the developer's own work\n")
    started = agent.start("--approve-baseline")
    assert started.returncode == 0, started.stderr
    return agent, started


def _drive(agent: SimulatedAgent) -> list[Step]:
    assert agent.drive().next["disposition"] == "completed"
    return agent.history


def _commits(steps: list[Step]) -> list[tuple[str | None, str, dict[str, str] | None]]:
    """Target, stage and the ``commit`` member of every closing transition."""
    return [
        (step.next["itemId"], step.next["stage"], step.closed.json()["commit"])
        for step in steps
        if step.closed is not None
    ]


def _archive(repo: Path) -> CliResult:
    result = run_cli("archive", "demo", "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    return result


# run start


def test_run_start_reports_automatic_commits(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)

    document = agent.start().json()

    assert document["autoCommit"] is True
    assert document["baseline"]["clean"] is True


def test_run_start_with_the_setting_turned_off(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"auto_commit": False})
    agent = prepare(initialized_repo, fake_openspec, start=False)

    assert agent.start().json()["autoCommit"] is False


def test_approved_dirty_baseline_is_not_committed_at_any_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent, first = _dirty(initialized_repo, fake_openspec)

    assert first.json()["autoCommit"] is False
    assert first.json()["baseline"]["clean"] is False
    agent.advance_to("001", "apply")
    assert agent.release().returncode == 0
    (initialized_repo / "notes.txt").unlink()

    later = agent.start()

    assert later.returncode == 0, later.stderr
    assert (later.json()["resumed"], later.json()["autoCommit"]) == (True, False)
    assert later.json()["commit"] is None


def test_configured_dirty_baseline_is_not_committed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"allow_dirty_worktree": True})
    agent = prepare(initialized_repo, fake_openspec, start=False)
    (initialized_repo / "notes.txt").write_text("the developer's own work\n")

    document = agent.start().json()

    assert (document["baseline"]["approvedBy"], document["autoCommit"]) == ("config", False)


def test_run_start_without_a_run_reports_null(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    _drive(agent)
    assert agent.release().returncode == 0

    completed = agent.start().json()

    assert (completed["status"], completed["runId"], completed["autoCommit"]) == (
        "completed",
        None,
        None,
    )
    assert completed["commit"] is None
    _archive(initialized_repo)
    archived = agent.start().json()
    assert (archived["status"], archived["autoCommit"], archived["commit"]) == (
        "archived",
        None,
        None,
    )


@pytest.mark.parametrize(("enabled", "line"), [(True, "on"), (False, "off")])
def test_run_start_text_says_whether_the_run_commits(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, enabled: bool, line: str
) -> None:
    configure(initialized_repo, execution={"auto_commit": enabled})
    prepare(initialized_repo, fake_openspec, start=False)

    result = run_cli("run", "start", "demo", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    assert f"Automatic commits: {line}" in result.stdout.splitlines()


# run transition


def test_completing_transitions_name_the_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)

    commits = _commits(_drive(agent))

    assert [(item, stage, commit) for item, stage, commit in commits if commit is not None] == [
        ("001", "archive", {"message": ITEM_MESSAGES[0]}),
        ("002", "archive", {"message": ITEM_MESSAGES[1]}),
        ("003", "archive", {"message": ITEM_MESSAGES[2]}),
        (None, "verify", {"message": FINAL_MESSAGE}),
    ]
    # Five stages per item and the final verification, each closed once.
    assert len(commits) == 16
    opened = [step.started.json()["commit"] for step in agent.history if step.started is not None]
    assert opened == [None] * 16


def test_final_commit_is_named_when_the_plan_is_archived_automatically(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"archive_plan_automatically": True})
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))

    steps = _drive(agent)

    final = next(step for step in steps if step.next["itemId"] is None and step.closed)
    assert final.closed is not None
    assert final.closed.json()["planStatus"] == "archived"
    assert final.closed.json()["commit"] == {"message": FINAL_MESSAGE}


def test_failed_blocked_and_refused_transitions_name_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("001", "apply", 1)] = "fail"
    agent.script[("001", "archive", 1)] = "claim"
    agent.script[("001", "archive", 2)] = "block"

    last = agent.drive()

    # The archive that only claimed success fails its gate and is refused with exit code 3.
    refused = last.failed
    assert refused is not None and refused.returncode == 3
    assert "commit" not in refused.json()
    closed = [step.closed for step in agent.history if step.closed is not None]
    failed = next(result for result in closed if result.json().get("outcome") == "failed")
    assert failed.json()["commit"] is None
    assert state_of(initialized_repo)["items"]["001"]["status"] != "completed"


def test_blocked_outcome_names_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.script[("001", "archive", 1)] = "block"

    agent.drive()

    blocked = [step.closed for step in agent.history if step.closed is not None][-1]
    assert (blocked.json()["outcome"], blocked.json()["commit"]) == ("blocked", None)


def test_no_commit_is_named_with_the_setting_turned_off(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"auto_commit": False})
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))

    commits = _commits(_drive(agent))

    assert len(commits) == 11
    assert {commit for _, _, commit in commits} == {None}
    assert agent.release().returncode == 0
    assert _archive(initialized_repo).json()["commit"] is None


def test_no_commit_is_named_on_a_dirty_baseline(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent, _ = _dirty(initialized_repo, fake_openspec)

    commits = _commits(_drive(agent))

    assert len(commits) == 6
    assert {commit for _, _, commit in commits} == {None}
    assert agent.release().returncode == 0
    archived = _archive(initialized_repo).json()
    assert (archived["changed"], archived["commit"]) == (True, None)


def test_title_is_reduced_to_the_safe_characters(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    item = ItemSpec(
        item_id="001",
        change_id="sv-demo-001-step",
        title='Add `--json` to "list" & $HOME',
        prompt="Implement it.\n",
    )
    agent = prepare(initialized_repo, fake_openspec, [item])

    commits = _commits(_drive(agent))

    assert ("001", "archive", {"message": "Add --json to list HOME (sv-demo-001-step)"}) in commits


def test_text_of_a_transition_that_completes_nothing_names_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1), in_process=False)
    offered = agent.advance_to("001", "archive")
    step = agent.perform(offered)
    assert step.closed is not None and step.closed.json()["commit"] is not None
    offered = agent.next()
    opened = run_cli(
        "run",
        "transition",
        "demo",
        "--final",
        "--run-id",
        agent.run_id,
        "--run-token",
        agent.token,
        "--expected-revision",
        str(offered["stateRevision"]),
        "--stage",
        "verify",
        "--outcome",
        "started",
        cwd=initialized_repo,
    )

    assert opened.returncode == 0, opened.stderr
    assert "commit" not in opened.stdout


# Records


_VOLATILE = re.compile(
    r"\d{4}-\d{2}-\d{2}T[0-9:.]+Z"  # timestamps
    r"|sha256:[0-9a-f]{64}"  # digests of the configuration, evidence and fingerprints
    r"|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"  # transition and run identifiers
)


def _records(repo: Path) -> tuple[str, str]:
    """State and event log with timestamps, digests and run identities masked."""
    runtime = _runtime(repo)
    return (
        _VOLATILE.sub("<volatile>", (runtime / "state.json").read_text()),
        _VOLATILE.sub("<volatile>", (runtime / "events.jsonl").read_text()),
    )


def test_records_are_the_same_with_and_without_announced_commits(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    """Apart from times, digests and run identities, the records of a committed plan equal
    those of the same plan without commits byte for byte: nothing about a commit is kept."""
    agent = prepare(initialized_repo, fake_openspec, chained_items(2), start=False)
    twin = tmp_path / "twin"
    shutil.copytree(initialized_repo, twin, symlinks=True)
    configure(twin, execution={"auto_commit": False})
    commit_all(twin)
    silent = SimulatedAgent(twin, fake_openspec, in_process=True)
    assert agent.start().json()["autoCommit"] is True
    assert silent.start().json()["autoCommit"] is False

    announced = [commit for _, _, commit in _commits(_drive(agent)) if commit is not None]
    unannounced = [commit for _, _, commit in _commits(_drive(silent)) if commit is not None]

    assert (len(announced), unannounced) == (3, [])
    assert _records(initialized_repo) == _records(twin)
    for name in ("state.json", "events.jsonl"):
        text = (_runtime(initialized_repo) / name).read_text()
        assert "commit" not in text.lower()
        assert all(commit["message"] not in text for commit in announced)


# The commit of Sinsekvo's own files at run start


def _paused_between_items(repo: Path, fake: FakeOpenSpec, log_dir: Path) -> SimulatedAgent:
    """Item 001 completed and committed, item 002 not yet started, the run paused."""
    agent = prepare(repo, fake)
    agent.git_log = GitLog(log_dir)
    agent.advance_to("002", "explore")
    assert agent.pause().returncode == 0
    assert git(repo, "status", "--porcelain") == ""
    return agent


def _acknowledged_start(agent: SimulatedAgent) -> CliResult:
    refused = agent.start()
    assert refused.json()["error"]["code"] == "provenance.changed"
    digest = refused.json()["error"]["remediation"].split("--acknowledge-provenance ")[1]
    return agent.start("--acknowledge-provenance", digest.split("`")[0])


def test_raised_attempt_limit_is_committed_before_the_first_stage(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _paused_between_items(initialized_repo, fake_openspec, tmp_path)
    configure(initialized_repo, execution={"max_attempts_per_stage": 4})

    started = _acknowledged_start(agent)

    assert started.returncode == 0, started.stderr
    assert started.json()["commit"] == {"message": "Update Sinsekvo configuration"}
    assert agent.commits[-1] == "Update Sinsekvo configuration"
    assert git(initialized_repo, "status", "--porcelain") == ""
    assert agent.git_log is not None
    assert set(agent.git_log.subcommands()) <= {"rev-parse", "status", "ls-files"}


def test_revised_plan_is_committed_with_its_revision(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _paused_between_items(initialized_repo, fake_openspec, tmp_path)
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"- Revision: 1", b"- Revision: 2"))
    assert agent.approve().returncode == 0

    started = agent.start()

    assert started.json()["commit"] == {"message": "Plan demo revision 2"}
    assert git(initialized_repo, "log", "-1", "--format=%B") == "Plan demo revision 2\n\n"


def test_item_work_in_progress_names_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "verify")
    assert agent.pause().returncode == 0
    configure(initialized_repo, execution={"max_attempts_per_stage": 4})

    started = _acknowledged_start(agent)

    assert started.returncode == 0, started.stderr
    assert started.json()["commit"] is None


def test_nothing_uncommitted_names_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    agent = _paused_between_items(initialized_repo, fake_openspec, tmp_path)

    assert agent.start().json()["commit"] is None


def test_plan_that_is_not_committed_names_no_commit(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    configure(initialized_repo, execution={"auto_commit": False})
    agent = prepare(initialized_repo, fake_openspec, start=False)
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"- Revision: 1", b"- Revision: 2"))
    assert agent.approve().returncode == 0

    assert agent.start().json()["commit"] is None


def test_first_start_of_a_plan_that_was_never_committed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    configure_checks(initialized_repo)
    commit_all(initialized_repo)
    directory = write_demo_plan(initialized_repo).parent
    (directory / "proposal.md").write_text("# Proposal\n\nThe demo initiative.\n")
    agent = SimulatedAgent(initialized_repo, fake_openspec, in_process=True)
    assert agent.approve().returncode == 0
    head = git(initialized_repo, "rev-parse", "HEAD")
    agent.git_log = GitLog(tmp_path)

    started = agent.start()

    assert started.returncode == 0, started.stderr
    assert started.json()["commit"] == {"message": "Plan demo revision 1"}
    assert agent.commits == ["Plan demo revision 1"]
    committed = git(initialized_repo, "show", "--name-only", "--format=", "HEAD").split()
    assert {"sinsekvo/plans/demo/plan.md", "sinsekvo/plans/demo/proposal.md"} <= set(committed)
    assert git(initialized_repo, "rev-parse", "HEAD~1") == head
    assert git(initialized_repo, "status", "--porcelain") == ""
    assert set(agent.git_log.subcommands()) <= {"rev-parse", "status", "ls-files"}


def test_uncommitted_configuration_at_the_first_start_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)
    head = git(initialized_repo, "rev-parse", "HEAD")
    configure(initialized_repo, execution={"max_attempts_per_stage": 4})

    refused = agent.start()

    assert refused.returncode == 3, refused.stderr
    assert refused.json()["error"]["code"] == "worktree.dirty"
    assert state_of(initialized_repo)["run"] is None
    assert agent.commits == []
    assert git(initialized_repo, "rev-parse", "HEAD") == head

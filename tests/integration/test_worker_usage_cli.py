"""``run transition --worker-id``: the usage of a closing attempt, through the real command line.

Each scenario prepares a stage up to its closing transition, copies the
repository, and closes the stage in the copy without the option: the exit code
and the JSON output must be the same, so the option changes nothing but the
recorded usage.
"""

import os
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.agent import (
    TRANSCRIPT_CALLS,
    TRANSCRIPT_MODEL,
    SimulatedAgent,
    configure,
    plan_state,
    prepare,
)
from tests.fixtures.cli import CliResult
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.transcripts import MARKER, Call, write_calls

STAGES = ("explore", "propose", "apply", "verify", "archive")
RATES = {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1}


def _agent(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    return prepare(repo, fake, in_process=False)


def _twin(agent: SimulatedAgent, tmp_path: Path) -> SimulatedAgent:
    """The same repository at the same moment, for the command without the option."""
    copy = tmp_path / "twin"
    shutil.copytree(agent.repo, copy, symlinks=True)
    return replace(agent, repo=copy)


def _attempt(repo: Path, item_id: str, stage: str) -> dict[str, Any]:
    attempts = plan_state(repo)["items"][item_id]["attempts"]
    found: dict[str, Any] = [a for a in attempts if a["stage"] == stage][-1]
    return found


def _same(with_option: CliResult, without: CliResult) -> None:
    assert with_option.returncode == without.returncode == 0, with_option.stderr
    assert with_option.json() == without.json()


def _usage_notices(result: CliResult) -> list[str]:
    return [line for line in result.stderr.splitlines() if "usage unknown" in line]


def test_readable_transcript_is_recorded_and_priced(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    configure(initialized_repo, sync=False, pricing={TRANSCRIPT_MODEL: RATES})
    closing = agent.ready_to_close("001", "explore")
    agent.place_transcript("a1b2c3")
    twin = _twin(agent, tmp_path)

    with_option = agent.close(closing, "a1b2c3")
    without = twin.close(closing)

    _same(with_option, without)
    assert _usage_notices(with_option) == []
    usage = _attempt(initialized_repo, "001", "explore")["usage"]
    assert usage == {
        "source": "claude-code-transcript",
        "workerIds": ["a1b2c3"],
        "calls": 2,
        "models": [
            {
                "model": TRANSCRIPT_MODEL,
                "inputTokens": 4_000,
                "outputTokens": 1_000,
                "cacheWriteTokens": 5_000,
                "cacheReadTokens": 40_000,
            }
        ],
        # 4,000 x 10 + 1,000 x 50 + 5,000 x 12.5 + 40,000 x 1 micro-USD
        "costMicroUsd": 192_500,
    }
    assert _attempt(twin.repo, "001", "explore")["usage"] is None
    assert sum(call.total for call in TRANSCRIPT_CALLS) == 50_000


def test_two_delegations_of_one_attempt_are_summed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    closing = agent.ready_to_close("001", "explore")
    agent.place_transcript("first")
    write_calls(home_dir, "second", [Call("m1", "claude-sonnet-5-5", 1, 2, 3, 4)])

    result = agent.close(closing, "first", "second")

    assert result.returncode == 0, result.stderr
    usage = _attempt(initialized_repo, "001", "explore")["usage"]
    assert usage["workerIds"] == ["first", "second"]
    assert usage["calls"] == 3
    assert [model["model"] for model in usage["models"]] == [TRANSCRIPT_MODEL, "claude-sonnet-5-5"]
    assert usage["costMicroUsd"] is None


@pytest.mark.parametrize(
    ("worker_id", "named"),
    [("../../etc", "rejected worker identifier"), ("missing", "no transcript of worker")],
)
def test_unknown_usage_changes_nothing_but_a_diagnostic(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    home_dir: Path,
    tmp_path: Path,
    worker_id: str,
    named: str,
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    closing = agent.ready_to_close("001", "explore")
    twin = _twin(agent, tmp_path)

    with_option = agent.close(closing, worker_id)
    without = twin.close(closing)

    _same(with_option, without)
    (notice,) = _usage_notices(with_option)
    assert named in notice
    assert _attempt(initialized_repo, "001", "explore")["usage"] is None
    assert _attempt(initialized_repo, "001", "explore")["result"] == "passed"


def test_codex_records_no_usage(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    closing = agent.ready_to_close("001", "explore")
    agent.place_transcript("a1b2c3")
    twin = _twin(agent, tmp_path)
    codex = {stage: {"model": "codex-model", "effort": "high"} for stage in STAGES}
    for repo in (agent.repo, twin.repo):
        configure(repo, sync=False, agent={"provider": "codex"}, codex={"models": codex})

    with_option = agent.close(closing, "a1b2c3")
    without = twin.close(closing)

    _same(with_option, without)
    (notice,) = _usage_notices(with_option)
    assert "codex" in notice
    assert _attempt(initialized_repo, "001", "explore")["usage"] is None


def test_worker_named_when_an_attempt_opens_is_ignored(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path, tmp_path: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    offered = agent.advance_to("001", "explore")
    transcript = agent.place_transcript("a1b2c3")
    twin = _twin(agent, tmp_path)
    transcript.chmod(0)

    with_option = agent.transition(
        "001", "explore", "started", revision=offered["stateRevision"], worker_ids=["a1b2c3"]
    )
    without = twin.transition("001", "explore", "started", revision=offered["stateRevision"])
    transcript.chmod(0o600)

    _same(with_option, without)
    assert _usage_notices(with_option) == []
    assert _attempt(initialized_repo, "001", "explore")["usage"] is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
@pytest.mark.parametrize("refusal", ["token", "revision", "plan"])
def test_no_transcript_is_opened_before_the_checks(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path, refusal: str
) -> None:
    """An unreadable transcript would be reported if it were opened; nothing is reported."""
    agent = _agent(initialized_repo, fake_openspec)
    closing = agent.ready_to_close("001", "explore")
    transcript = agent.place_transcript("a1b2c3")
    transcript.chmod(0)
    revision = closing.revision
    if refusal == "token":
        agent = replace(agent, token=agent.token[::-1])
    elif refusal == "revision":
        revision -= 1
    else:
        plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
        plan.write_bytes(plan.read_bytes().replace(b"## Goal\n", b"## Goal\n\nEdited.\n", 1))

    result = agent.transition(
        "001",
        "explore",
        "passed",
        revision=revision,
        evidence=closing.evidence,
        observed=closing.observed,
        worker_ids=["a1b2c3"],
    )
    transcript.chmod(0o600)

    assert result.returncode in (5, 6), result.stderr
    assert _usage_notices(result) == []
    assert _attempt(initialized_repo, "001", "explore")["result"] == "open"


def test_no_transcript_text_leaves_the_transcript(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, home_dir: Path
) -> None:
    agent = _agent(initialized_repo, fake_openspec)
    agent.transcripts = True
    outputs: list[str] = []

    last = agent.drive()

    assert last.next["disposition"] == "completed", last
    for step in agent.history:
        for result in (step.started, step.closed):
            if result is not None:
                outputs += [result.stdout, result.stderr]
    runtime = initialized_repo / "sinsekvo" / ".runtime" / "demo"
    plan = initialized_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    assert MARKER in (home_dir / ".claude").joinpath(
        "projects", "-tmp-repo", "5d1c0c4e-session", "subagents", "agent-001-explore-1.jsonl"
    ).read_text(encoding="utf-8")
    for path in (runtime / "state.json", runtime / "events.jsonl", plan):
        assert MARKER not in path.read_text(encoding="utf-8"), path
    assert all(MARKER not in output for output in outputs)
    attempts = [
        attempt
        for target in [*plan_state(initialized_repo)["items"].values()]
        for attempt in target["attempts"]
    ]
    assert attempts
    assert all(attempt["usage"]["calls"] == 2 for attempt in attempts)

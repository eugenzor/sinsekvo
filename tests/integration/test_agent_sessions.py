"""The simulated agent's session: an owner process that can end abruptly."""

import json
import os
from pathlib import Path

from tests.fixtures.agent import prepare
from tests.fixtures.engine import lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec


def test_session_ended_mid_stage_leaves_lock_and_open_attempt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    lock = json.loads(lock_path(initialized_repo).read_text())
    assert lock["owner"]["pid"] == agent.owner_pid != os.getpid()
    agent.script[("001", "propose", 1)] = "interrupt-after"

    last = agent.drive()

    assert last.interrupted
    assert not agent.session_alive
    assert lock_path(initialized_repo).exists()
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["stage"], item["attempts"][-1]["result"]) == ("propose", "open")
    assert (initialized_repo / "openspec" / "changes" / "sv-demo-001-step").is_dir()


def test_new_session_has_another_owner_and_no_run(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)
    agent.script[("001", "explore", 1)] = "interrupt-before"
    agent.script[("001", "apply", 1)] = "fail"

    successor = agent.new_session()

    assert successor.owner_pid != agent.owner_pid
    assert successor.session_alive
    assert (successor.run_id, successor.token) == ("", "")
    assert successor.script == {("001", "apply", 1): "fail"}
    successor.end_session()
    agent.end_session()

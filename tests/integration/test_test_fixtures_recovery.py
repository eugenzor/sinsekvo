"""Self-tests of the crash launcher and the snapshot helper."""

import json
import time
from pathlib import Path

from tests.fixtures.agent import prepare
from tests.fixtures.crash import KILLED, STATE_WRITE, run_crashing
from tests.fixtures.engine import events_of, lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.snapshots import tree_snapshot


def test_killed_after_the_state_write(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    offered = agent.next()
    lock_before = lock_path(initialized_repo).read_bytes()

    killed = run_crashing(
        STATE_WRITE,
        "after",
        1,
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

    assert killed.returncode == KILLED, killed.stderr
    assert state_of(initialized_repo)["stateRevision"] == offered["stateRevision"] + 1
    assert events_of(initialized_repo)[-1]["stateRevision"] == offered["stateRevision"]
    assert lock_path(initialized_repo).read_bytes() == lock_before


def test_snapshot_detects_a_rewrite_with_identical_content(tmp_path: Path) -> None:
    path = tmp_path / "a" / "file.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"k": 1}))
    before = tree_snapshot(tmp_path)

    time.sleep(0.05)
    path.write_text(json.dumps({"k": 1}))

    after = tree_snapshot(tmp_path)
    assert after != before
    assert after["a/file.json"][0] == before["a/file.json"][0]
    assert tree_snapshot(tmp_path) == after

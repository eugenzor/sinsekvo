"""Sinsekvo makes no network request: every command runs under a guard that refuses one.

A complete initiative is driven through the real command line in subprocesses,
with every other command around it, while the guard of
``tests/fixtures/network_guard.py`` refuses and records each connection
attempt and name lookup of every Python process. The command paths the guard
saw are compared with the command tree, so a command added later fails the
test until it is exercised here.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.instructions import command_tree
from tests.fixtures.network_guard import NetworkGuard, command_paths, leaf_commands
from tests.fixtures.plans import chained_items
from tests.fixtures.repos import install_required_skills


@pytest.fixture
def guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NetworkGuard:
    guard = NetworkGuard.create(tmp_path / "guard")
    guard.activate(monkeypatch)
    return guard


def _ok(result: CliResult) -> CliResult:
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def _credentials(agent: SimulatedAgent) -> tuple[str, ...]:
    return ("--run-id", agent.run_id, "--run-token", agent.token)


def _initiative(repo: Path, home: Path, fake: FakeOpenSpec) -> None:
    """Every command of the command line, around one plan driven to its archive."""
    install_required_skills(home / ".claude" / "skills")
    _ok(run_cli("init", "--json", cwd=repo))
    _ok(run_cli("doctor", "--json", cwd=repo))
    _ok(run_cli("update", "--check", "--json", cwd=repo))
    _ok(run_cli("update", "--json", cwd=repo))
    agent = prepare(repo, fake, chained_items(2), in_process=False, start=False)
    _ok(agent.cli("plan", "record", "demo", "--activity", "proposal", "--json"))
    _ok(agent.start())
    _ok(agent.cli("run", "heartbeat", "demo", *_credentials(agent), "--json"))
    agent.advance_to("001", "apply")
    _ok(agent.pause())
    _ok(run_cli("run", "reconcile", "demo", "--json", cwd=repo))
    _ok(run_cli("run", "recover", "demo", "--json", cwd=repo))
    _ok(run_cli("status", "demo", cwd=repo))
    _ok(run_cli("list", "--json", cwd=repo))
    successor = agent.new_session()
    # Its closing transitions name their workers, so the transcripts are read under the guard.
    successor.transcripts = True
    _ok(successor.start())
    last = successor.drive()
    assert last.next["disposition"] == "completed", last
    _ok(successor.release())
    _ok(run_cli("archive", "demo", "--json", cwd=repo))
    _ok(run_cli("list", cwd=repo))


def test_every_command_runs_without_a_network_attempt(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec, guard: NetworkGuard
) -> None:
    _initiative(openspec_repo, home_dir, fake_openspec)

    assert guard.attempts() == []
    assert any(
        "--worker-id" in argv for argv in guard.sinsekvo_invocations() if "transition" in argv
    )
    tree = command_tree()
    exercised = command_paths(guard.sinsekvo_invocations(), tree)
    assert exercised == leaf_commands(tree)
    # The fake OpenSpec ran under the guard as well.
    assert any(
        Path(argv[1]).name == "fake_openspec.py" for argv in guard.processes() if len(argv) > 1
    )


def test_a_command_that_is_not_exercised_is_named() -> None:
    tree = command_tree()
    invocations = [[*path, "demo"] for path in leaf_commands(tree) if path != ("run", "recover")]

    missing = leaf_commands(tree) - command_paths(invocations, tree)

    assert missing == {("run", "recover")}


@pytest.mark.parametrize(
    "code",
    [
        "import socket; socket.create_connection(('192.0.2.1', 9), timeout=1)",
        "import socket; socket.getaddrinfo('example.invalid', 80)",
        "import socket; s = socket.socket(); s.connect_ex(('127.0.0.1', 9))",
        "import socket; socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('127.0.0.1', 9))",
    ],
)
def test_the_guard_records_an_attempt_of_a_child_process(guard: NetworkGuard, code: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, encoding="utf-8", check=False
    )

    assert completed.returncode != 0
    assert "network access refused by the test guard" in completed.stderr
    (attempt,) = guard.attempts()
    assert attempt["argv"][-1] == code
    assert guard.processes()[-1][-1] == code


def test_the_local_host_name_stays_readable(guard: NetworkGuard) -> None:
    completed = subprocess.run(
        [sys.executable, "-c", "import socket; print(socket.gethostname())"],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip()
    assert guard.attempts() == []

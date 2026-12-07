"""What Sinsekvo stores and prints holds no secret and no output of the programs it runs.

A plan is run to completion and archived through the real command line with a
failed and a blocked stage and a recovery in between, while a marker sits in
an environment variable and the fake OpenSpec prints a second marker on
standard error in every call and beside its JSON in every failing call.
Afterwards no file under ``sinsekvo/`` and no standard output of any command
contains a run token (apart from the one ``run start`` printed it in) or
either marker.
"""

import getpass
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

import tests.fixtures.agent as agent_module
from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.evidence import evidence_document, write_evidence
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items

CHANGE = "sv-demo-001-step"
ENVIRONMENT_MARKER = "env-secret-5f1c0b7e"
OPENSPEC_MARKER = "openspec-noise-9d2a64c3"
SECRET_VARIABLE = "SINSEKVO_TEST_SECRET"  # noqa: S105 - a variable name, not a value
SMOKE_RECORDS = sorted(
    path for path in (Path(__file__).parents[2] / "docs" / "smoke").iterdir() if path.is_dir()
)


@dataclass(frozen=True)
class Invocation:
    args: tuple[str, ...]
    result: CliResult

    def printed_token(self) -> str | None:
        """The run token a successful ``run start`` printed, the one place it may appear."""
        if self.args[:2] != ("run", "start") or self.result.returncode != 0:
            return None
        token = self.result.json().get("runToken")
        return token if isinstance(token, str) else None


class Recorder:
    """Runs the command line like ``run_cli`` and keeps every invocation."""

    def __init__(self) -> None:
        self.invocations: list[Invocation] = []

    def __call__(
        self,
        *args: str,
        cwd: Path,
        env: Mapping[str, str] | None = None,
        use_console_script: bool = False,
    ) -> CliResult:
        result = run_cli(*args, cwd=cwd, env=env, use_console_script=use_console_script)
        self.invocations.append(Invocation(args, result))
        return result

    def tokens(self) -> set[str]:
        """Every run token that ``run start`` printed."""
        return {
            token
            for invocation in self.invocations
            if (token := invocation.printed_token()) is not None
        }


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(agent_module, "run_cli", recorder)
    return recorder


def _stored_files(repo: Path) -> dict[str, bytes]:
    return {
        path.relative_to(repo).as_posix(): path.read_bytes()
        for path in sorted((repo / "sinsekvo").rglob("*"))
        if path.is_file()
    }


def _refused_proposal(agent: SimulatedAgent) -> None:
    """Close a proposal without a delta: Sinsekvo's strict validation by OpenSpec fails."""
    agent.open("001", "propose")
    assert agent.openspec("new", "change", CHANGE).returncode == 0
    change = agent.repo / "openspec" / "changes" / CHANGE
    (change / "proposal.md").write_text("## Why\n\nNo delta yet.\n", encoding="utf-8")
    (change / "tasks.md").write_text("- [ ] 1.1 Task\n", encoding="utf-8")
    offered = agent.next()
    document = evidence_document(
        plan_id="demo", item_id="001", stage="propose", attempt=offered["attempt"]
    )
    evidence = write_evidence(
        agent.repo, "demo", f"item-001-propose-{offered['attempt']}.json", document
    )
    refused = agent.transition(
        "001", "propose", "passed", revision=offered["stateRevision"], evidence=evidence
    )
    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert refused.json()["error"]["code"] == "gate.validation_failed"


def _run_with_failures_and_recovery(
    repo: Path, fake: FakeOpenSpec, recorder: Recorder
) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(2), in_process=False, start=False)
    agent.script[("002", "verify", 1)] = "block"
    assert agent.start().returncode == 0
    _refused_proposal(agent)
    blocked = agent.drive()
    assert blocked.next["disposition"] == "blocked", blocked.next
    agent.end_session()
    recovered = recorder("run", "recover", "demo", "--json", cwd=repo)
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr
    successor = agent.new_session()
    started = successor.start()
    assert started.returncode == 0, started.stdout + started.stderr
    last = successor.drive()
    assert last.next["disposition"] == "completed", last.next
    assert successor.release().returncode == 0
    for args in (("status", "demo", "--json"), ("list", "--json"), ("archive", "demo", "--json")):
        result = recorder(*args, cwd=repo)
        assert result.returncode == 0, result.stdout + result.stderr
    return successor


def test_no_token_environment_value_or_program_output_is_stored(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    recorder: Recorder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(SECRET_VARIABLE, ENVIRONMENT_MARKER)
    fake_openspec.set_noise(OPENSPEC_MARKER)

    _run_with_failures_and_recovery(initialized_repo, fake_openspec, recorder)

    tokens = recorder.tokens()
    assert len(tokens) == 2
    assert fake_openspec.noisy_failures(actor=None), "no failing OpenSpec call by Sinsekvo"
    secrets = [*tokens, ENVIRONMENT_MARKER, OPENSPEC_MARKER]
    for name, content in _stored_files(initialized_repo).items():
        for secret in secrets:
            assert secret.encode() not in content, (name, secret)
    for invocation in recorder.invocations:
        own_token = invocation.printed_token()
        for secret in secrets:
            if secret != own_token:
                assert secret not in invocation.result.stdout, (invocation.args, secret)


@pytest.mark.parametrize("record", SMOKE_RECORDS, ids=lambda record: record.name)
def test_stored_session_record_names_no_home_user_or_host(record: Path) -> None:
    home = str(Path.home())
    user = getpass.getuser()
    host = socket.gethostname()
    for path in sorted(record.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        assert home not in text, path
        for name in (user, host):
            if len(name) >= 3:
                assert name not in text, (path, name)

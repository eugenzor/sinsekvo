"""Every command validates what it is given before it touches anything (AC-14).

Plan IDs and item IDs are refused by every command that takes one, found from
the command line itself, so a command added later fails the completeness test
until it is listed here. Evidence paths must stay inside the plan's evidence
directory. Run IDs, lock IDs and digests are refused without a file being
created or opened by their name and without reaching any program; the guard
of ``tests/fixtures/network_guard.py`` observes every file the processes open
and every program they start.
"""

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
import typer

from sinsekvo.cli import app
from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import approve, write_demo_plan
from tests.fixtures.evidence import evidence_document
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.network_guard import NetworkGuard
from tests.fixtures.runtime import DIGEST, runtime_snapshot
from tests.fixtures.snapshots import Snapshot, content_snapshot, tree_snapshot

RUN_ID = "0f3c2b8e-5b7a-4c1e-9a6d-2f4e8b1c7d90"
TOKEN = "token-of-no-run"  # noqa: S105 - a placeholder that matches no run
IDENTIFIER_PARAMETERS = frozenset({"plan_id", "item_id"})
UNSAFE_PLAN_IDS = ("../x", "a/b", "Demo", "")
UNSAFE_ITEM_IDS = ("../001", "0/1", "")
# Values that would create or name a file, or run a command, if they reached a path or a shell.
HOSTILE_VALUES = (
    "../../evil-value",
    "evil/value",
    "$(touch pwned-value)",
    "x; touch pwned-value",
    "`touch pwned-value`",
)
HOSTILE_MARKERS = ("evil-value", "evil/value", "pwned-value")

Invocation = Callable[[str, str], list[str]]


def _credentials() -> list[str]:
    return ["--run-id", RUN_ID, "--run-token", TOKEN]


# A minimal invocation of each command that takes a plan ID or an item ID.
INVOCATIONS: dict[tuple[str, ...], Invocation] = {
    ("plan", "validate"): lambda plan, item: [plan, "--json"],
    ("plan", "approve"): lambda plan, item: [plan, "--digest", DIGEST, "--json"],
    ("plan", "record"): lambda plan, item: [plan, "--activity", "proposal", "--json"],
    ("status",): lambda plan, item: [plan, "--json"],
    ("archive",): lambda plan, item: [plan, "--json"],
    ("run", "start"): lambda plan, item: [plan, "--owner-pid", str(os.getpid()), "--json"],
    ("run", "next"): lambda plan, item: [plan, "--run-id", RUN_ID, "--json"],
    ("run", "context"): lambda plan, item: [plan, item, "--json"],
    ("run", "transition"): lambda plan, item: [
        plan,
        item,
        *_credentials(),
        "--expected-revision",
        "1",
        "--stage",
        "explore",
        "--outcome",
        "started",
        "--json",
    ],
    ("run", "heartbeat"): lambda plan, item: [plan, *_credentials(), "--json"],
    ("run", "pause"): lambda plan, item: [plan, *_credentials(), "--json"],
    ("run", "release"): lambda plan, item: [plan, *_credentials(), "--json"],
    ("run", "reconcile"): lambda plan, item: [plan, "--json"],
    ("run", "recover"): lambda plan, item: [plan, "--json"],
}


def identifier_commands() -> dict[tuple[str, ...], frozenset[str]]:
    """Each command of the command line with the identifier parameters it takes."""
    found: dict[tuple[str, ...], frozenset[str]] = {}

    def visit(path: tuple[str, ...], command: Any) -> None:
        for name, child in getattr(command, "commands", {}).items():
            visit((*path, name), child)
        names = {parameter.name for parameter in command.params} & IDENTIFIER_PARAMETERS
        if names:
            found[path] = frozenset(names)

    visit((), typer.main.get_command(app))
    return found


def unlisted_commands(
    commands: Mapping[tuple[str, ...], frozenset[str]],
    invocations: Mapping[tuple[str, ...], Invocation],
) -> list[str]:
    """Commands that take an identifier but have no invocation here, and stale entries."""
    missing = [" ".join(path) for path in commands if path not in invocations]
    stale = [" ".join(path) for path in invocations if path not in commands]
    return sorted(missing + stale)


@pytest.fixture
def repo(initialized_repo: Path) -> Path:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    return initialized_repo


@pytest.fixture
def guard(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> NetworkGuard:
    guard = NetworkGuard.create(tmp_path_factory.mktemp("guard") / "guard")
    guard.activate(monkeypatch, observe=True)
    return guard


def _surroundings(repo: Path, home: Path) -> dict[str, Snapshot]:
    """The repository, the home directory and the directory around them."""
    return {
        "repository": tree_snapshot(repo),
        "home": tree_snapshot(home),
        "parent": tree_snapshot(repo.parent),
    }


def _changed(before: Mapping[str, Snapshot], after: Mapping[str, Snapshot]) -> list[str]:
    """The entries whose content or modification time differ, as ``<area>:<path>``."""
    return sorted(
        f"{area}:{path}"
        for area in before
        for path in before[area].keys() | after[area].keys()
        if before[area].get(path) != after[area].get(path)
    )


def _refused_as_invalid_identifier(result: CliResult) -> None:
    assert result.returncode == 2, result.stdout + result.stderr
    assert result.json()["error"]["code"] == "identifier.invalid"


# Plan IDs and item IDs


def test_every_command_with_an_identifier_is_listed() -> None:
    assert unlisted_commands(identifier_commands(), INVOCATIONS) == []


def test_a_command_missing_from_the_table_is_named() -> None:
    partial = {path: build for path, build in INVOCATIONS.items() if path != ("run", "pause")}

    assert unlisted_commands(identifier_commands(), partial) == ["run pause"]


@pytest.mark.parametrize("path", sorted(INVOCATIONS), ids=" ".join)
def test_unsafe_plan_ids_are_refused(repo: Path, home_dir: Path, path: tuple[str, ...]) -> None:
    before = _surroundings(repo, home_dir)

    for plan_id in UNSAFE_PLAN_IDS:
        result = run_cli(*path, *INVOCATIONS[path](plan_id, "001"), cwd=repo)

        _refused_as_invalid_identifier(result)
        assert _changed(before, _surroundings(repo, home_dir)) == [], (path, plan_id)


@pytest.mark.parametrize(
    "path", [path for path, names in identifier_commands().items() if "item_id" in names]
)
def test_unsafe_item_ids_are_refused(repo: Path, home_dir: Path, path: tuple[str, ...]) -> None:
    before = _surroundings(repo, home_dir)

    for item_id in UNSAFE_ITEM_IDS:
        result = run_cli(*path, *INVOCATIONS[path]("demo", item_id), cwd=repo)

        _refused_as_invalid_identifier(result)
        assert _changed(before, _surroundings(repo, home_dir)) == [], (path, item_id)


def test_item_id_commands_are_the_expected_ones() -> None:
    with_items = {path for path, names in identifier_commands().items() if "item_id" in names}

    assert with_items == {("run", "context"), ("run", "transition")}


# Evidence paths


@pytest.fixture
def agent(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> SimulatedAgent:
    return prepare(initialized_repo, fake_openspec, in_process=False)


def _outside_evidence(agent: SimulatedAgent, attempt: int) -> Path:
    """A valid evidence document that lies outside the repository."""
    document = evidence_document(plan_id="demo", item_id="001", stage="explore", attempt=attempt)
    outside = agent.repo.parent / "outside" / "item-001-explore-1.json"
    outside.parent.mkdir(exist_ok=True)
    outside.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return outside


@pytest.mark.parametrize("form", ["absolute", "dot-dot", "link"])
def test_evidence_outside_the_evidence_directory_is_refused(
    agent: SimulatedAgent, form: str
) -> None:
    offered = agent.open("001", "explore")
    outside = _outside_evidence(agent, offered["attempt"])
    evidence_dir = agent.repo / "sinsekvo" / ".runtime" / "demo" / "evidence"
    if form == "absolute":
        argument = str(outside)
    elif form == "dot-dot":
        argument = "sinsekvo/.runtime/demo/evidence/../../../../outside/item-001-explore-1.json"
    else:
        (evidence_dir / "item-001-explore-1.json").symlink_to(outside)
        argument = "sinsekvo/.runtime/demo/evidence/item-001-explore-1.json"
    before = runtime_snapshot(agent.repo)

    result = agent.transition(
        "001", "explore", "passed", revision=offered["stateRevision"], evidence=argument
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert result.json()["error"]["code"].startswith("evidence.")
    assert runtime_snapshot(agent.repo) == before


# Run IDs, lock IDs and digests


def _hostile_invocations(agent: SimulatedAgent, value: str) -> list[list[str]]:
    pid = str(agent.owner_pid)
    return [
        ["run", "next", "demo", "--run-id", value, "--json"],
        ["run", "heartbeat", "demo", "--run-id", value, "--run-token", value, "--json"],
        ["run", "pause", "demo", "--run-id", value, "--run-token", agent.token, "--json"],
        [
            "run",
            "transition",
            "demo",
            "001",
            "--run-id",
            value,
            "--run-token",
            value,
            "--expected-revision",
            "1",
            "--stage",
            "explore",
            "--outcome",
            "started",
            "--json",
        ],
        ["run", "recover", "demo", "--take-over-lock", value, "--json"],
        ["run", "recover", "demo", "--run-id", value, "--run-token", value, "--json"],
        ["run", "start", "demo", "--owner-pid", pid, "--take-over-lock", value, "--json"],
        ["run", "start", "demo", "--owner-pid", pid, "--acknowledge-provenance", value, "--json"],
        ["update", "--take-over-lock", value, "--json"],
        ["plan", "approve", "demo", "--digest", value, "--json"],
    ]


def _named_after(value: str, text: str) -> bool:
    return any(marker in value and marker in text for marker in HOSTILE_MARKERS)


def _created_names(root: Path) -> list[str]:
    return [
        path.as_posix()
        for path in root.rglob("*")
        if any(marker in path.name for marker in ("evil", "pwned"))
    ]


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_hostile_run_ids_lock_ids_and_digests_are_refused(
    agent: SimulatedAgent, guard: NetworkGuard, home_dir: Path, value: str
) -> None:
    # A refused lock attempt may touch the runtime directory's time, never a file's content.
    before = {"repository": content_snapshot(agent.repo), "home": content_snapshot(home_dir)}

    for arguments in _hostile_invocations(agent, value):
        result = agent.cli(*arguments)

        assert result.returncode != 0, arguments
        assert result.returncode in (2, 3, 4, 5, 6), (arguments, result.stderr)
    after = {"repository": content_snapshot(agent.repo), "home": content_snapshot(home_dir)}

    assert after == before
    assert _created_names(agent.repo.parent) == []
    observed = guard.observed()
    assert observed, "the guard observed nothing"
    opened = [entry["args"][0] for entry in observed if entry["event"] == "open"]
    assert not [path for path in opened if _named_after(value, path)]
    # The executable and the arguments of each program started; the environment holds
    # PYTEST_CURRENT_TEST, which names the value through the test's ID.
    started = [entry["args"][:2] for entry in observed if entry["event"] != "open"]
    assert not [args for args in started if _named_after(value, str(args))]
    assert guard.attempts() == []

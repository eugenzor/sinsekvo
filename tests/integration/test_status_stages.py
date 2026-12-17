"""The stage rows of ``status``: ``stages`` in the JSON form and ``Stages:`` in the text form."""

import os
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.agents import transcripts
from sinsekvo.agents.adapters.claude_code import ClaudeCodeAdapter
from sinsekvo.execution.plan_access import Workspace
from sinsekvo.reporting.stage_table import format_start
from sinsekvo.reporting.status import plan_status
from tests.fixtures.agent import TRANSCRIPT_MODEL, SimulatedAgent, configure, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items, stages_of
from tests.fixtures.reconciling import complete_through, plan_file
from tests.fixtures.snapshots import tree_snapshot

RATES = {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1}
STAGES = ["explore", "propose", "apply", "verify", "archive"]
MEMBERS = {
    "stage",
    "attempts",
    "models",
    "effort",
    "tokens",
    "tokensComplete",
    "costMicroUsd",
    "costComplete",
    "startedAt",
    "durationSeconds",
}


def _counted(repo: Path, fake: FakeOpenSpec, items: int = 3) -> SimulatedAgent:
    """A started plan whose workers name transcripts priced at :data:`RATES`."""
    configure(repo, pricing={TRANSCRIPT_MODEL: RATES})
    agent = prepare(repo, fake, chained_items(items))
    agent.transcripts = True
    return agent


def _status(repo: Path) -> dict[str, Any]:
    result = run_cli("status", "demo", "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    document: dict[str, Any] = result.json()
    return document


def _text(repo: Path) -> list[str]:
    result = run_cli("status", "demo", cwd=repo)
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


def _section(lines: list[str]) -> list[str]:
    start = lines.index("Stages:") + 1
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("  ")), len(lines))
    return lines[start:end]


def _item(document: dict[str, Any], item_id: str) -> dict[str, Any]:
    items = document["persisted"]["items"]
    return next(item for item in items if item["itemId"] == item_id)


# The JSON form


def test_completed_item_has_the_values_of_its_section(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _counted(initialized_repo, fake_openspec)
    complete_through(agent, "001")

    stages = _item(_status(initialized_repo), "001")["stages"]

    assert [entry["stage"] for entry in stages] == STAGES
    assert all(set(entry) == MEMBERS for entry in stages)
    explore = stages[0]
    # The models are the ones the transcript recorded, not the requested route.
    assert (explore["attempts"], explore["models"], explore["effort"]) == (
        1,
        [TRANSCRIPT_MODEL],
        "high",
    )
    assert (explore["tokens"], explore["tokensComplete"]) == (50_000, True)
    assert (explore["costMicroUsd"], explore["costComplete"]) == (192_500, True)
    section = stages_of(plan_file(initialized_repo).read_bytes(), "001")
    assert section is not None
    row = next(line for line in section.decode().splitlines() if line.startswith("| explore "))
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells == [
        "explore",
        TRANSCRIPT_MODEL,
        "high",
        "50k",
        "~$0.19",
        format_start(explore["startedAt"]),
        cells[6],
    ]


def test_item_with_an_open_attempt(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")

    stages = _item(_status(initialized_repo), "001")["stages"]

    assert [entry["stage"] for entry in stages] == ["explore", "propose", "apply"]
    apply = stages[2]
    assert (apply["attempts"], apply["tokens"], apply["durationSeconds"]) == (1, None, 0)
    assert (apply["tokensComplete"], apply["costMicroUsd"], apply["costComplete"]) == (
        False,
        None,
        False,
    )
    assert _item(_status(initialized_repo), "002")["stages"] == []


def test_final_verification(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _counted(initialized_repo, fake_openspec, items=1)
    assert agent.drive().next["disposition"] == "completed"

    final = _status(initialized_repo)["persisted"]["final"]

    assert [entry["stage"] for entry in final["stages"]] == ["verify"]
    assert final["stages"][0]["attempts"] == 1
    assert final["stages"][0]["tokens"] == 50_000
    # The final verification has no section of its own in plan.md.
    assert plan_file(initialized_repo).read_bytes().count(b"#### Stages") == 1


# The text form


def test_text_shows_the_stages_of_the_item_at_apply(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _counted(initialized_repo, fake_openspec)
    complete_through(agent, "002")
    agent.open("003", "apply")

    lines = _text(initialized_repo)

    section = _section(lines)
    assert [line.split()[:2] for line in section] == [
        ["003", "explore"],
        ["003", "propose"],
        ["003", "apply"],
    ]
    assert "50k" in section[0]
    assert "~$0.19" in section[0]
    assert section[2].split()[2:4] == ["opus", "medium"]
    # The section follows the item rows and the other sections keep their order before the
    # next action.
    stages_at = lines.index("Stages:")
    assert lines.index("Attempts:") > stages_at
    assert any(line.startswith("003 ") for line in lines[:stages_at])
    assert lines[-1].startswith("Next action: ")
    assert stages_at < len(lines) - 1


def test_text_has_no_section_before_any_attempt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec)

    assert "Stages:" not in _text(initialized_repo)


def test_text_lists_the_final_stage(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _counted(initialized_repo, fake_openspec, items=1)
    assert agent.drive().next["disposition"] == "completed"

    section = _section(_text(initialized_repo))

    assert [line.split()[:2] for line in section] == [["final", "verify"]]


# Read-only


def test_status_writes_nothing_and_opens_no_transcript(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = _counted(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.open("002", "apply")
    home = Path(os.environ["HOME"])
    before = tree_snapshot(initialized_repo)
    home_before = tree_snapshot(home)

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("status read a transcript")

    monkeypatch.setattr(transcripts, "locate", refuse)
    monkeypatch.setattr(transcripts, "read_transcript", refuse)
    monkeypatch.setattr(ClaudeCodeAdapter, "worker_usage", refuse)
    view = plan_status(Workspace.discover(initialized_repo), "demo")
    assert _item(view.to_json(), "001")["stages"][0]["tokens"] == 50_000
    assert "Stages:" in view.to_text()

    assert _status(initialized_repo)["persisted"]["items"][1]["stages"]
    assert "Stages:" in _text(initialized_repo)
    assert tree_snapshot(initialized_repo) == before
    assert tree_snapshot(home) == home_before

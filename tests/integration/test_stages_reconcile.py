"""``plan.stages_mismatch``: a completed item's ``Stages`` section that differs from its records."""

from collections.abc import Callable
from pathlib import Path

import pytest

from tests.fixtures.agent import TRANSCRIPT_MODEL, SimulatedAgent, configure, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import stages_of
from tests.fixtures.reconciling import complete_through, plan_file
from tests.fixtures.snapshots import tree_snapshot

MISMATCH = "plan.stages_mismatch"
RATES = {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1}


def _completed_first_item(repo: Path, fake: FakeOpenSpec, *, paused: bool = True) -> SimulatedAgent:
    configure(repo, pricing={TRANSCRIPT_MODEL: RATES})
    agent = prepare(repo, fake)
    agent.transcripts = True
    complete_through(agent, "001")
    if paused:
        assert agent.pause().returncode == 0
    return agent


def _section(repo: Path) -> bytes:
    section = stages_of(plan_file(repo).read_bytes(), "001")
    assert section is not None
    return section


def _edit_section(repo: Path, change: bytes) -> bytes:
    """Replace the section of item 001 with ``change``; return the plan as it was."""
    path = plan_file(repo)
    before = path.read_bytes()
    after = before.replace(_section(repo), change, 1)
    assert after != before
    path.write_bytes(after)
    return before


def _findings(repo: Path) -> list[tuple[str, str, str | None]]:
    """The findings of ``run reconcile`` and of ``status``, which must agree."""
    reconciled = run_cli("run", "reconcile", "demo", "--json", cwd=repo)
    status = run_cli("status", "demo", "--json", cwd=repo)
    assert (reconciled.returncode, status.returncode) == (0, 0), reconciled.stderr + status.stderr
    found = [(f["code"], f["action"], f["itemId"]) for f in reconciled.json()["findings"]]
    drift = [(f["code"], f["action"], f["itemId"]) for f in status.json()["drift"]]
    assert found == drift
    return found


def _edited_cell(section: bytes) -> bytes:
    return section.replace(b"| explore ", b"| Explore ", 1)


def _added_text(section: bytes) -> bytes:
    return section + b"\nA note written by hand.\n"


@pytest.mark.parametrize("change", [_edited_cell, _added_text], ids=["cell", "text"])
def test_edited_section_is_reported_and_nothing_is_written(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, change: Callable[[bytes], bytes]
) -> None:
    _completed_first_item(initialized_repo, fake_openspec)
    _edit_section(initialized_repo, change(_section(initialized_repo)))
    before = tree_snapshot(initialized_repo / "sinsekvo")

    assert _findings(initialized_repo) == [(MISMATCH, "repair", "001")]
    assert tree_snapshot(initialized_repo / "sinsekvo") == before


def test_unchanged_section_is_no_finding(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _completed_first_item(initialized_repo, fake_openspec)

    assert _findings(initialized_repo) == []


def test_removed_section_is_no_finding_and_is_not_written_again(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed_first_item(initialized_repo, fake_openspec)
    _edit_section(initialized_repo, b"")
    without = plan_file(initialized_repo).read_bytes()
    assert b"#### Stages" not in without

    assert _findings(initialized_repo) == []
    recovered = agent.cli("run", "recover", "demo", "--json")
    assert recovered.returncode == 0, recovered.stderr
    assert recovered.json()["repairs"] == []
    assert plan_file(initialized_repo).read_bytes() == without


def test_recover_restores_the_section(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _completed_first_item(initialized_repo, fake_openspec)
    approval = state_of(initialized_repo)["approval"]["digest"]
    original = _edit_section(initialized_repo, _added_text(_section(initialized_repo)))

    result = agent.cli("run", "recover", "demo", "--json")

    assert result.returncode == 0, result.stderr
    assert [(r["code"], r["itemId"]) for r in result.json()["repairs"]] == [(MISMATCH, "001")]
    assert plan_file(initialized_repo).read_bytes() == original
    validation = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo).json()
    assert validation["digest"]["value"] == approval
    assert _findings(initialized_repo) == []
    assert not lock_path(initialized_repo).exists()


def test_run_start_restores_the_section_and_starts(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed_first_item(initialized_repo, fake_openspec)
    original = _edit_section(initialized_repo, _edited_cell(_section(initialized_repo)))

    successor = agent.new_session()
    started = successor.start()

    assert started.returncode == 0, started.stderr
    assert plan_file(initialized_repo).read_bytes() == original
    offered = successor.next()
    assert (offered["disposition"], offered["itemId"]) == ("stage", "002")


def test_the_finding_does_not_stop_a_running_plan(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed_first_item(initialized_repo, fake_openspec, paused=False)
    _edit_section(initialized_repo, _edited_cell(_section(initialized_repo)))

    offered = agent.next()

    assert (offered["disposition"], offered["itemId"]) == ("stage", "002")


def test_changed_rates_are_no_mismatch(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    _completed_first_item(initialized_repo, fake_openspec)
    section = _section(initialized_repo)
    assert b"~$0.19" in section
    higher = {name: rate * 100 for name, rate in RATES.items()}
    configure(initialized_repo, sync=False, pricing={TRANSCRIPT_MODEL: higher})

    assert _findings(initialized_repo) == []
    assert _section(initialized_repo) == section

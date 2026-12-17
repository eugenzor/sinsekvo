"""Which digest version a plan is reported, compared and approved under.

A plan approved by an earlier release carries an approval of digest version 1.
It keeps matching in version 1 while it is unchanged; once an approved byte
changes it is reported in version 2, and its next approval is recorded so.
"""

import json
from pathlib import Path
from typing import Any

from tests.fixtures.agent import prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.runtime import approve_as_version_1

PLAN_DIR = Path("sinsekvo") / "plans" / "demo"


def _validate(repo: Path) -> dict[str, Any]:
    result = run_cli("plan", "validate", "demo", "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    digest: dict[str, Any] = result.json()["digest"]
    return digest


def _version_1(repo: Path) -> str:
    return approve_as_version_1(repo)


def _edit_plan(repo: Path) -> None:
    plan = repo / PLAN_DIR / "plan.md"
    data = plan.read_bytes()
    edited = data.replace(b"- Revision: 1\n", b"- Revision: 2\n", 1).replace(
        b"Deliver the demonstration.", b"Deliver the demonstration, revised.", 1
    )
    assert edited != data
    plan.write_bytes(edited)


def test_a_new_approval_is_recorded_under_version_2(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)

    approval = state_of(initialized_repo)["approval"]

    assert approval["digestVersion"] == 2
    assert _validate(initialized_repo) == {
        "algorithm": "sha256",
        "version": 2,
        "value": approval["digest"],
        "inputs": ["plan.md"],
    }


def test_an_unchanged_version_1_approval_keeps_matching(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    approved = _version_1(initialized_repo)

    digest = _validate(initialized_repo)
    status = run_cli("status", "demo", "--json", cwd=initialized_repo)

    assert (digest["version"], digest["value"]) == (1, approved)
    assert status.returncode == 0, status.stderr
    document = status.json()
    assert document["currentDigest"] == document["approvedDigest"] == approved
    assert document["status"] == "approved"
    assert document["drift"] == []


def test_a_run_continues_under_a_version_1_approval(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, in_process=False, start=False)
    approved = _version_1(initialized_repo)

    assert agent.start().returncode == 0
    step = agent.step()

    assert step.failed is None, step.failed
    state = state_of(initialized_repo)
    assert (state["approval"]["digest"], state["approval"]["digestVersion"]) == (approved, 1)


def test_an_edited_version_1_plan_is_reported_and_approved_under_version_2(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    _version_1(initialized_repo)
    _edit_plan(initialized_repo)

    digest = _validate(initialized_repo)
    approved = run_cli(
        "plan", "approve", "demo", "--digest", digest["value"], "--json", cwd=initialized_repo
    )

    assert digest["version"] == 2
    assert approved.returncode == 0, approved.stderr
    state = state_of(initialized_repo)
    assert (state["approval"]["digest"], state["approval"]["digestVersion"]) == (
        digest["value"],
        2,
    )
    assert [a["digestVersion"] for a in state["approvals"]] == [1, 2]


def _record_proposal(repo: Path) -> CliResult:
    result = run_cli("plan", "record", "demo", "--activity", "proposal", "--json", cwd=repo)
    assert result.returncode == 0, result.stderr
    return result


def test_metadata_records_the_version_used(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    approved = _version_1(initialized_repo)
    metadata = initialized_repo / PLAN_DIR / "metadata.json"

    _record_proposal(initialized_repo)
    first = json.loads(metadata.read_text())["proposalRevisions"][-1]
    _edit_plan(initialized_repo)
    _record_proposal(initialized_repo)
    second = json.loads(metadata.read_text())["proposalRevisions"][-1]

    assert (first["digest"], first["digestVersion"]) == (approved, 1)
    assert second["digestVersion"] == 2
    assert second["digest"] == _validate(initialized_repo)["value"]


def test_a_section_unchecked_by_hand_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    from tests.fixtures.plan_corpus import valid_plan

    plan = initialized_repo / PLAN_DIR
    plan.mkdir(parents=True, exist_ok=True)
    data = valid_plan("stages.md")
    (plan / "plan.md").write_bytes(data.replace(b"- [x] Complete", b"- [ ] Complete"))

    result = run_cli("plan", "validate", "demo", cwd=initialized_repo)

    assert result.returncode == 2
    assert "plan.item.stages_unchecked" in result.stdout + result.stderr

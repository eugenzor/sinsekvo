"""``sinsekvo run reconcile`` through the real command line."""

from pathlib import Path

from tests.fixtures.agent import prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.reconciling import complete_through, set_checkbox
from tests.fixtures.snapshots import tree_snapshot


def test_structured_report(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)

    result = run_cli("run", "reconcile", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    document = result.json()
    for member in (
        "schemaVersion",
        "planId",
        "status",
        "persistedStatus",
        "stateRevision",
        "approval",
        "items",
        "findings",
        "summary",
    ):
        assert member in document
    assert [(f["code"], f["action"], f["itemId"]) for f in document["findings"]] == [
        ("plan.checkbox_missing", "repair", "001")
    ]
    assert document["items"][0] == {
        "itemId": "001",
        "title": "Step 1",
        "status": "completed",
        "stage": "done",
        "checked": False,
        "changeId": "sv-demo-001-step",
        "changeActive": False,
        "archives": [document["items"][0]["archives"][0]],
        "classification": "completed",
    }
    assert document["summary"] == {
        "completedItems": 0,
        "totalItems": 3,
        "completion": "unconfirmed",
        "blocked": False,
        "repairable": True,
    }


def test_text_report(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    set_checkbox(initialized_repo, "001", checked=False)
    set_checkbox(initialized_repo, "002", checked=True)

    result = run_cli("run", "reconcile", "demo", cwd=initialized_repo)

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].startswith("Plan demo: running (state revision ")
    assert lines[1].startswith("[plan.checkbox_missing] repair item 001: ")
    assert lines[2].startswith("[plan.checkbox_without_completion] resolve item 002: ")
    assert len(lines) == 3


def test_read_only_during_a_run(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    before = tree_snapshot(initialized_repo)

    text = run_cli("run", "reconcile", "demo", cwd=initialized_repo)
    structured = run_cli("run", "reconcile", "demo", "--json", cwd=initialized_repo)

    assert (text.returncode, structured.returncode) == (0, 0)
    assert "No drift found." in text.stdout
    assert structured.json()["status"] == "running"
    assert tree_snapshot(initialized_repo) == before


def test_unknown_plan(initialized_repo: Path) -> None:
    result = run_cli("run", "reconcile", "nothing", "--json", cwd=initialized_repo)

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.not_found"

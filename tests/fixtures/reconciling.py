"""Reconciling a plan in a test repository, and the perturbations recovery must handle."""

import shutil
from pathlib import Path

from sinsekvo.execution.plan_access import Workspace
from sinsekvo.reconcile.engine import Depth, Report, reconcile
from sinsekvo.reconcile.observe import observe
from tests.fixtures.agent import SimulatedAgent
from tests.fixtures.plans import stages_of

PLAN = "demo"


def reconciled(repo: Path, depth: Depth = "full", plan_id: str = PLAN) -> Report:
    return reconcile(observe(Workspace.discover(repo), plan_id), depth)


def codes(report: Report, item_id: str | None = None) -> list[str]:
    return [f.code for f in report.findings if item_id is None or f.item_id == item_id]


def plan_file(repo: Path, plan_id: str = PLAN) -> Path:
    return repo / "sinsekvo" / "plans" / plan_id / "plan.md"


def set_checkbox(repo: Path, item_id: str, *, checked: bool, plan_id: str = PLAN) -> None:
    """Edit the item's box by hand, as a human would.

    Unchecking an item also removes its ``Stages`` section, so that the plan
    stays valid: a section in an unchecked item is ``plan.item.stages_unchecked``
    (``tests/integration/test_digest_versions.py``).
    """
    path = plan_file(repo, plan_id)
    if not checked:
        data = path.read_bytes()
        section = stages_of(data, item_id, plan_id)
        if section is not None:
            path.write_bytes(data.replace(section, b"", 1))
    lines = path.read_bytes().split(b"\n")
    heading = f"### {item_id} ".encode()
    start = next(index for index, line in enumerate(lines) if line.startswith(heading))
    box = next(index for index in range(start, len(lines)) if lines[index].startswith(b"- ["))
    lines[box] = b"- [x] Complete" if checked else b"- [ ] Complete"
    path.write_bytes(b"\n".join(lines))


def change_dir(repo: Path, change_id: str) -> Path:
    return repo / "openspec" / "changes" / change_id


def archive_dirs(repo: Path, change_id: str) -> list[Path]:
    archive = repo / "openspec" / "changes" / "archive"
    return sorted(path for path in archive.iterdir() if path.name.endswith(f"-{change_id}"))


def copy_archive(repo: Path, change_id: str, name: str) -> Path:
    """A second archive directory of a change, copied from its only archive."""
    source = archive_dirs(repo, change_id)[0]
    target = source.parent / name
    shutil.copytree(source, target)
    return target


def complete_through(agent: SimulatedAgent, item_id: str) -> None:
    """Drive until every item up to ``item_id`` is completed and its successor is offered."""
    for _ in range(100):
        offered = agent.next()
        state_items = offered.get("itemId")
        if offered["disposition"] != "stage":
            return
        if state_items is not None and state_items > item_id:
            return
        if offered["target"] == "final":
            return
        step = agent.perform(offered)
        assert step.failed is None, step.failed
    raise AssertionError("not completed within 100 stages")


def interrupt_after(agent: SimulatedAgent, item_id: str, stage: str) -> None:
    """Drive until the worker of ``stage`` of ``item_id`` worked and the session ended."""
    offered = agent.advance_to(item_id, stage)
    attempt = offered["attempt"]
    agent.script[(item_id, stage, attempt)] = "interrupt-after"
    step = agent.perform(offered)
    assert step.interrupted, step

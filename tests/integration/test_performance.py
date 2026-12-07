"""Read-only views of a 300-item plan finish within two seconds, process start included."""

import time
from pathlib import Path

import pytest

from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.large_plans import build_large_plan

ITEMS = 300
LIMIT_SECONDS = 2.0
RUNS = 3


def _best_of_three(repo: Path, *args: str) -> tuple[float, CliResult]:
    """The shortest wall-clock time of three runs of the command, and the last result."""
    best = float("inf")
    result: CliResult | None = None
    for _ in range(RUNS):
        began = time.perf_counter()
        result = run_cli(*args, cwd=repo)
        best = min(best, time.perf_counter() - began)
        assert result.returncode == 0, (args, result.stderr)
    assert result is not None
    return best, result


@pytest.mark.performance
@pytest.mark.parametrize("completed", [0, ITEMS], ids=["not-started", "all-completed"])
def test_views_of_a_300_item_plan_finish_within_two_seconds(
    initialized_repo: Path, completed: int
) -> None:
    build_large_plan(initialized_repo, ITEMS, completed)
    accepted = completed == ITEMS
    times: dict[str, float] = {}

    times["status"], text = _best_of_three(initialized_repo, "status", "demo")
    times["status --json"], status = _best_of_three(initialized_repo, "status", "demo", "--json")
    times["list"], listing = _best_of_three(initialized_repo, "list")
    times["list --json"], plans = _best_of_three(initialized_repo, "list", "--json")
    times["run reconcile --json"], reconciled = _best_of_three(
        initialized_repo, "run", "reconcile", "demo", "--json"
    )

    print(
        f"\n{completed}/{ITEMS} completed: " + ", ".join(f"{k} {v:.2f} s" for k, v in times.items())
    )
    slow = {command: seconds for command, seconds in times.items() if seconds >= LIMIT_SECONDS}
    assert not slow, f"over {LIMIT_SECONDS} s: {slow}"
    assert f"Progress: {completed}/{ITEMS} items archived" in text.stdout
    document = status.json()
    assert (
        document["progress"]["completedItems"],
        document["progress"]["totalItems"],
    ) == (completed, ITEMS)
    assert document["drift"] == []
    assert document["status"] == ("completed" if accepted else "approved")
    (plan,) = plans.json()["plans"]
    assert (plan["completedItems"], plan["totalItems"]) == (completed, ITEMS)
    assert ("✓ Complete" in listing.stdout) == accepted
    if not accepted:
        assert f"{completed}/{ITEMS}" in listing.stdout
    report = reconciled.json()
    assert report["findings"] == []
    assert (report["summary"]["completedItems"], report["summary"]["totalItems"]) == (
        completed,
        ITEMS,
    )

"""An intent record left by an interrupted command is adopted when it is the same operation."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.errors import BlockedError
from sinsekvo.persistence.intents import stage_intent_name, write_intent
from tests.fixtures.runtime import DIGEST, MOMENT, runtime_paths

NAME = stage_intent_name("001", "propose", 1)
ARGUMENTS: dict[str, Any] = {
    "operation": "create-change",
    "plan_digest": DIGEST,
    "item_id": "001",
    "change_id": "sv-demo-001-step",
    "stage": "propose",
    "attempt": 1,
    "run_id": "run-1",
    "at": MOMENT,
    "pre_operation": {"changeActive": False, "archives": []},
}


def test_identical_record_is_adopted_without_a_write(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    relative = write_intent(paths, NAME, **ARGUMENTS)
    path = tmp_path / relative
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    again = write_intent(paths, NAME, **ARGUMENTS)

    assert again == relative
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_run_and_time_are_not_compared(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    relative = write_intent(paths, NAME, **ARGUMENTS)
    before = (tmp_path / relative).read_bytes()

    again = write_intent(
        paths, NAME, **{**ARGUMENTS, "run_id": "run-2", "at": MOMENT + timedelta(hours=1)}
    )

    assert again == relative
    assert (tmp_path / relative).read_bytes() == before


def test_member_order_of_the_evidence_does_not_matter(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    write_intent(paths, NAME, **ARGUMENTS)

    write_intent(
        paths, NAME, **{**ARGUMENTS, "pre_operation": {"archives": [], "changeActive": False}}
    )


@pytest.mark.parametrize(
    "change",
    [
        {"pre_operation": {"changeActive": False, "archives": ["2026-12-01-sv-demo-001-step"]}},
        {"plan_digest": "sha256:" + "b" * 64},
        {"attempt": 2},
        {"stage": "apply"},
        {"change_id": "sv-demo-001-other"},
        {"operation": "implement-change"},
    ],
)
def test_different_record_still_fails(tmp_path: Path, change: dict[str, Any]) -> None:
    paths = runtime_paths(tmp_path)
    relative = write_intent(paths, NAME, **ARGUMENTS)
    before = (tmp_path / relative).read_bytes()

    with pytest.raises(BlockedError) as caught:
        write_intent(paths, NAME, **{**ARGUMENTS, **change})

    assert caught.value.code == "intent.exists"
    assert (tmp_path / relative).read_bytes() == before


def test_unreadable_record_is_not_adopted(tmp_path: Path) -> None:
    paths = runtime_paths(tmp_path)
    (paths.intents_dir / NAME).write_bytes(b"{broken")

    with pytest.raises(BlockedError) as caught:
        write_intent(paths, NAME, **ARGUMENTS)

    assert caught.value.code == "intent.exists"
    assert (paths.intents_dir / NAME).read_bytes() == b"{broken"

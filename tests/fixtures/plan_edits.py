"""Edits of approved plan content other than a completion marker (AC-06, AC-47).

Each edit changes one place of a plan rendered from ``chained_items`` with at
least two items: a prompt, an item title, the goal, a plan criterion or an
item criterion. Every one of them changes the approval digest.
"""

from pathlib import Path

# name -> (the text the edited place follows, the old bytes, the new bytes)
APPROVED_CONTENT_EDITS: dict[str, tuple[bytes, bytes, bytes]] = {
    "prompt": (b"### 002 ", b"Implement step 2.\n", b"Implement step two.\n"),
    "title": (
        b"",
        "### 002 \N{EM DASH} Step 2\n".encode(),
        "### 002 \N{EM DASH} Second\n".encode(),
    ),
    "goal": (b"## Goal\n", b"Deliver the demonstration.\n", b"Deliver the whole demonstration.\n"),
    "plan-criterion": (
        b"## Acceptance criteria\n",
        b"- The demonstration works.\n",
        b"- The demonstration works well.\n",
    ),
    "item-criterion": (b"### 002 ", b"- The item is done.\n", b"- The item is finished.\n"),
}


def edit_approved_content(plan: Path, edit: str) -> None:
    """Apply the edit named ``edit`` to ``plan``, changing nothing else."""
    anchor, old, new = APPROVED_CONTENT_EDITS[edit]
    data = plan.read_bytes()
    position = data.index(old, data.index(anchor))
    plan.write_bytes(data[:position] + new + data[position + len(old) :])

"""The commits of a plan's progress: whether a plan is committed, and with which message.

The command line only announces a commit. The answer of the command that
completed an item, the plan or the plan archive names the message, and the
agent that drives the workflow stages the worktree and commits it. Nothing
here starts a program, and nothing about a commit is recorded in the state or
the events.

A message is one line that is safe inside a quoted command argument: of an
item's title only letters, digits, spaces and a few punctuation characters are
kept. Plan IDs and change IDs are validated slugs and pass unchanged.
"""

from typing import Any, Final

from sinsekvo.config import SinsekvoConfig
from sinsekvo.persistence.state import PlanState

TITLE_LIMIT: Final = 60
# Besides letters, digits and the space. None of them means anything to a shell inside
# double or single quotes; the apostrophe and the quotation mark are left out on purpose.
TITLE_PUNCTUATION: Final = frozenset("-_.,:/()+")


def plan_is_committed(config: SinsekvoConfig, state: PlanState | None) -> bool:
    """Whether the progress of the plan is committed.

    Only with ``execution.auto_commit`` and a recorded clean baseline: staging
    the whole worktree is right only when everything uncommitted is the plan's
    own work.
    """
    if not config.execution.auto_commit or state is None or state.baseline is None:
        return False
    return state.baseline.clean


def safe_title(title: str) -> str:
    """The title reduced to the allowed characters, single spaces and the length limit."""
    kept = "".join(
        character if character.isalnum() or character in TITLE_PUNCTUATION else " "
        for character in title
    )
    return " ".join(kept.split())[:TITLE_LIMIT].rstrip()


def item_message(title: str, change_id: str) -> str:
    """``<title> (<change-id>)``; the change ID alone when nothing of the title is left."""
    reduced = safe_title(title)
    return f"{reduced} ({change_id})" if reduced else change_id


def final_message(plan_id: str) -> str:
    return f"Final report ({plan_id})"


def archive_message(plan_id: str) -> str:
    return f"Archive plan {plan_id}"


def announcement(message: str | None) -> dict[str, Any] | None:
    """The ``commit`` member of an answer: the message to commit with, or ``None``."""
    return None if message is None else {"message": message}

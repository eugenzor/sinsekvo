"""The commits of a plan's progress: whether a plan is committed, and with which message.

The command line only announces a commit. The answer of the command that
completed an item, the plan or the plan archive names the message, and the
agent that drives the workflow stages the worktree and commits it. ``run
start`` names a commit too, when the only uncommitted files are Sinsekvo's
own: its configuration, its manifest, the managed assets and the plan's
directory. Nothing
here starts a program, and nothing about a commit is recorded in the state or
the events.

A message is one line that is safe inside a quoted command argument: of an
item's title only letters, digits, spaces and a few punctuation characters are
kept. Plan IDs and change IDs are validated slugs and pass unchanged.
"""

from collections.abc import Iterable, Sequence
from typing import Any, Final

from sinsekvo.config import SinsekvoConfig
from sinsekvo.core.paths import CONFIG_FILENAME, SINSEKVO_DIRECTORY
from sinsekvo.execution.worktree import StatusEntry
from sinsekvo.persistence.state import PlanState

TITLE_LIMIT: Final = 60
# Besides letters, digits and the space. None of them means anything to a shell inside
# double or single quotes; the apostrophe and the quotation mark are left out on purpose.
TITLE_PUNCTUATION: Final = frozenset("-_.,:/()+")
CONFIGURATION_MESSAGE: Final = "Update Sinsekvo configuration"
_OWN_FILES: Final = frozenset(
    {f"{SINSEKVO_DIRECTORY}/{CONFIG_FILENAME}", f"{SINSEKVO_DIRECTORY}/.installation.json"}
)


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


def plan_revision_message(plan_id: str, revision: int) -> str:
    return f"Plan {plan_id} revision {revision}"


def _paths(entries: Sequence[StatusEntry]) -> list[str]:
    """Every path an entry touches: a rename also touches its source."""
    return [path for entry in entries for path in (entry.path, entry.original) if path]


def own_files_message(
    entries: Sequence[StatusEntry], plan_id: str, revision: int, managed: Iterable[str]
) -> str | None:
    """The message of a commit of Sinsekvo's own files, or ``None``.

    ``None`` when nothing is uncommitted or anything uncommitted is not
    Sinsekvo's own. ``Plan <plan-id> revision <n>`` when every path lies in
    the plan's directory, ``Update Sinsekvo configuration`` otherwise.
    """
    paths = _paths(entries)
    if not paths:
        return None
    plan_prefix = f"{SINSEKVO_DIRECTORY}/plans/{plan_id}/"
    in_plan = [path.startswith(plan_prefix) for path in paths]
    own = _OWN_FILES | frozenset(managed)
    if not all(inside or path in own for path, inside in zip(paths, in_plan, strict=True)):
        return None
    return plan_revision_message(plan_id, revision) if all(in_plan) else CONFIGURATION_MESSAGE


def announcement(message: str | None) -> dict[str, Any] | None:
    """The ``commit`` member of an answer: the message to commit with, or ``None``."""
    return None if message is None else {"message": message}

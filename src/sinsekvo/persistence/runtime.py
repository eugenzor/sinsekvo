"""The paths of the runtime store, derived only from validated identifiers."""

from dataclasses import dataclass
from pathlib import Path

from sinsekvo.core.identifiers import validate_item_id, validate_plan_id
from sinsekvo.core.paths import ProjectLayout, resolve_within
from sinsekvo.errors import IncompatibleEnvironmentError

STATE_FILE = "state.json"
EVENTS_FILE = "events.jsonl"
EVIDENCE_DIRECTORY = "evidence"
INTENTS_DIRECTORY = "intents"
MUTEX_FILE = "state.mutex"
LOCK_FILE = "repository.lock"
FINAL_TARGET = "final"

NOT_INITIALIZED = "project.not_initialized"


def repository_lock_path(layout: ProjectLayout) -> Path:
    """``sinsekvo/.runtime/repository.lock``: one lock for the whole repository."""
    return layout.runtime_dir / LOCK_FILE


def require_runtime_directory(layout: ProjectLayout) -> Path:
    """The runtime directory, which must exist; it is never created here."""
    directory = layout.runtime_dir
    if not directory.is_dir():
        raise IncompatibleEnvironmentError(
            f"{layout.relative(directory)}/ does not exist; Sinsekvo is not initialized here",
            code=NOT_INITIALIZED,
            remediation="run `sinsekvo init` in the repository root",
        )
    return directory


@dataclass(frozen=True)
class RuntimePaths:
    """The runtime store ``sinsekvo/.runtime/<plan-id>/`` of one plan."""

    layout: ProjectLayout
    plan_id: str
    directory: Path

    @classmethod
    def for_plan(cls, layout: ProjectLayout, plan_id: str) -> "RuntimePaths":
        """Validate ``plan_id`` before any path is derived from it."""
        validate_plan_id(plan_id)
        relative = layout.relative(layout.runtime_dir / plan_id)
        return cls(layout, plan_id, resolve_within(layout.root, relative))

    @property
    def state(self) -> Path:
        return self.directory / STATE_FILE

    @property
    def events(self) -> Path:
        return self.directory / EVENTS_FILE

    @property
    def evidence_dir(self) -> Path:
        return self.directory / EVIDENCE_DIRECTORY

    @property
    def intents_dir(self) -> Path:
        return self.directory / INTENTS_DIRECTORY

    @property
    def mutex(self) -> Path:
        return self.directory / MUTEX_FILE

    @property
    def lock(self) -> Path:
        return repository_lock_path(self.layout)

    def relative(self, path: Path) -> str:
        """``path`` relative to the repository root, with forward slashes."""
        return self.layout.relative(path)

    def has_records(self) -> bool:
        """Whether the plan's directory holds an event, an evidence file or an intent record.

        Empty directories are no record; a directory that cannot be read counts as one.
        """
        try:
            if self.events.is_file() and self.events.stat().st_size > 0:
                return True
            return any(
                directory.is_dir() and any(directory.iterdir())
                for directory in (self.evidence_dir, self.intents_dir)
            )
        except OSError:
            return True

    def evidence_path(self, item_id: str | None, stage: str, attempt: int) -> Path:
        """The suggested evidence file of an attempt; ``None`` stands for the final stage."""
        return self.evidence_dir / f"{target_prefix(item_id)}-{stage}-{attempt}.json"


def target_prefix(item_id: str | None) -> str:
    """``item-<id>`` for an item and ``final`` for the final stage.

    Item files carry a prefix because ``final`` is itself a valid item ID;
    without it the files of such an item and of the final stage would share
    names.
    """
    if item_id is None:
        return FINAL_TARGET
    return f"item-{validate_item_id(item_id)}"

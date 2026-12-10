"""The headless Claude Code sessions of the procedure, and the interruption.

Every session runs with the permission mode that denies whatever is not
allowed without asking, with its allow-list given on the command line, and
without the user's settings: an allow rule of the user's own configuration
would otherwise widen the list. Nothing is written to a settings file.
"""

import hashlib
import json
import os
import signal
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from tests.smoke.workspace import Workspace

PLAN_ID: Final = "lending"
INITIATIVE: Final = (
    "Members can borrow and return books. A loan has a due date, and the library can tell "
    "which loans are overdue on a given day. A plain-text report lists the current loans and "
    "marks the overdue ones. Plan it as exactly three items."
)

PERMISSION_MODE: Final = "dontAsk"
SETTING_SOURCES: Final = "project,local"
DEFAULT_MODEL: Final = "fable"
POLL_SECONDS: Final = 1.0
SETTLE_SECONDS: Final = 8.0
WORK_WAIT_SECONDS: Final = 600.0

# The owner lookup of the apply skill. The host matches a command that contains a shell
# variable only against a rule that states the whole command, never against a prefix rule.
OWNER_LOOKUP: Final = 'ps -o pid=,comm= -p "$PPID"'
OWNER_LOOKUP_RULE: Final = f"Bash({OWNER_LOOKUP})"

READ_ONLY_GIT: Final = (
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(git show:*)",
    "Bash(git ls-files:*)",
)
# The two commands with which the apply and the archive skill commit a plan's progress.
COMMIT_TOOLS: Final = ("Bash(git add:*)", "Bash(git commit:*)")
PLAN_DOCUMENTS: Final = (f"Edit(sinsekvo/plans/{PLAN_ID}/**)",)
APPLY_TOOLS: Final = (
    # The orchestrator: the Sinsekvo commands of the apply skill, the session's process ID
    # for the run's owner, its own two writes, and (last in this list) the commits.
    "Bash(sinsekvo doctor:*)",
    "Bash(sinsekvo list:*)",
    "Bash(sinsekvo status:*)",
    "Bash(sinsekvo plan validate:*)",
    "Bash(sinsekvo plan approve:*)",
    "Bash(sinsekvo run start:*)",
    "Bash(sinsekvo run next:*)",
    "Bash(sinsekvo run context:*)",
    "Bash(sinsekvo run transition:*)",
    "Bash(sinsekvo run heartbeat:*)",
    "Bash(sinsekvo run pause:*)",
    "Bash(sinsekvo run release:*)",
    OWNER_LOOKUP_RULE,
    f"Edit(sinsekvo/.runtime/{PLAN_ID}/evidence/**)",
    f"Edit(sinsekvo/plans/{PLAN_ID}/report.md)",
    # The workers: the OpenSpec skills (which grant themselves OpenSpec's command line and
    # therefore need a rule), OpenSpec, the application and its tests, the specification merge.
    "Skill(openspec-explore)",
    "Skill(openspec-propose)",
    "Skill(openspec-apply-change)",
    "Skill(openspec-archive-change)",
    "Skill(openspec-sync-specs)",
    "Bash(openspec:*)",
    "Bash(python -m pytest:*)",
    "Bash(pytest:*)",
    "Bash(mkdir:*)",
    "Edit(shelf/**)",
    "Edit(tests/**)",
    "Edit(README.md)",
    "Edit(openspec/changes/**)",
    "Edit(openspec/specs/**)",
    # The move of the upstream archive workflow, inside OpenSpec's change directory.
    "Bash(mv *openspec/changes/*)",
    *READ_ONLY_GIT,
    *COMMIT_TOOLS,
)


@dataclass(frozen=True)
class Phase:
    """One headless session: its prompt and what it is allowed to do."""

    name: str
    prompt: str
    allowed_tools: tuple[str, ...]
    budget_usd: float
    timeout_seconds: float


PHASES: Final[Mapping[str, Phase]] = {
    phase.name: phase
    for phase in (
        Phase(
            "explore",
            f"/sinsekvo:explore {PLAN_ID} {INITIATIVE}",
            (
                *PLAN_DOCUMENTS,
                "Bash(sinsekvo list:*)",
                "Bash(sinsekvo plan record:*)",
                "Bash(openspec list:*)",
                *READ_ONLY_GIT,
            ),
            20,
            1800,
        ),
        Phase(
            "propose",
            f"/sinsekvo:propose {PLAN_ID}",
            (
                *PLAN_DOCUMENTS,
                "Bash(sinsekvo list:*)",
                "Bash(sinsekvo status:*)",
                "Bash(sinsekvo plan validate:*)",
                "Bash(sinsekvo plan record:*)",
                "Bash(openspec list:*)",
                *READ_ONLY_GIT,
            ),
            20,
            1800,
        ),
        Phase("apply-interrupted", f"/sinsekvo:apply {PLAN_ID}", APPLY_TOOLS, 150, 4 * 3600),
        Phase(
            "status-interrupted",
            f"/sinsekvo:status {PLAN_ID}",
            ("Bash(sinsekvo list:*)", "Bash(sinsekvo status:*)"),
            10,
            900,
        ),
        Phase("apply", f"/sinsekvo:apply {PLAN_ID}", APPLY_TOOLS, 200, 5 * 3600),
        Phase(
            "status-completed",
            f"/sinsekvo:status {PLAN_ID}",
            ("Bash(sinsekvo list:*)", "Bash(sinsekvo status:*)"),
            10,
            900,
        ),
        Phase(
            "archive",
            f"/sinsekvo:archive {PLAN_ID}",
            (
                "Bash(sinsekvo list:*)",
                "Bash(sinsekvo status:*)",
                "Bash(sinsekvo archive:*)",
                # The archive skill notes the worktree, commits the move and reads the message.
                "Bash(git status:*)",
                "Bash(git log:*)",
                *COMMIT_TOOLS,
            ),
            10,
            900,
        ),
    )
}


def phase_command(phase: Phase, model: str = DEFAULT_MODEL) -> list[str]:
    """The exact ``claude`` command line of a phase."""
    return [
        "claude",
        "-p",
        phase.prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        model,
        "--permission-mode",
        PERMISSION_MODE,
        "--setting-sources",
        SETTING_SOURCES,
        "--allowedTools",
        *phase.allowed_tools,
        "--max-budget-usd",
        f"{phase.budget_usd:g}",
    ]


@dataclass(frozen=True)
class PhaseRun:
    """How a session ended."""

    name: str
    command: list[str]
    exit_code: int
    interrupted: bool
    started_at: str
    ended_at: str
    stream: str
    partial_work: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, document: Mapping[str, Any]) -> "PhaseRun":
        return cls(**document)


def interruption_due(state: Mapping[str, Any] | None) -> bool:
    """Whether the first apply session is to be killed now.

    True exactly when item 001 is recorded as completed and item 002 has an
    open attempt of its ``apply`` stage: the hardest point to continue from,
    with an owned change, a held lock and, once the worker has begun,
    uncommitted partial work.
    """
    if not state:
        return False
    items = state.get("items") or {}
    first, second = items.get("001"), items.get("002")
    if not first or not second or first.get("status") != "completed":
        return False
    return any(
        attempt.get("stage") == "apply" and attempt.get("result") == "open"
        for attempt in second.get("attempts", ())
    )


def read_state(repo: Path, plan_id: str = PLAN_ID) -> dict[str, Any] | None:
    """The plan's state document, or ``None`` while it does not exist or is being replaced."""
    try:
        document = json.loads(
            (repo / "sinsekvo" / ".runtime" / plan_id / "state.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def observe_changes(repo: Path) -> dict[str, list[str]]:
    """The active and the archived OpenSpec changes, by their directory names."""
    changes = repo / "openspec" / "changes"
    archive = changes / "archive"
    active = sorted(
        entry.name for entry in changes.iterdir() if entry.is_dir() and entry.name != "archive"
    )
    archived = sorted(entry.name for entry in archive.iterdir() if entry.is_dir())
    return {"active": active, "archived": archived}


def changed_sources(repo: Path) -> list[str]:
    """The uncommitted files outside ``sinsekvo/`` and ``openspec/``, from a read-only Git query."""
    completed = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    paths = [line[3:].strip().strip('"') for line in completed.stdout.splitlines() if line.strip()]
    return sorted(path for path in paths if not path.startswith(("sinsekvo/", "openspec/")))


def worktree_digests(repo: Path) -> dict[str, str]:
    """The uncommitted files outside ``sinsekvo/``, each with the digest of its content.

    Two snapshots differ as soon as a worker creates or edits a source file or
    a file of an OpenSpec change, for example when it marks a task.
    """
    completed = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repo,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    digests = {}
    for line in completed.stdout.splitlines():
        path = line[3:].strip().strip('"')
        if not path or path.startswith("sinsekvo/"):
            continue
        file = repo / path
        digests[path] = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else ""
    return digests


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_phase(
    workspace: Workspace,
    phase: Phase,
    env: Mapping[str, str],
    *,
    model: str = DEFAULT_MODEL,
    interrupt_when: Callable[[Mapping[str, Any] | None], bool] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> PhaseRun:
    """Run one session in the repository, capture its stream, and observe OpenSpec meanwhile.

    With ``interrupt_when``, the session is killed in the middle of the stage
    the predicate describes: once the predicate holds for the plan's state,
    the harness waits until the worktree shows that the stage's worker has
    begun to change files (or ``WORK_WAIT_SECONDS`` have passed), lets it go on
    for a few seconds, and kills the session's whole process group.
    """
    workspace.streams.mkdir(parents=True, exist_ok=True)
    _forget_observations(workspace, phase.name)
    stream = workspace.streams / f"{phase.name}.jsonl"
    command = phase_command(phase, model)
    started = _now()
    deadline = time.monotonic() + phase.timeout_seconds
    interrupted = False
    partial_work = False
    baseline: dict[str, str] | None = None
    waiting_since = 0.0
    with (
        stream.open("wb") as output,
        (workspace.streams / f"{phase.name}.stderr").open("wb") as errors,
    ):
        process = subprocess.Popen(
            command,
            cwd=workspace.repo,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=errors,
            start_new_session=True,
        )
        last: dict[str, list[str]] | None = None
        while process.poll() is None:
            sleep(POLL_SECONDS)
            last = _record_observation(workspace, phase.name, last)
            if time.monotonic() > deadline:
                _kill_group(process)
            elif baseline is None:
                if interrupt_when is not None and interrupt_when(read_state(workspace.repo)):
                    baseline = worktree_digests(workspace.repo)
                    waiting_since = time.monotonic()
            else:
                partial_work = worktree_digests(workspace.repo) != baseline
                if partial_work or time.monotonic() - waiting_since > WORK_WAIT_SECONDS:
                    sleep(SETTLE_SECONDS)
                    interrupted = True
                    _kill_group(process)
        _record_observation(workspace, phase.name, last)
    return PhaseRun(
        phase.name,
        command,
        process.returncode,
        interrupted,
        started,
        _now(),
        stream.name,
        partial_work,
    )


def _kill_group(process: "subprocess.Popen[bytes]") -> None:
    """End the session abruptly: the host, its subagents and their tool shells."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    process.wait(timeout=60)


def _record_observation(
    workspace: Workspace, phase: str, last: dict[str, list[str]] | None
) -> dict[str, list[str]]:
    """Append what OpenSpec's directories hold now, when it differs from the last record."""
    current = observe_changes(workspace.repo)
    if current != last:
        line = json.dumps(
            {"at": _now(), "phase": phase, **current, "changed": changed_sources(workspace.repo)}
        )
        with workspace.observations.open("a", encoding="utf-8") as log:
            log.write(line + "\n")
    return current


def _forget_observations(workspace: Workspace, phase: str) -> None:
    """Drop what an earlier run of the same phase observed; a repeated phase starts over."""
    kept = [entry for entry in read_observations(workspace) if entry["phase"] != phase]
    if workspace.observations.exists():
        workspace.observations.write_text(
            "".join(json.dumps(entry) + "\n" for entry in kept), encoding="utf-8"
        )


def read_observations(workspace: Workspace) -> list[dict[str, Any]]:
    if not workspace.observations.exists():
        return []
    return [
        json.loads(line)
        for line in workspace.observations.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def allow_list(names: Sequence[str] = tuple(PHASES)) -> dict[str, tuple[str, ...]]:
    """The allow-list of every phase, as the documentation states it."""
    return {name: PHASES[name].allowed_tools for name in names}

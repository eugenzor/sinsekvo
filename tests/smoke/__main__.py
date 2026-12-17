"""``python -m tests.smoke``: run the end-to-end session, or write its record.

    python -m tests.smoke run --workdir <dir> [--from <step>] [--to <step>] [--model <model>]
    python -m tests.smoke record --workdir <dir> --out <dir> [--defects <file>]

``run`` performs the steps in order and stops at the first failed check;
``--from`` continues an existing work directory at a later step and ``--to``
stops after one. ``record``
derives the sanitized record of a finished session.
"""

import argparse
import getpass
import hashlib
import json
import os
import shutil
import socket
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from tests.smoke import app, checks, phases, record, workspace
from tests.smoke.checks import CheckResult
from tests.smoke.phases import PHASES, PLAN_ID, PhaseRun
from tests.smoke.stream import StreamSummary, read_stream
from tests.smoke.workspace import REPOSITORY, HarnessError, Workspace

STEPS: Final = (
    "setup",
    "explore",
    "propose",
    "apply-interrupted",
    "status-interrupted",
    "apply",
    "status-completed",
    "archive",
    "final",
)
SETTINGS_FILES: Final = ("settings.json", "settings.local.json")
ABSENT: Final = "absent"


@dataclass
class Session:
    """A work directory, the environment of its sessions and what was recorded so far."""

    workspace: Workspace
    model: str
    env: dict[str, str]
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def repo(self) -> Path:
        return self.workspace.repo

    def load(self) -> None:
        if self.workspace.session_file.exists():
            self.data = json.loads(self.workspace.session_file.read_text(encoding="utf-8"))

    def save(self) -> None:
        self.workspace.session_file.write_text(
            json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    def sinsekvo(self, *arguments: str) -> str:
        return workspace.run(["sinsekvo", *arguments], cwd=self.repo, env=self.env).stdout

    def sinsekvo_json(self, *arguments: str) -> dict[str, Any]:
        document = json.loads(self.sinsekvo(*arguments, "--json"))
        assert isinstance(document, dict)
        return document

    def run_phase(self, name: str, *, interrupt: bool = False) -> tuple[PhaseRun, StreamSummary]:
        run = phases.run_phase(
            self.workspace,
            PHASES[name],
            self.env,
            model=self.model,
            interrupt_when=phases.interruption_due if interrupt else None,
        )
        self.data.setdefault("phases", {})[name] = run.to_json()
        self.save()
        return run, self.summary(name)

    def summary(self, name: str) -> StreamSummary:
        return read_stream(self.workspace.streams / f"{name}.jsonl")


# What the repository holds


def digest(path: Path) -> str:
    if path.is_symlink():
        return f"link:{path.readlink()}"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digests(root: Path, *, skip: Sequence[str] = (".git",)) -> dict[str, str]:
    """Every file below ``root`` mapped to the digest of its content, without ``skip``."""
    found: dict[str, str] = {}
    if not root.exists():
        return found
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if relative.split("/")[0] in skip or (path.is_dir() and not path.is_symlink()):
            continue
        found[relative] = digest(path)
    return found


def tree_texts(root: Path, *, skip: Sequence[str] = (".git",)) -> dict[str, str]:
    """Every regular file below ``root`` with its content as text."""
    return {
        relative: (root / relative).read_text(encoding="utf-8", errors="replace")
        for relative in tree_digests(root, skip=skip)
        if (root / relative).is_file()
    }


def _archive_texts(directory: Path | None) -> dict[str, str]:
    return {} if directory is None else tree_texts(directory)


def settings_digests() -> dict[str, str]:
    """The agent settings files of this repository and of the home directory."""
    found = {}
    for directory in (REPOSITORY / ".claude", Path.home() / ".claude"):
        for name in SETTINGS_FILES:
            path = directory / name
            found[str(path)] = digest(path) if path.exists() else ABSENT
    return found


def plan_files(session: Session) -> list[str]:
    directory = session.repo / "sinsekvo" / "plans" / PLAN_ID
    return sorted(path.name for path in directory.iterdir()) if directory.is_dir() else []


def porcelain(session: Session) -> list[str]:
    output = workspace.run(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=session.repo, env=session.env
    ).stdout
    return [line for line in output.splitlines() if line.strip()]


def read_commits(session: Session) -> list[checks.Commit]:
    """The commits made since the setup commit; they are kept for the record."""
    if "setupCommit" not in session.data:
        raise HarnessError(
            f"{session.workspace.root} was set up before the commits of a session were "
            "checked; start a new session in an empty work directory"
        )
    log = workspace.commit_log(session.repo, session.env, session.data["setupCommit"])
    commits = checks.parse_commits(log)
    session.data["commits"] = [commit.to_json() for commit in commits]
    return commits


def read_events(session: Session) -> list[dict[str, Any]]:
    path = session.repo / "sinsekvo" / ".runtime" / PLAN_ID / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def read_evidence(session: Session) -> dict[str, dict[str, Any]]:
    directory = session.repo / "sinsekvo" / ".runtime" / PLAN_ID / "evidence"
    return {
        f"sinsekvo/.runtime/{PLAN_ID}/evidence/{path.name}": json.loads(path.read_bytes())
        for path in sorted(directory.glob("*.json"))
    }


def plan_items(session: Session) -> list[dict[str, Any]]:
    items = session.data["plan"]["items"]
    assert isinstance(items, list)
    return items


def _succeeded(session: Session, name: str, skill: str) -> tuple[StreamSummary, list[CheckResult]]:
    _, summary = session.run_phase(name)
    return summary, [
        checks.check_session_succeeded(summary, name),
        checks.check_skill_loaded(summary, skill),
    ]


# The steps


def step_setup(session: Session) -> list[CheckResult]:
    versions = workspace.require_prerequisites(session.env)
    wheel = workspace.build_environment(session.workspace, session.env)
    path, version = workspace.installed_sinsekvo(session.workspace, session.env)
    workspace.create_repository(session.workspace, session.env)
    session.data.update(
        setupCommit=workspace.head(session.repo, session.env),
        versions={**versions, "sinsekvo": version, "wheel": wheel},
        date=datetime.now(UTC).strftime("%Y-%m-%d"),
        model=session.model,
        settings=settings_digests(),
    )
    skills = sorted(path.name for path in (session.repo / ".claude" / "skills").iterdir())
    upstream_verify = [
        skill for skill in skills if "verify" in skill and skill != "sinsekvo-verify"
    ]
    return [
        CheckResult(
            "setup: the repository has the application, real OpenSpec and Sinsekvo from the wheel",
            tuple(
                f"a verify skill other than Sinsekvo's is installed: {name}"
                for name in upstream_verify
            ),
            (
                f"sinsekvo {version} from env/bin ({Path(path).name})",
                f"skills: {', '.join(skills)}",
            ),
        )
    ]


def step_explore(session: Session) -> list[CheckResult]:
    summary, results = _succeeded(session, "explore", "sinsekvo-explore")
    directory = session.repo / "sinsekvo" / "plans" / PLAN_ID
    exploration = directory / "exploration.md"
    return [
        *results,
        checks.check_discovery(summary.session),
        checks.check_exploration(
            plan_files(session),
            porcelain(session),
            phases.observe_changes(session.repo),
            session.sinsekvo_json("list")["plans"],
            exploration.read_text(encoding="utf-8") if exploration.exists() else "",
            PLAN_ID,
        ),
    ]


def step_propose(session: Session) -> list[CheckResult]:
    _, results = _succeeded(session, "propose", "sinsekvo-propose")
    validation = json.loads(
        workspace.run(
            ["sinsekvo", "plan", "validate", PLAN_ID, "--json"],
            cwd=session.repo,
            env=session.env,
            check=False,
        ).stdout
    )
    session.data["plan"] = validation
    plan = session.repo / "sinsekvo" / "plans" / PLAN_ID / "plan.md"
    return [
        *results,
        checks.check_proposed_plan(
            validation,
            plan_files(session),
            porcelain(session),
            phases.observe_changes(session.repo),
            plan.read_text(encoding="utf-8") if plan.exists() else "",
            (session.repo / "sinsekvo" / ".runtime" / PLAN_ID / "state.json").exists(),
            PLAN_ID,
        ),
    ]


def step_apply_interrupted(session: Session) -> list[CheckResult]:
    run, summary = session.run_phase("apply-interrupted", interrupt=True)
    state = phases.read_state(session.repo)
    problems = []
    if not run.interrupted:
        problems.append(
            f"the session ended by itself with exit status {run.exit_code} before item 002 "
            "reached its apply stage"
        )
    if not phases.interruption_due(state):
        problems.append("the state does not show item 001 completed and item 002 in apply")
    if not run.partial_work:
        problems.append("the session was killed before the worker of item 002 changed any file")
    if not (session.repo / "sinsekvo" / ".runtime" / "repository.lock").exists():
        problems.append("the killed session left no repository lock behind")
    return [
        CheckResult(
            "apply: the first session was killed after item 001 completed, during item 002",
            tuple(problems),
            (f"killed at {run.ended_at}", f"{len(summary.delegations)} stage(s) delegated before"),
        ),
        checks.check_discovery(summary.session),
        checks.check_skill_loaded(summary, "sinsekvo-apply"),
        checks.check_commits(
            read_commits(session),
            checks.announced_messages(plan_items(session), PLAN_ID, completed=1),
            porcelain(session),
            what="the killed session committed item 001 and left the work of item 002 uncommitted",
            clean=False,
        ),
    ]


def _status_step(session: Session, name: str, expected: str) -> list[CheckResult]:
    status = session.sinsekvo_json("status", PLAN_ID)
    session.data.setdefault("status", {})[expected] = session.sinsekvo("status", PLAN_ID)
    before = tree_digests(session.repo)
    summary, results = _succeeded(session, name, "sinsekvo-status")
    after = tree_digests(session.repo)
    explanation = summary.result.text if summary.result is not None else ""
    session.data["status"][f"{expected}-explained"] = explanation
    return [
        *results,
        checks.check_status_report(status, expected, explanation),
        checks.check_unchanged(before, after, f"{name}: the repository"),
    ]


def step_status_interrupted(session: Session) -> list[CheckResult]:
    return _status_step(session, "status-interrupted", "interrupted")


def step_apply(session: Session) -> list[CheckResult]:
    _, summary = session.run_phase("apply")
    interrupted = session.summary("apply-interrupted")
    state = phases.read_state(session.repo) or {}
    events = read_events(session)
    items = plan_items(session)
    observations = phases.read_observations(session.workspace)
    archive = session.repo / "openspec" / "changes" / "archive"
    archives = {
        item["id"]: next(iter(sorted(archive.glob(f"*-{item['changeId']}"))), None)
        for item in items
    }
    first_seen = next(
        (
            observation
            for observation in observations
            if any(name.endswith(f"-{items[0]['changeId']}") for name in observation["archived"])
        ),
        None,
    )
    tokens = sorted(interrupted.run_tokens | summary.run_tokens)
    session.data["tokens"] = len(tokens)
    lock = session.repo / "sinsekvo" / ".runtime" / "repository.lock"
    report = session.repo / "sinsekvo" / "plans" / PLAN_ID / "report.md"
    return [
        checks.check_session_succeeded(summary, "apply"),
        checks.check_skill_loaded(summary, "sinsekvo-apply"),
        checks.check_continuation_without_input(summary),
        checks.check_interruption(state, interrupted),
        checks.check_order(events, observations, items),
        checks.check_provenance(state),
        checks.check_usage(state, [interrupted, summary]),
        checks.check_delegations([interrupted, summary], PLAN_ID),
        checks.check_worker_skills([interrupted, summary]),
        checks.check_delegation_messages([interrupted, summary], tokens, PLAN_ID),
        checks.check_verified_before_archive(events, read_evidence(session), items),
        checks.check_second_item_builds_on_first(
            _archive_texts(archives.get("001")),
            _archive_texts(archives.get("002")),
            [path for path in first_seen["changed"] if path not in app.FILES] if first_seen else [],
        ),
        checks.check_token_absent(tree_texts(session.repo), tokens),
        CheckResult(
            "apply: the lock is released and the report is written",
            tuple(
                problem
                for problem, holds in (
                    ("the repository lock still exists", lock.exists()),
                    ("report.md does not exist", not report.exists()),
                )
                if holds
            ),
        ),
        checks.check_commits(
            read_commits(session),
            checks.announced_messages(items, PLAN_ID, completed=len(items), final=True),
            porcelain(session),
            what="every item and the final result are committed with the announced message",
        ),
    ]


def step_status_completed(session: Session) -> list[CheckResult]:
    return _status_step(session, "status-completed", "completed")


def step_archive(session: Session) -> list[CheckResult]:
    openspec_archives = session.repo / "openspec" / "changes" / "archive"
    before = tree_digests(openspec_archives)
    _, results = _succeeded(session, "archive", "sinsekvo-archive")
    archived = sorted((session.repo / "sinsekvo" / "archive").glob(f"*-{PLAN_ID}"))
    files = tree_texts(archived[0]) if len(archived) == 1 else {}
    session.data["archive"] = archived[0].name if archived else None
    return [
        *results,
        checks.check_archived_plan(
            session.sinsekvo_json("list")["plans"],
            files,
            (session.repo / "sinsekvo" / "plans" / PLAN_ID).exists(),
            PLAN_ID,
        ),
        checks.check_unchanged(
            before, tree_digests(openspec_archives), "archive: the OpenSpec archives"
        ),
        checks.check_commits(
            read_commits(session),
            checks.announced_messages(
                plan_items(session),
                PLAN_ID,
                completed=len(plan_items(session)),
                final=True,
                archived=True,
            ),
            porcelain(session),
            what="the archived plan is committed and no message has a second line",
        ),
    ]


def step_final(session: Session) -> list[CheckResult]:
    summaries = [session.summary(name) for name in PHASES]
    tokens = sorted(set().union(*(summary.run_tokens for summary in summaries)))
    modes = {summary.session.permission_mode for summary in summaries if summary.session}
    return [
        checks.check_unchanged(
            session.data["settings"], settings_digests(), "settings of this repository and the user"
        ),
        checks.check_token_absent(tree_texts(session.repo), tokens),
        CheckResult(
            "permissions: every session ran in the mode that denies without asking",
            tuple(
                f"a session ran in the mode `{mode}`" for mode in modes - {phases.PERMISSION_MODE}
            ),
            tuple(
                f"{name}: {len(summary.result.denials) if summary.result else 'unknown'} denial(s)"
                for name, summary in zip(PHASES, summaries, strict=True)
            ),
        ),
    ]


STEP_FUNCTIONS: Final[Mapping[str, Callable[[Session], list[CheckResult]]]] = {
    "setup": step_setup,
    "explore": step_explore,
    "propose": step_propose,
    "apply-interrupted": step_apply_interrupted,
    "status-interrupted": step_status_interrupted,
    "apply": step_apply,
    "status-completed": step_status_completed,
    "archive": step_archive,
    "final": step_final,
}


# Commands


def _session(workdir: Path, model: str) -> Session:
    root = workspace.require_outside_repository(workdir)
    space = Workspace(root)
    return Session(space, model, workspace.child_environment(os.environ, space.bin))


def run_command(workdir: Path, start: str, last: str, model: str) -> int:
    session = _session(workdir, model)
    if start == STEPS[0]:
        if session.workspace.root.exists() and any(session.workspace.root.iterdir()):
            raise HarnessError(f"{session.workspace.root} is not empty; a session starts fresh")
    else:
        session.load()
        if not session.data:
            raise HarnessError(f"{session.workspace.root} holds no session to continue")
        session.model = session.data.get("model", model)
    if STEPS.index(last) < STEPS.index(start):
        raise HarnessError(f"--to {last} comes before --from {start}")
    for step in STEPS[STEPS.index(start) : STEPS.index(last) + 1]:
        print(f"== {step}", flush=True)
        results = STEP_FUNCTIONS[step](session)
        recorded = [entry for entry in session.data.get("checks", []) if entry["step"] != step]
        recorded += [{"step": step, **result.to_json()} for result in results]
        session.data["checks"] = recorded
        session.save()
        for result in results:
            print(f"   {'passed' if result.passed else 'FAILED'}  {result.name}", flush=True)
            for problem in result.problems:
                print(f"      {problem}", flush=True)
        if not all(result.passed for result in results):
            print(f"stopped at `{step}`; continue with --from {step} after the cause is fixed")
            return 1
    if last != STEPS[-1]:
        print(f"stopped after `{last}` as requested; every check so far passed")
        return 0
    print("the session completed and every check passed")
    return 0


def record_command(workdir: Path, out: Path, defects: Path | None) -> int:
    session = _session(workdir, phases.DEFAULT_MODEL)
    session.load()
    if not session.data.get("phases"):
        raise HarnessError(f"{session.workspace.root} holds no session to record")
    raw_sessions: set[str] = set()
    tokens: set[str] = set()
    runs = [
        PhaseRun.from_json(session.data["phases"][name])
        for name in PHASES
        if name in session.data["phases"]
    ]
    summaries = {run.name: session.summary(run.name) for run in runs}
    for run in runs:
        with (session.workspace.streams / f"{run.name}.jsonl").open(encoding="utf-8") as lines:
            raw_sessions |= record.session_ids(lines)
        tokens |= summaries[run.name].run_tokens
    sanitizer = record.Sanitizer(
        workdir=session.workspace.root,
        home=Path.home(),
        user=getpass.getuser(),
        host=socket.gethostname(),
        tokens=frozenset(tokens),
        session_ids=frozenset(raw_sessions),
    )
    documents: dict[str, str] = {
        "summary.md": record.summary_document(
            versions=session.data["versions"],
            date=session.data["date"],
            model=session.data["model"],
            runs=runs,
            summaries=summaries,
            checks=session.data.get("checks", []),
            defects=defects.read_text(encoding="utf-8") if defects else "",
            sanitizer=sanitizer,
            commits=session.data.get("commits", []),
        )
    }
    for run in runs:
        documents[f"timeline-{run.name}.md"] = record.timeline_document(
            run, summaries[run.name], sanitizer
        )
    state = phases.read_state(session.repo)
    if state is not None:
        documents["provenance.json"] = json.dumps(record.provenance(state), indent=2) + "\n"
    for name, text in session.data.get("status", {}).items():
        suffix = "md" if name.endswith("explained") else "txt"
        documents[f"status-{name}.{suffix}"] = text if text.endswith("\n") else text + "\n"
    archived = session.data.get("archive")
    plan_directory = (
        session.repo / "sinsekvo" / "archive" / archived
        if archived
        else session.repo / "sinsekvo" / "plans" / PLAN_ID
    )
    for name in ("exploration.md", "proposal.md", "plan.md", "report.md"):
        if (plan_directory / name).exists():
            documents[f"plan/{name}"] = (plan_directory / name).read_text(encoding="utf-8")
    if out.exists():
        shutil.rmtree(out)
    leaks = []
    for name, text in documents.items():
        cleaned = sanitizer.clean(text)
        leaks += [f"{name}: {leak}" for leak in sanitizer.leaks(cleaned)]
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(cleaned, encoding="utf-8")
    if leaks:
        raise HarnessError("the record still contains: " + "; ".join(leaks))
    print(f"wrote {len(documents)} file(s) to {out}")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="python -m tests.smoke",
        description="Run the real end-to-end agent session in a disposable repository.",
    )
    commands = root.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="perform the procedure; stop at the first failed check")
    run.add_argument(
        "--workdir", type=Path, required=True, help="a directory outside this repository"
    )
    run.add_argument(
        "--from", dest="start", choices=STEPS, default=STEPS[0], help="continue at this step"
    )
    run.add_argument(
        "--to", dest="last", choices=STEPS, default=STEPS[-1], help="stop after this step"
    )
    run.add_argument(
        "--model", default=phases.DEFAULT_MODEL, help="model of the orchestrating session"
    )
    write = commands.add_parser("record", help="write the sanitized record of a session")
    write.add_argument(
        "--workdir", type=Path, required=True, help="the work directory of the session"
    )
    write.add_argument("--out", type=Path, required=True, help="the directory of the record")
    write.add_argument(
        "--defects", type=Path, help="Markdown that lists the defects the session exposed"
    )
    return root


def main(argv: Sequence[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    try:
        if arguments.command == "run":
            return run_command(arguments.workdir, arguments.start, arguments.last, arguments.model)
        return record_command(arguments.workdir, arguments.out, arguments.defects)
    except HarnessError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

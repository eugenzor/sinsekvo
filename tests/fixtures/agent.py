"""A simulated Apply skill: it drives the real command line through every stage.

The driver plays the agent's role without any model. It calls only the
``sinsekvo run`` commands for decisions, and does each stage's work itself:
Explore and Verify write evidence, Propose creates the change with the fake
``openspec new change``, Apply writes a source file and checks the tasks,
Archive runs the fake ``openspec archive``. A script of behaviors per target,
stage and attempt injects failures. The driver's own OpenSpec invocations are
logged with ``FAKE_OPENSPEC_ACTOR=agent`` so that tests can tell them from
Sinsekvo's, and Sinsekvo's Git invocations are logged by a wrapper on the
search path.

When the answer of ``run start``, ``run transition`` or ``archive`` names a
commit, the driver stages the worktree and commits it with exactly the given
message, as the apply and archive skills have an agent do. That is a Git call of its own,
which the wrapper does not log: the log holds only what Sinsekvo ran.
``omit_commits`` names the targets whose commit the driver leaves out, like
an agent whose host denied the command.

With ``transcripts`` set, every closing transition names the worker that did
the stage with ``--worker-id``, as the apply skill passes the identifier the
host returned, and the driver first places that worker's synthetic transcript
under the home directory (``tests/fixtures/transcripts.py``), as Claude Code
would have written it.

Each agent has a session: a sleeping child process that it names as the
run's owner with ``--owner-pid``. Ending the session kills that process, as
an agent session that dies abruptly would, and leaves every record behind.
The behaviors ``interrupt-before`` and ``interrupt-after`` end the session
after an attempt was started, before or after the worker's operation; a new
session's agent continues from what the records show, and its workers
continue unfinished work as real ones do.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import weakref
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import yaml

from sinsekvo.verification.evidence import parse_evidence
from tests.fixtures.cli import CliResult, invoke_cli, run_cli
from tests.fixtures.config_edit import synchronize
from tests.fixtures.crash import When, run_crashing
from tests.fixtures.evidence import (
    adaptive_repair,
    check_run,
    evidence_document,
    outside_finding,
    write_evidence,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.transcripts import Call, write_calls

AGENT = "agent"
PASSING_CHECK = [sys.executable, "-c", "pass"]
FAILING_CHECK = [sys.executable, "-c", "raise SystemExit(1)"]

Behavior = Literal[
    "pass",
    "fail",
    "block",
    "claim",
    "omit-criterion",
    "failing-check",
    "mismatch",
    "interrupt-before",
    "interrupt-after",
    "fail-outside",
    "repair",
]
INTERRUPTIONS = frozenset({"interrupt-before", "interrupt-after"})
# What the `mismatch` behavior reports as observed: a model no stage of a test requests.
MISMATCHED_MODEL = "haiku"
# The test of an earlier item that the `fail-outside` verifier finds flaky.
FLAKY_TEST = "tests/earlier/test_stub.py"
# The model the synthetic transcripts of the workers name, and the calls of one delegation:
# 4,000 input, 1,000 output, 5,000 cache write and 40,000 cache read tokens, 50,000 in all.
TRANSCRIPT_MODEL = "claude-opus-5-5"
TRANSCRIPT_CALLS = (
    Call("msg-1", TRANSCRIPT_MODEL, 3_000, 600, 5_000, 10_000, lines=3),
    Call("msg-2", TRANSCRIPT_MODEL, 1_000, 400, 0, 30_000, lines=2),
)


def configure(repo: Path, *, sync: bool = True, **sections: Mapping[str, Any]) -> None:
    """Merge ``sections`` into ``sinsekvo/config.yaml``, then synchronize the installation.

    A test that edits the configuration while a run holds the lock passes ``sync=False``.
    """
    path = repo / "sinsekvo" / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for name, values in sections.items():
        data.setdefault(name, {}).update(values)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    if sync:
        synchronize(repo)


def configure_checks(repo: Path) -> None:
    """Configure one passing item check and one passing final check."""
    configure(repo, verification={"item_checks": [PASSING_CHECK], "final_checks": [PASSING_CHECK]})


class GitLog:
    """A ``git`` wrapper first on the search path that logs Sinsekvo's invocations."""

    def __init__(self, directory: Path) -> None:
        real = shutil.which("git")
        assert real is not None
        self.bin_dir = directory / "git-bin"
        self.bin_dir.mkdir(parents=True)
        self.log = directory / "git.log"
        wrapper = self.bin_dir / "git"
        wrapper.write_text(
            "#!/bin/sh\n"
            'if [ -n "$SINSEKVO_GIT_LOG" ]; then\n'
            '  printf "%s\\n" "$*" >> "$SINSEKVO_GIT_LOG"\n'
            "fi\n"
            f'exec {real} "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def subcommands(self) -> list[str]:
        if not self.log.exists():
            return []
        return [line.split()[0] for line in self.log.read_text().splitlines() if line.strip()]


def _end_process(process: "subprocess.Popen[bytes]") -> None:
    if process.poll() is None:
        process.kill()
    process.wait(timeout=30)


def _spawn_session() -> "subprocess.Popen[bytes]":
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])


@dataclass
class Step:
    """One stage as the driver handled it."""

    next: dict[str, Any]
    started: CliResult | None = None
    closed: CliResult | None = None
    interrupted: bool = False

    @property
    def failed(self) -> CliResult | None:
        for result in (self.started, self.closed):
            if result is not None and result.returncode != 0:
                return result
        return None


@dataclass(frozen=True)
class Closing:
    """A stage whose work is done and whose closing transition is still to be sent."""

    item_id: str | None
    stage: str
    attempt: int
    revision: int
    evidence: str
    observed: tuple[str, str]


@dataclass
class SimulatedAgent:
    repo: Path
    fake: FakeOpenSpec
    plan_id: str = "demo"
    script: dict[tuple[str, str, int], Behavior] = field(default_factory=dict)
    report_observed: bool = True
    git_log: GitLog | None = None
    in_process: bool = False
    run_id: str = ""
    token: str = ""
    history: list[Step] = field(default_factory=list)
    session: "subprocess.Popen[bytes]" = field(default_factory=_spawn_session, repr=False)
    crash: tuple[str, str, When, int] | None = None
    # Item ID -> the capability its change works on. A mapped item adds the
    # capability's requirement, or modifies it when the base specification
    # already holds it; an unmapped item adds its own capability ``cap-<id>``.
    capabilities: dict[str, str] = field(default_factory=dict)
    # Targets whose announced commit is not made: an item ID, ``final`` or ``archive``.
    omit_commits: set[str] = field(default_factory=set)
    # The messages of the commits this agent and its earlier sessions made, in order.
    commits: list[str] = field(default_factory=list)
    # The schema version of the evidence it writes: 1 is what an earlier release's skills wrote.
    evidence_version: int = 2
    # The file a `fail-outside` verification names as failing outside the item.
    outside_file: str = FLAKY_TEST
    # Apply attempts (item, attempt) and the files their worker repairs outside the item:
    # an explicit list overrides the outside files of the failed verification.
    repairs: dict[tuple[str, int], list[str]] = field(default_factory=dict)
    # Whether each closing transition names its worker and the worker's transcript exists.
    transcripts: bool = False

    def __post_init__(self) -> None:
        weakref.finalize(self, _end_process, self.session)

    # Session

    @property
    def owner_pid(self) -> int:
        return self.session.pid

    @property
    def session_alive(self) -> bool:
        return self.session.poll() is None

    def end_session(self) -> None:
        """End the session abruptly: its process is gone, every record stays as it is."""
        _end_process(self.session)

    def new_session(self) -> "SimulatedAgent":
        """A new agent session for the same plan; it knows no run until it starts one."""
        script = {key: value for key, value in self.script.items() if value not in INTERRUPTIONS}
        return replace(
            self, script=script, run_id="", token="", history=[], session=_spawn_session()
        )

    # Command line

    def crash_on(self, command: str, target: str, when: When, count: int = 1) -> None:
        """Run the next ``sinsekvo run <command>`` in a process that dies at ``target``."""
        self.crash = (command, target, when, count)

    def cli(self, *args: str) -> CliResult:
        """Run Sinsekvo as the agent would; its Git calls are logged when a log is attached."""
        env: dict[str, str] = {}
        if self.git_log is not None:
            env["PATH"] = f"{self.git_log.bin_dir}{os.pathsep}{os.environ['PATH']}"
            env["SINSEKVO_GIT_LOG"] = str(self.git_log.log)
        if self.crash is not None and args[:2] == ("run", self.crash[0]):
            _, target, when, count = self.crash
            self.crash = None
            killed = run_crashing(target, when, count, *args, cwd=self.repo, env=env)
            return CliResult(killed.returncode, killed.stdout, killed.stderr)
        if self.in_process:
            return invoke_cli(*args, cwd=self.repo, env=env)
        return run_cli(*args, cwd=self.repo, env=env)

    def start(self, *flags: str) -> CliResult:
        result = self.cli(
            "run", "start", self.plan_id, "--json", "--owner-pid", str(self.owner_pid), *flags
        )
        if result.returncode == 0:
            document = result.json()
            if document["runId"] is not None:
                self.run_id, self.token = document["runId"], document["runToken"]
                self.commit("start", document["commit"])
        return result

    def next(self) -> dict[str, Any]:
        result = self.cli("run", "next", self.plan_id, "--run-id", self.run_id, "--json")
        assert result.returncode == 0, result.stderr
        return result.json()

    def context(self, item_id: str | None) -> dict[str, Any]:
        target = ["--final"] if item_id is None else [item_id]
        result = self.cli("run", "context", self.plan_id, *target, "--json")
        assert result.returncode == 0, result.stderr
        return result.json()

    def transition(
        self,
        item_id: str | None,
        stage: str,
        outcome: str,
        *,
        revision: int,
        evidence: str | None = None,
        observed: tuple[str, str] | None = None,
        worker_ids: Sequence[str] = (),
    ) -> CliResult:
        target = ["--final"] if item_id is None else [item_id]
        arguments = [
            "run",
            "transition",
            self.plan_id,
            *target,
            "--run-id",
            self.run_id,
            "--run-token",
            self.token,
            "--expected-revision",
            str(revision),
            "--stage",
            stage,
            "--outcome",
            outcome,
            "--json",
        ]
        if evidence is not None:
            arguments += ["--evidence", evidence]
        if observed is not None:
            arguments += ["--observed-model", observed[0], "--observed-effort", observed[1]]
        for worker_id in worker_ids:
            arguments += ["--worker-id", worker_id]
        return self.cli(*arguments)

    @staticmethod
    def worker_id(item_id: str | None, stage: str, attempt: int) -> str:
        """The identifier the host would return for the delegation of one attempt."""
        return f"{item_id or 'final'}-{stage}-{attempt}"

    def place_transcript(self, worker_id: str) -> Path:
        """Write the transcript of ``worker_id`` under the home directory the CLI sees."""
        return write_calls(Path(os.environ["HOME"]), worker_id, list(TRANSCRIPT_CALLS))

    def pause(self) -> CliResult:
        return self.cli(
            "run", "pause", self.plan_id, "--run-id", self.run_id, "--run-token", self.token
        )

    def release(self) -> CliResult:
        return self.cli(
            "run", "release", self.plan_id, "--run-id", self.run_id, "--run-token", self.token
        )

    def archive(self) -> CliResult:
        """The archive skill: note the worktree, archive the plan, commit the move if clean."""
        clean = not self.git("status", "--porcelain")
        result = self.cli("archive", self.plan_id, "--json")
        if result.returncode == 0 and clean:
            self.commit("archive", result.json()["commit"])
        return result

    # The agent's own Git calls

    def git(self, *args: str) -> str:
        """Run Git as the agent, outside the log of Sinsekvo's own invocations."""
        completed = subprocess.run(
            ["git", "-c", "user.name=Agent", "-c", "user.email=agent@example.com", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout

    def commit(self, target: str, announced: Mapping[str, Any] | None) -> None:
        """Stage everything and commit with the announced message; check what was recorded."""
        if announced is None or target in self.omit_commits:
            return
        message = announced["message"]
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", message)
        # Git prints the recorded message followed by one empty line.
        assert self.git("log", "-1", "--format=%B") == f"{message}\n\n"
        self.commits.append(message)

    # Upstream work, done as the agent

    def openspec(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.fake.executable), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "FAKE_OPENSPEC_ACTOR": AGENT},
        )

    def _change_dir(self, change_id: str) -> Path:
        return self.repo / "openspec" / "changes" / change_id

    def _propose(self, item_id: str, change_id: str) -> None:
        if not self._change_dir(change_id).exists():
            created = self.openspec("new", "change", change_id)
            assert created.returncode == 0, created.stderr
        change = self._change_dir(change_id)
        (change / "proposal.md").write_text(
            f"## Why\n\nItem {item_id} needs its behavior.\n\n## What Changes\n\n- Add it\n"
        )
        (change / "design.md").write_text(f"# Design\n\nItem {item_id}.\n")
        capability = self.capabilities.get(item_id, f"cap-{item_id}")
        spec = change / "specs" / capability / "spec.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(self._delta(item_id, capability))
        (change / "tasks.md").write_text(f"## 1. Item {item_id}\n\n- [ ] 1.1 Implement it\n")

    def _delta(self, item_id: str, capability: str) -> str:
        """The delta of ``item_id``: modified when its capability's base already has it."""
        operation = "ADDED"
        requirement = f"Item {item_id} behavior"
        if item_id in self.capabilities:
            requirement = f"{capability} behavior"
            base = self.repo / "openspec" / "specs" / capability / "spec.md"
            if base.is_file() and f"### Requirement: {requirement}\n" in base.read_text():
                operation = "MODIFIED"
        return (
            f"## {operation} Requirements\n\n### Requirement: {requirement}\n"
            f"The system SHALL provide the behavior of item {item_id}.\n\n"
            f"#### Scenario: Item {item_id} works\n- **WHEN** it is used\n- **THEN** it works\n"
        )

    def _failed_outside(self, context: dict[str, Any]) -> list[str]:
        """The files of the outside findings of the failed verification the context names."""
        path = context.get("failedVerification")
        if path is None:
            return []
        document = parse_evidence((self.repo / path).read_bytes(), path)
        return document.outside_files()

    def _repair(self, context: dict[str, Any]) -> list[str]:
        """Repair files outside the item, as the apply worker does, and add a task for it."""
        item_id = context["itemId"]
        files = self.repairs.get((item_id, context["attempt"])) or self._failed_outside(context)
        for relative in files:
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"# repaired by item {item_id}\n")
        tasks = self._change_dir(context["changeId"]) / "tasks.md"
        if files and tasks.exists():
            tasks.write_text(
                tasks.read_text() + f"\n## Adaptive repair\n\n- [x] Repair {', '.join(files)}\n"
            )
        return files

    def add_tasks(self, change_id: str, count: int = 2) -> None:
        """The propose worker of an amended item adds tasks for the new work."""
        tasks = self._change_dir(change_id) / "tasks.md"
        added = "".join(
            f"- [ ] 9.{number} Amended work {number}\n" for number in range(1, count + 1)
        )
        tasks.write_text(tasks.read_text() + "\n## 9. Amendment\n\n" + added)

    def _apply(self, item_id: str, change_id: str) -> None:
        tasks = self._change_dir(change_id) / "tasks.md"
        source = self.repo / "src" / f"item_{item_id}.txt"
        if source.exists() and "- [ ]" not in tasks.read_text():
            return  # an earlier session finished the work
        source.parent.mkdir(exist_ok=True)
        attempts = len(list(source.parent.glob(f"item_{item_id}*.txt")))
        source.write_text(f"Implementation of item {item_id}, pass {attempts + 1}.\n")
        tasks.write_text(tasks.read_text().replace("- [ ]", "- [x]"))

    def _archive(self, change_id: str) -> None:
        if not self._change_dir(change_id).exists():
            return  # an earlier session archived the change
        archived = self.openspec("archive", change_id, "--yes")
        assert archived.returncode == 0, archived.stderr

    @staticmethod
    def _run_checks(checks: Sequence[Sequence[str]]) -> list[dict[str, Any]]:
        runs = []
        for argv in checks:
            completed = subprocess.run(list(argv), capture_output=True, check=False)
            runs.append(check_run(argv, completed.returncode))
        return runs

    # Stages

    def behavior(self, item_id: str | None, stage: str, attempt: int) -> Behavior:
        return self.script.get((item_id or "final", stage, attempt), "pass")

    def _evidence(
        self, context: dict[str, Any], behavior: Behavior, outcome: str
    ) -> dict[str, Any]:
        item_id = context["itemId"]
        stage = context["stage"]
        base: dict[str, Any] = {
            "plan_id": self.plan_id,
            "item_id": item_id,
            "stage": stage,
            "attempt": context["attempt"],
            "outcome": outcome,
            "schema_version": self.evidence_version,
        }
        if outcome != "passed":
            base["findings"] = [{"severity": "major", "message": f"{stage} {outcome} on purpose."}]
            base["summary"] = f"The {stage} stage {outcome}."
        if behavior == "fail-outside":
            base["findings"] = [outside_finding(self.outside_file)]
            base["summary"] = f"A test of an earlier item fails: {self.outside_file}."
        if stage == "apply" and self.evidence_version >= 2:
            base["adaptiveRepairs"] = [
                adaptive_repair(path) for path in context.get("repaired", [])
            ]
        if stage != "verify":
            return evidence_document(**base)
        checks = self._run_checks(context["checks"])
        if behavior == "failing-check":
            checks.append(check_run(FAILING_CHECK, 1))
        criteria = [
            {"criterion": text, "result": "met", "evidence": [f"checked: {text}"]}
            for text in context["criteria"]
        ]
        if behavior == "omit-criterion":
            criteria = criteria[:-1]
        return evidence_document(
            **base,
            checks=checks,
            criteria=criteria,
            fingerprint=context["fingerprint"],
            review="The implementation follows the prompt.",
        )

    def _do_work(self, context: dict[str, Any], behavior: Behavior) -> None:
        if behavior == "claim":
            return
        item_id = context["itemId"]
        change_id = context["changeId"]
        stage = context["stage"]
        if item_id is None:
            report = self.repo / "sinsekvo" / "plans" / self.plan_id / "report.md"
            report.write_text(
                "# Final report\n\nEvery criterion was verified.\n\n## Deviations\n\n"
                + self._deviations()
            )
        elif stage == "propose" and context.get("amended"):
            self.add_tasks(change_id)
        elif stage == "propose":
            self._propose(item_id, change_id)
        elif stage == "apply":
            if behavior == "repair":
                context["repaired"] = self._repair(context)
            self._apply(item_id, change_id)
        elif stage == "archive":
            self._archive(change_id)

    def _deviations(self) -> str:
        """The amendments and adaptive repairs `status` records, as the report lists them."""
        status = self.cli("status", self.plan_id, "--json")
        assert status.returncode == 0, status.stderr
        persisted = status.json()["persisted"]
        lines = [
            f"- Revision {approval['planRevision']} amended "
            f"{', '.join(approval['amendedItems'])}: {approval['note']}\n"
            for approval in persisted["approvals"]
            if approval["amendedItems"]
        ]
        lines += [
            f"- Item {repair['itemId']} repaired {', '.join(repair['files'])} "
            f"in apply attempt {repair['attempt']}\n"
            for repair in persisted["adaptiveRepairs"]["repairs"]
        ]
        return "".join(lines) or "None.\n"

    def approve(self) -> CliResult:
        validation = self.cli("plan", "validate", self.plan_id, "--json")
        assert validation.returncode == 0, validation.stdout + validation.stderr
        digest = validation.json()["digest"]["value"]
        return self.cli("plan", "approve", self.plan_id, "--digest", digest, "--json")

    def amend(self, item_id: str, text: str, note: str) -> CliResult:
        """The approved amendment: append ``text`` to the item's prompt, raise the revision,
        validate, record the revision in metadata.json and approve with ``note``. Nothing else
        in plan.md changes."""
        plan = self.repo / "sinsekvo" / "plans" / self.plan_id / "plan.md"
        lines = plan.read_bytes().split(b"\n")
        heading = next(
            index for index, line in enumerate(lines) if line.startswith(f"### {item_id} ".encode())
        )
        opening = lines.index(b"```text", heading)
        closing = lines.index(b"```", opening + 1)
        lines.insert(closing, text.encode())
        revision = next(
            index for index, line in enumerate(lines) if line.startswith(b"- Revision: ")
        )
        lines[revision] = f"- Revision: {int(lines[revision].split(b': ')[1]) + 1}".encode()
        plan.write_bytes(b"\n".join(lines))
        validation = self.cli("plan", "validate", self.plan_id, "--json")
        assert validation.returncode == 0, validation.stdout + validation.stderr
        digest = validation.json()["digest"]["value"]
        recorded = self.cli("plan", "record", self.plan_id, "--activity", "proposal", "--json")
        assert recorded.returncode == 0, recorded.stdout + recorded.stderr
        return self.cli(
            "plan", "approve", self.plan_id, "--digest", digest, "--note", note, "--json"
        )

    def advance_to(self, item_id: str | None, stage: str, limit: int = 100) -> dict[str, Any]:
        """Perform stages until `run next` offers ``stage`` of ``item_id``; return that offer."""
        for _ in range(limit):
            offered = self.next()
            if offered["disposition"] != "stage":
                raise AssertionError(f"no stage offered: {offered}")
            if (offered["itemId"], offered["stage"]) == (item_id, stage):
                return offered
            step = self.perform(offered)
            assert step.failed is None, step.failed
        raise AssertionError(f"{item_id} {stage} was not reached within {limit} stages")

    def open(self, item_id: str | None, stage: str) -> dict[str, Any]:
        """Advance to ``stage`` of ``item_id`` and start its attempt; return the next offer."""
        offered = self.advance_to(item_id, stage)
        started = self.transition(item_id, stage, "started", revision=offered["stateRevision"])
        assert started.returncode == 0, started.stderr
        return self.next()

    def ready_to_close(self, item_id: str | None, stage: str) -> Closing:
        """Advance to ``stage`` of ``item_id``, start it, do its work and write passing evidence."""
        offered = self.advance_to(item_id, stage)
        started = self.transition(item_id, stage, "started", revision=offered["stateRevision"])
        assert started.returncode == 0, started.stderr
        context = self.context(item_id)
        self._do_work(context, "pass")
        if stage == "verify":
            context = {**context, "fingerprint": self.context(item_id)["fingerprint"]}
        evidence = write_evidence(
            self.repo,
            self.plan_id,
            Path(context["evidencePath"]).name,
            self._evidence(context, "pass", "passed"),
        )
        return Closing(
            item_id,
            stage,
            context["attempt"],
            started.json()["stateRevision"],
            evidence,
            (offered["model"], offered["effort"]),
        )

    def close(self, closing: Closing, *worker_ids: str) -> CliResult:
        """Send the passing transition of ``closing``, naming ``worker_ids``."""
        return self.transition(
            closing.item_id,
            closing.stage,
            "passed",
            revision=closing.revision,
            evidence=closing.evidence,
            observed=closing.observed,
            worker_ids=worker_ids,
        )

    def step(self) -> Step:
        """Handle the stage `run next` offers; stop at the first refusal."""
        return self.perform(self.next())

    def perform(self, offered: dict[str, Any]) -> Step:
        """Do the offered stage: open its attempt if needed, work, and close it."""
        step = Step(offered)
        self.history.append(step)
        if offered["disposition"] != "stage":
            return step
        item_id = offered["itemId"]
        stage = offered["stage"]
        revision = offered["stateRevision"]
        if not offered["attemptOpen"]:
            step.started = self.transition(item_id, stage, "started", revision=revision)
            if step.started.returncode != 0:
                return step
            revision = step.started.json()["stateRevision"]
        context = self.context(item_id)
        behavior = self.behavior(item_id, stage, context["attempt"])
        outcome = {"fail": "failed", "block": "blocked", "fail-outside": "failed"}.get(
            behavior, "passed"
        )
        if behavior == "interrupt-before":
            return self._interrupt(step)
        if outcome == "passed":
            self._do_work(context, behavior)
        if behavior == "interrupt-after":
            return self._interrupt(step)
        if stage == "verify":
            context = {**context, "fingerprint": self.context(item_id)["fingerprint"]}
        document = self._evidence(context, behavior, outcome)
        evidence = write_evidence(
            self.repo,
            self.plan_id,
            Path(context["evidencePath"]).name,
            document,
        )
        observed = None
        if self.report_observed:
            model = MISMATCHED_MODEL if behavior == "mismatch" else offered["model"]
            observed = (model, offered["effort"])
        worker_ids: tuple[str, ...] = ()
        if self.transcripts:
            worker_ids = (self.worker_id(item_id, stage, context["attempt"]),)
            self.place_transcript(worker_ids[0])
        step.closed = self.transition(
            item_id,
            stage,
            outcome,
            revision=revision,
            evidence=evidence,
            observed=observed,
            worker_ids=worker_ids,
        )
        if step.closed.returncode == 0:
            self.commit(item_id or "final", step.closed.json()["commit"])
        return step

    def _interrupt(self, step: Step) -> Step:
        self.end_session()
        step.interrupted = True
        return step

    def drive(self, limit: int = 200) -> Step:
        """Step until a disposition is not a stage, a command refuses or the session ends."""
        for _ in range(limit):
            step = self.step()
            if step.next["disposition"] != "stage" or step.failed is not None or step.interrupted:
                return step
        raise AssertionError(f"no terminal disposition within {limit} steps")


def plan_state(repo: Path, plan_id: str = "demo") -> dict[str, Any]:
    document = json.loads((repo / "sinsekvo" / ".runtime" / plan_id / "state.json").read_text())
    assert isinstance(document, dict)
    return document


def prepare(
    repo: Path,
    fake: FakeOpenSpec,
    items: Sequence[Any] | None = None,
    *,
    in_process: bool = True,
    start: bool = True,
    item_checks: Sequence[Sequence[str]] | None = None,
    **plan_options: Any,
) -> SimulatedAgent:
    """Configure checks, write and commit a plan, approve it and, by default, start a run."""
    from tests.fixtures.engine import commit_all, write_demo_plan
    from tests.fixtures.plans import chained_items

    configure_checks(repo)
    if item_checks is not None:
        configure(repo, verification={"item_checks": [list(check) for check in item_checks]})
    write_demo_plan(repo, list(items) if items is not None else chained_items(3), **plan_options)
    commit_all(repo)
    agent = SimulatedAgent(repo, fake, in_process=in_process)
    approval = agent.approve()
    assert approval.returncode == 0, approval.stderr
    if start:
        started = agent.start()
        assert started.returncode == 0, started.stderr
    return agent

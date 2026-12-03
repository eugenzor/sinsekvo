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
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from tests.fixtures.cli import CliResult, invoke_cli, run_cli
from tests.fixtures.evidence import check_run, evidence_document, write_evidence
from tests.fixtures.fake import FakeOpenSpec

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
]


def configure(repo: Path, **sections: Mapping[str, Any]) -> None:
    """Merge ``sections`` into ``sinsekvo/config.yaml``."""
    path = repo / "sinsekvo" / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for name, values in sections.items():
        data.setdefault(name, {}).update(values)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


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


@dataclass
class Step:
    """One stage as the driver handled it."""

    next: dict[str, Any]
    started: CliResult | None = None
    closed: CliResult | None = None

    @property
    def failed(self) -> CliResult | None:
        for result in (self.started, self.closed):
            if result is not None and result.returncode != 0:
                return result
        return None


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

    # Command line

    def cli(self, *args: str) -> CliResult:
        """Run Sinsekvo as the agent would; its Git calls are logged when a log is attached."""
        env: dict[str, str] = {}
        if self.git_log is not None:
            env["PATH"] = f"{self.git_log.bin_dir}{os.pathsep}{os.environ['PATH']}"
            env["SINSEKVO_GIT_LOG"] = str(self.git_log.log)
        if self.in_process:
            return invoke_cli(*args, cwd=self.repo, env=env)
        return run_cli(*args, cwd=self.repo, env=env)

    def start(self, *flags: str) -> CliResult:
        result = self.cli("run", "start", self.plan_id, "--json", *flags)
        if result.returncode == 0:
            document = result.json()
            if document["runId"] is not None:
                self.run_id, self.token = document["runId"], document["runToken"]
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
        return self.cli(*arguments)

    def pause(self) -> CliResult:
        return self.cli(
            "run", "pause", self.plan_id, "--run-id", self.run_id, "--run-token", self.token
        )

    def release(self) -> CliResult:
        return self.cli(
            "run", "release", self.plan_id, "--run-id", self.run_id, "--run-token", self.token
        )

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
        spec = change / "specs" / f"cap-{item_id}" / "spec.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(
            f"## ADDED Requirements\n\n### Requirement: Item {item_id} behavior\n"
            f"The system SHALL provide the behavior of item {item_id}.\n\n"
            f"#### Scenario: Item {item_id} works\n- **WHEN** it is used\n- **THEN** it works\n"
        )
        (change / "tasks.md").write_text(f"## 1. Item {item_id}\n\n- [ ] 1.1 Implement it\n")

    def _apply(self, item_id: str, change_id: str) -> None:
        source = self.repo / "src" / f"item_{item_id}.txt"
        source.parent.mkdir(exist_ok=True)
        attempts = len(list(source.parent.glob(f"item_{item_id}*.txt")))
        source.write_text(f"Implementation of item {item_id}, pass {attempts + 1}.\n")
        tasks = self._change_dir(change_id) / "tasks.md"
        tasks.write_text(tasks.read_text().replace("- [ ]", "- [x]"))

    def _archive(self, change_id: str) -> None:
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
        }
        if outcome != "passed":
            base["findings"] = [{"severity": "major", "message": f"{stage} {outcome} on purpose."}]
            base["summary"] = f"The {stage} stage {outcome}."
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
            report.write_text("# Final report\n\nEvery criterion was verified.\n")
        elif stage == "propose":
            self._propose(item_id, change_id)
        elif stage == "apply":
            self._apply(item_id, change_id)
        elif stage == "archive":
            self._archive(change_id)

    def approve(self) -> CliResult:
        validation = self.cli("plan", "validate", self.plan_id, "--json")
        assert validation.returncode == 0, validation.stdout + validation.stderr
        digest = validation.json()["digest"]["value"]
        return self.cli("plan", "approve", self.plan_id, "--digest", digest, "--json")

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
        outcome = {"fail": "failed", "block": "blocked"}.get(behavior, "passed")
        if outcome == "passed":
            self._do_work(context, behavior)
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
            model = "sonnet" if behavior == "mismatch" else offered["model"]
            observed = (model, offered["effort"])
        step.closed = self.transition(
            item_id, stage, outcome, revision=revision, evidence=evidence, observed=observed
        )
        return step

    def drive(self, limit: int = 200) -> Step:
        """Step until a disposition is not a stage or a command refuses; return that step."""
        for _ in range(limit):
            step = self.step()
            if step.next["disposition"] != "stage" or step.failed is not None:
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

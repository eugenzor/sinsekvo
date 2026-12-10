"""The sessions of the harness: their command lines, their allow-lists and the interruption."""

import json
import os
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.bundle_rules import BYPASS_LITERALS, COMMIT_COMMANDS, SETTINGS_LITERALS
from tests.fixtures.instructions import bundled_instructions, fences, instruction
from tests.fixtures.sessions import conforming_state, interrupted_state
from tests.smoke import phases
from tests.smoke.phases import PHASES, Phase, interruption_due, phase_command
from tests.smoke.workspace import REPOSITORY, Workspace

DOCUMENT = REPOSITORY / "docs" / "smoke" / "README.md"
BYPASS_OPTIONS = tuple(literal for literal in BYPASS_LITERALS if literal != "--permission-mode")


def _documented_allow_lists() -> dict[str, tuple[str, ...]]:
    """The allow-list of each phase as the table in ``docs/smoke/README.md`` states it."""
    documented: dict[str, tuple[str, ...]] = {}
    text = DOCUMENT.read_text(encoding="utf-8")
    section = text[text.index("\n## Permissions\n") :]
    section = section[: section.index("\n## ", 1)]
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0].startswith("`") and cells[0].strip("`") in PHASES:
            rules = [part for part in cells[1].split("`") if part.strip(" ,")]
            documented[cells[0].strip("`")] = tuple(rules)
    return documented


def test_phases_in_order() -> None:
    assert list(PHASES) == [
        "explore",
        "propose",
        "apply-interrupted",
        "status-interrupted",
        "apply",
        "status-completed",
        "archive",
    ]
    assert PHASES["explore"].prompt.startswith("/sinsekvo:explore lending ")
    assert "exactly three items" in PHASES["explore"].prompt
    assert [PHASES[name].prompt for name in list(PHASES)[1:]] == [
        "/sinsekvo:propose lending",
        "/sinsekvo:apply lending",
        "/sinsekvo:status lending",
        "/sinsekvo:apply lending",
        "/sinsekvo:status lending",
        "/sinsekvo:archive lending",
    ]


@pytest.mark.parametrize("name", list(PHASES))
def test_command_denies_by_default_and_names_no_bypass_or_settings_file(name: str) -> None:
    command = phase_command(PHASES[name], "fable")

    assert command[:3] == ["claude", "-p", PHASES[name].prompt]
    assert command[command.index("--permission-mode") + 1] == "dontAsk"
    assert command[command.index("--setting-sources") + 1] == "project,local"
    assert command[command.index("--output-format") + 1] == "stream-json"
    assert command[command.index("--model") + 1] == "fable"
    assert float(command[command.index("--max-budget-usd") + 1]) == PHASES[name].budget_usd
    start = command.index("--allowedTools") + 1
    assert tuple(command[start : command.index("--max-budget-usd")]) == PHASES[name].allowed_tools
    text = " ".join(command)
    for literal in (*BYPASS_OPTIONS, *SETTINGS_LITERALS, "--settings", "user"):
        assert literal not in text.replace("--setting-sources", ""), literal
    assert "--dangerously" not in text


@pytest.mark.parametrize("name", list(PHASES))
def test_allow_list_is_the_documented_one(name: str) -> None:
    assert _documented_allow_lists()[name] == PHASES[name].allowed_tools


def test_every_phase_is_documented() -> None:
    assert set(_documented_allow_lists()) == set(PHASES)


@pytest.mark.parametrize("name", list(PHASES))
def test_allow_list_is_narrow(name: str) -> None:
    rules = PHASES[name].allowed_tools

    assert len(set(rules)) == len(rules)
    for rule in rules:
        tool, _, argument = rule.partition("(")
        assert tool in ("Bash", "Edit", "Skill"), rule
        assert argument.endswith(")") and argument != ")", rule
        assert not argument.startswith(("*", ":*", "/", "~")), rule
    for wide in ("Bash", "Edit", "Write", "Bash(*)", "Edit(**)", "Bash(git:*)", "Bash(sinsekvo:*)"):
        assert wide not in rules, wide
    git = {rule.split()[1].split(":")[0] for rule in rules if rule.startswith("Bash(git ")}
    reading = {"status", "diff", "log", "show", "ls-files"}
    # Only the phases whose skill commits may stage and commit; no phase may do anything else.
    committing = name in ("apply-interrupted", "apply", "archive")
    assert git - reading == ({"add", "commit"} if committing else set())


def test_committing_phases_allow_exactly_the_two_commit_commands_of_the_skills() -> None:
    files = bundled_instructions()
    for phase, skill in (
        ("apply-interrupted", "sinsekvo-apply"),
        ("apply", "sinsekvo-apply"),
        ("archive", "sinsekvo-archive"),
    ):
        rules = PHASES[phase].allowed_tools
        assert rules[-2:] == phases.COMMIT_TOOLS == ("Bash(git add:*)", "Bash(git commit:*)")
        body = instruction(files, "skill", skill).body
        for command in COMMIT_COMMANDS:
            assert command in body
            prefix = " ".join(command.split()[:2])
            assert f"Bash({prefix}:*)" in rules
        # What the skill reads from Git is allowed as well.
        for rule in ("Bash(git status:*)", "Bash(git log:*)"):
            assert rule in rules
    for phase in ("explore", "propose", "status-interrupted", "status-completed"):
        assert not set(phases.COMMIT_TOOLS) & set(PHASES[phase].allowed_tools)


def test_initiative_phases_may_only_write_the_plan_directory() -> None:
    for name in ("explore", "propose"):
        edits = [rule for rule in PHASES[name].allowed_tools if rule.startswith("Edit(")]
        assert edits == ["Edit(sinsekvo/plans/lending/**)"]
    for name in ("status-interrupted", "status-completed", "archive"):
        assert not [rule for rule in PHASES[name].allowed_tools if rule.startswith("Edit(")]
    assert PHASES["status-completed"].allowed_tools == (
        "Bash(sinsekvo list:*)",
        "Bash(sinsekvo status:*)",
    )
    assert PHASES["archive"].allowed_tools == (
        "Bash(sinsekvo list:*)",
        "Bash(sinsekvo status:*)",
        "Bash(sinsekvo archive:*)",
        "Bash(git status:*)",
        "Bash(git log:*)",
        "Bash(git add:*)",
        "Bash(git commit:*)",
    )


def test_apply_allows_every_command_of_the_apply_skill_and_no_other_sinsekvo_command() -> None:
    rules = PHASES["apply"].allowed_tools
    allowed = {
        rule.removeprefix("Bash(sinsekvo ").removesuffix(":*)")
        for rule in rules
        if rule.startswith("Bash(sinsekvo ")
    }

    assert allowed == {
        "doctor",
        "list",
        "status",
        "plan validate",
        "plan approve",
        "run start",
        "run next",
        "run context",
        "run transition",
        "run heartbeat",
        "run pause",
        "run release",
    }
    assert PHASES["apply-interrupted"].allowed_tools == rules


def test_owner_lookup_of_the_skill_is_allowed_as_the_whole_command() -> None:
    """A prefix rule never matches a command with a shell variable (defect 1 of the session)."""
    apply = instruction(bundled_instructions(), "skill", "sinsekvo-apply")
    notes = apply.body[apply.body.index("## Host notes") :]
    (lookup,) = [fence.content.strip() for fence in fences(notes) if fence.info == "bash"]

    assert lookup == phases.OWNER_LOOKUP
    assert "$PPID" in lookup
    for name in ("apply-interrupted", "apply"):
        rules = PHASES[name].allowed_tools
        assert f"Bash({lookup})" in rules
        assert not [rule for rule in rules if rule.startswith("Bash(ps") and rule.endswith(":*)")]


# The interruption


def test_trigger_fires_for_item_001_completed_and_item_002_in_apply() -> None:
    assert interruption_due(interrupted_state())


@pytest.mark.parametrize(
    "change",
    [
        lambda state: state["items"]["001"].update(status="running", stage="archive"),
        lambda state: state["items"]["002"]["attempts"].pop(),
        lambda state: state["items"]["002"]["attempts"][-1].update(result="passed"),
        lambda state: state["items"]["002"]["attempts"][-1].update(stage="propose"),
        lambda state: state["items"].pop("002"),
        lambda state: state.clear(),
    ],
)
def test_trigger_does_not_fire_otherwise(change: Any) -> None:
    state = interrupted_state()
    change(state)

    assert not interruption_due(state)


def test_trigger_does_not_fire_without_state_or_after_completion() -> None:
    assert not interruption_due(None)
    assert not interruption_due({})
    assert not interruption_due(conforming_state())


def test_state_is_read_tolerantly(tmp_path: Path) -> None:
    runtime = tmp_path / "sinsekvo" / ".runtime" / "lending"

    assert phases.read_state(tmp_path) is None
    runtime.mkdir(parents=True)
    (runtime / "state.json").write_text("{", encoding="utf-8")
    assert phases.read_state(tmp_path) is None
    (runtime / "state.json").write_text(json.dumps(interrupted_state()), encoding="utf-8")
    assert interruption_due(phases.read_state(tmp_path))


def test_openspec_directories_are_observed(tmp_path: Path) -> None:
    changes = tmp_path / "openspec" / "changes"
    (changes / "archive" / "2026-12-05-sv-lending-001-loans").mkdir(parents=True)
    (changes / "sv-lending-002-overdue").mkdir()
    (changes / "archive" / ".gitkeep").write_text("", encoding="utf-8")

    assert phases.observe_changes(tmp_path) == {
        "active": ["sv-lending-002-overdue"],
        "archived": ["2026-12-05-sv-lending-001-loans"],
    }


FAKE_SESSION = """#!/bin/sh
# A stand-in for the agent host: it starts a tool shell of its own and never finishes.
# With FAKE_WORK set, a second child keeps rewriting a source file, as a worker would.
echo "$$" > "$FAKE_PIDS"
sleep 600 &
echo "$!" >> "$FAKE_PIDS"
if [ -n "$FAKE_WORK" ]; then
  ( i=0; while true; do i=$((i+1)); echo "$i" > work.txt; sleep 0.05; done ) &
fi
echo '{"type": "system", "subtype": "init", "model": "m", "permissionMode": "dontAsk"}'
wait
"""


def _fake_host(tmp_path: Path) -> tuple[Workspace, dict[str, str], Path]:
    space = Workspace(tmp_path / "work")
    (space.repo / "openspec" / "changes" / "archive").mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet", str(space.repo)], check=True)
    space.bin.mkdir(parents=True)
    executable = space.bin / "claude"
    executable.write_text(FAKE_SESSION, encoding="utf-8")
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    pids = tmp_path / "pids"
    env = {
        **os.environ,
        "PATH": f"{space.bin}{os.pathsep}{os.environ['PATH']}",
        "FAKE_PIDS": str(pids),
    }
    return space, env, pids


def _running(pid: int) -> bool:
    """Whether ``pid`` names a process that has not terminated; a zombie has terminated."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    status = Path(f"/proc/{pid}/stat")
    if not status.parent.parent.is_dir():
        # Without procfs (macOS) the signal test is all there is.
        return True
    try:
        fields = status.read_text().rsplit(")", 1)[1].split()
    except FileNotFoundError:
        return False
    return fields[0] != "Z"


def _alive(pid: int) -> bool:
    """Whether ``pid`` still runs a few seconds after it was killed.

    A killed grandchild is reaped by whichever process adopts it, at a time of
    that process's choosing, so its end is awaited instead of sampled once.
    """
    deadline = time.monotonic() + 10
    while _running(pid):
        if time.monotonic() > deadline:
            return True
        time.sleep(0.05)
    return False


def test_session_is_killed_with_its_children_once_the_worker_has_begun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phases, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(phases, "SETTLE_SECONDS", 0.05)
    space, env, pids = _fake_host(tmp_path)
    states = iter([None, None, interrupted_state()])
    phase = Phase("apply-interrupted", "/sinsekvo:apply lending", ("Bash(sinsekvo list:*)",), 1, 60)

    run = phases.run_phase(
        space,
        phase,
        {**env, "FAKE_WORK": "1"},
        interrupt_when=lambda _: interruption_due(next(states)),
    )

    host, shell = (int(line) for line in pids.read_text().split())
    assert run.interrupted
    assert run.partial_work
    assert (space.repo / "work.txt").is_file()
    assert run.exit_code == -9
    assert not _alive(host)
    assert not _alive(shell)
    assert run.command == phase_command(phase)
    stream = (space.streams / "apply-interrupted.jsonl").read_text(encoding="utf-8")
    assert '"subtype": "init"' in stream
    (observation,) = phases.read_observations(space)
    assert (observation["phase"], observation["active"], observation["archived"]) == (
        "apply-interrupted",
        [],
        [],
    )


def test_session_whose_worker_never_starts_is_killed_after_the_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phases, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(phases, "SETTLE_SECONDS", 0.05)
    monkeypatch.setattr(phases, "WORK_WAIT_SECONDS", 0.3)
    space, env, pids = _fake_host(tmp_path)
    phase = Phase("apply-interrupted", "/sinsekvo:apply lending", ("Bash(sinsekvo list:*)",), 1, 60)

    run = phases.run_phase(
        space, phase, env, interrupt_when=lambda _: interruption_due(interrupted_state())
    )

    assert run.interrupted
    assert not run.partial_work
    assert not _alive(int(pids.read_text().split()[0]))


def test_worktree_digests_change_with_content(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / "sinsekvo" / "plans").mkdir(parents=True)
    (tmp_path / "sinsekvo" / "plans" / "plan.md").write_text("plan", encoding="utf-8")
    (tmp_path / "shelf.py").write_text("one", encoding="utf-8")

    first = phases.worktree_digests(tmp_path)
    (tmp_path / "shelf.py").write_text("two", encoding="utf-8")
    second = phases.worktree_digests(tmp_path)

    assert list(first) == ["shelf.py"]
    assert first != second
    assert phases.worktree_digests(tmp_path) == second


def test_session_that_exceeds_its_time_is_killed_and_not_called_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phases, "POLL_SECONDS", 0.05)
    space, env, pids = _fake_host(tmp_path)
    phase = Phase(
        "status-completed", "/sinsekvo:status lending", ("Bash(sinsekvo list:*)",), 1, 0.2
    )

    run = phases.run_phase(space, phase, env)

    assert not run.interrupted
    assert run.exit_code == -9
    assert not _alive(int(pids.read_text().split()[0]))


def test_phase_run_round_trips_through_json() -> None:
    run = phases.PhaseRun("explore", ["claude", "-p"], 0, False, "a", "b", "explore.jsonl")

    assert phases.PhaseRun.from_json(json.loads(json.dumps(run.to_json()))) == run
    earlier = {key: value for key, value in run.to_json().items() if key != "partial_work"}
    assert phases.PhaseRun.from_json(earlier) == run


def test_repeated_phase_forgets_what_its_earlier_run_observed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phases, "POLL_SECONDS", 0.05)
    space, env, _ = _fake_host(tmp_path)
    space.observations.write_text(
        json.dumps({"at": "x", "phase": "apply", "active": ["stale"], "archived": []})
        + "\n"
        + json.dumps({"at": "x", "phase": "explore", "active": [], "archived": []})
        + "\n",
        encoding="utf-8",
    )
    phase = Phase("apply", "/sinsekvo:apply lending", ("Bash(sinsekvo list:*)",), 1, 0.2)

    phases.run_phase(space, phase, env)

    observed = phases.read_observations(space)
    assert [entry["phase"] for entry in observed] == ["explore", "apply"]
    assert observed[1]["active"] == []
    assert observed[1]["changed"] == []

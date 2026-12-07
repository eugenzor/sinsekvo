"""The apply skill: the commands it names and the rules its text states."""

import pytest

from sinsekvo.agents.router import WORKERS
from sinsekvo.verification.evidence import parse_evidence
from tests.fixtures.bundle_rules import OTHER_VERIFY_SKILLS, READ_ONLY_GIT, normalized
from tests.fixtures.instructions import (
    InstructionFile,
    bundled_instructions,
    check_file,
    code_texts,
    command_tree,
    evidence_examples,
    fences,
    instruction,
)

COMMANDS = {
    "doctor",
    "list",
    "plan validate",
    "plan approve",
    "status",
    "run start",
    "run next",
    "run context",
    "run transition",
    "run heartbeat",
    "run pause",
    "run release",
}


@pytest.fixture(scope="module")
def apply() -> InstructionFile:
    return instruction(bundled_instructions(), "skill", "sinsekvo-apply")


@pytest.fixture(scope="module")
def text(apply: InstructionFile) -> str:
    return normalized(apply.body)


def test_commands_exist_with_their_options_and_outcomes(apply: InstructionFile) -> None:
    findings = check_file(apply, foreign_options=frozenset({"--skip-specs", "--no-validate"}))

    assert findings.problems == []
    assert findings.command_paths == COMMANDS
    assert {
        "--owner-pid",
        "--take-over-lock",
        "--approve-baseline",
        "--acknowledge-provenance",
        "--digest",
        "--run-id",
        "--run-token",
        "--expected-revision",
        "--stage",
        "--outcome",
        "--evidence",
        "--observed-model",
        "--observed-effort",
        "--final",
    } <= findings.options
    assert findings.openspec_paths == {
        ("list",),
        ("status",),
        ("validate",),
        ("instructions", "apply"),
    }


def test_outcomes_named_are_the_ones_the_command_line_accepts(apply: InstructionFile) -> None:
    outcomes = command_tree()[("run", "transition")].options["--outcome"].choices

    assert outcomes is not None
    for outcome in outcomes:
        assert f"`{outcome}`" in apply.body, outcome
    assert "--outcome started" in apply.body
    assert "`--outcome blocked`" in apply.body


def test_no_resume_or_recover_workflow(apply: InstructionFile, text: str) -> None:
    findings = check_file(apply, foreign_options=frozenset({"--skip-specs", "--no-validate"}))

    assert "run recover" not in findings.command_paths
    assert "run reconcile" not in findings.command_paths
    assert "resume" not in apply.body
    assert "there is no separate workflow for resuming" in text
    assert "nothing that is recorded as completed is ever repeated" in text
    assert "Invoking it again is the only way to continue an interrupted plan" in apply.text


def test_preflight_and_presentation(apply: InstructionFile, text: str) -> None:
    order = [
        apply.body.index(command)
        for command in (
            "sinsekvo doctor --json",
            "sinsekvo plan validate <plan-id> --json",
            "sinsekvo status <plan-id> --json",
            "sinsekvo plan approve <plan-id> --digest <digest> --json",
            "sinsekvo run start <plan-id> --owner-pid <session-pid> --json",
        )
    ]

    assert order == sorted(order)
    assert "an invalid plan is never approved or started" in text
    assert "the plan's title, its revision and the number of items" in text
    assert "read the `Risks` part of `proposal.md`" in text
    assert "Before any stage starts, tell the developer" in text


def test_table_of_plan_states(text: str) -> None:
    for row in (
        "| `exploring` |",
        "| `invalid`, `unknown` |",
        "| `proposed` |",
        "| `approved`, `paused`, `interrupted` |",
        "| `running`, held by another live session |",
        "| `blocked` |",
        "| every item completed, plan not completed |",
        "| `completed` |",
        "| `archived` |",
    ):
        assert row in text, row
    assert "the worker continues the existing change and its unfinished tasks" in text
    assert "An archived plan is never reopened" in text
    assert "no item is touched again" in text


def test_withdrawn_approval_is_a_changed_plan_not_a_new_one(text: str) -> None:
    """Found by the independent review: an invalidated approval reads as `approvedDigest: null`."""
    assert "A plan that was never approved has no recorded state at all: `persisted` is `null`" in (
        text
    )
    assert "an earlier approval was withdrawn because the content changed" in text
    assert "| Never approved (`persisted` is `null`), the plan is valid" in text
    assert "or it is `null` although `persisted` holds a state |" in text
    assert "approve only after the developer explicitly confirmed the changed plan" in text
    assert "When nobody can answer, do not approve" in text


def test_refused_start_of_a_stage_cannot_loop(text: str) -> None:
    """Found by the independent review: one refusal records nothing, so `run next` repeats."""
    assert "`config.changed_during_run`: `sinsekvo/config.yaml` changed under the run" in text
    assert "Nothing was recorded and the run cannot go on" in text
    assert "refused with the same code again, do not try a third time" in text


def test_approval_rule(text: str) -> None:
    assert "| `approvedDigest` equals `currentDigest` | Nothing. The approval is reused" in text
    assert "the developer invoked apply for exactly this plan" in text
    assert "If the command refuses, with whatever exit code, report its code and message" in text
    assert "without a question: the invocation authorizes the reviewed revision" in text
    assert "Ask before the first approval" in text
    assert "approve only after the developer explicitly confirmed" in text
    assert "It is unreviewed. Ask for explicit confirmation first" in text


def test_refusals_and_confirmation_flags(text: str) -> None:
    for code in (
        "`owner.pid_not_found`",
        "`preflight.failed`",
        "`lock.held`",
        "`lock.ownership_ambiguous`",
        "`approval.missing`",
        "`worktree.dirty`",
        "`provenance.changed`",
        "`run.blocked`",
    ):
        assert code in text, code
    assert "Report the holder and stop" in text
    assert "Only after their confirmation, start again with `--take-over-lock <lock-id>`" in text
    assert "Start again with `--approve-baseline` only after the developer confirmed" in text
    assert "`--acknowledge-provenance <digest>`" in text
    assert "Never work around one" in text
    assert "`runId` is `null`: the plan is already completed" in text


def test_the_command_line_decides_every_step(text: str) -> None:
    for member in (
        "`attemptOpen`",
        "`evidencePath`",
        "`failedVerification`",
        "`reportPath`",
        "`stateRevision`",
        "`worker`",
    ):
        assert member in text, member
    assert "do not send `started` again" in text
    assert "You keep no counter and no stage order of your own" in text
    assert "You never do a stage's work yourself and you never decide what comes next" in text
    assert "Do not edit `plan.md`, least of all a completion line" in text
    assert "Do not edit `state.json`, `events.jsonl` or the lock" in text


def test_delegation(text: str) -> None:
    assert "through your host's native subagent mechanism, one worker at a time" in text
    for worker in WORKERS.values():
        assert f"`{worker}`" in text, worker
    assert "always use the name from `run next`" in text
    assert "do not choose or override a model when you delegate" in text
    assert "Context (the output of `sinsekvo run context`, verbatim):" in text
    assert "Exploration: none, or: the findings of this item's exploration are in" in text
    assert "the `evidence.path` of the item's passed `explore` attempt" in text
    assert "do not paraphrase the prompt" in text
    assert "Never include the run token" in text
    for stage in ("explore", "propose", "apply", "verify", "archive"):
        assert f"| `{stage}` |" in text, stage


def test_block_instead_of_substituting(text: str) -> None:
    assert "### Block instead of substituting" in text
    assert "If the host cannot start the named worker" in text
    assert "the skill of its stage is not installed" in text
    assert "the configured model or effort is unavailable" in text
    assert (
        "Never run the stage in your own context, with your own model, with another worker or "
        "with another skill" in text
    )


def test_inspection_and_outcome(text: str) -> None:
    assert "A worker's report is a claim" in text
    assert "claimed work that the repository does not show is not passed" in text
    assert "`progress.total` is at least 1 and `progress.remaining` is 0" in text
    assert "exactly one archive directory ends in the change ID" in text
    assert "for verify the verifier wrote it and you leave it untouched" in text
    assert "Read the document's `outcome`. Do not edit the file" in text


def test_observed_settings(text: str) -> None:
    assert "Pass an identifier the worker reported as `--observed-model`" in text
    assert "leave the option out: the command line then records the model as unknown" in text
    assert (
        "Pass `--observed-effort` only when a worker reports its effort as a level name of the "
        "same kind as the `effort` of `run next`" in text
    )
    # Defect 2 of the session: the number a host states was passed on and blocked the stage.
    assert "A number, or any other scale a host may state, cannot be compared" in text
    assert "Leave the option out then, and the effort stays unknown" in text
    assert "Never pass the requested `model` or `effort` of `run next` as observed" in text


def test_commands_are_run_one_by_one(text: str) -> None:
    assert "Run every command of this skill as a command of its own, as it is written here" in text
    assert "do not add shell variables, pipes or redirections" in text
    assert "If a chained command is denied, that is not a blocker: run its parts separately" in text


def test_heartbeats_surround_the_delegation(apply: InstructionFile) -> None:
    cycle = apply.body[apply.body.index("## 5. The cycle") :]
    first = cycle.index("1. **Heartbeat.**")
    delegate = cycle.index("5. **Delegate**")
    second = cycle.index("6. **Heartbeat** again")

    assert first < delegate < second


def test_repair_loop(text: str) -> None:
    assert "`run next` offers the `apply` stage of the same item" in text
    assert "pass that path to the apply worker as the findings to repair" in text
    assert "`run next` offers a fresh verification" in text
    assert "Nothing is archived before a verification passed" in text
    assert "When no repair is left, `run next` reports the item as `blocked`" in text
    for other in OTHER_VERIFY_SKILLS:
        assert other not in text


def test_stop_conditions(text: str) -> None:
    for condition in (
        "a requirement that is unresolved or contradictory",
        "a missing credential or permission, or an action the host denied",
        "a major conflict with the existing architecture",
        "changes to files that are unrelated to the item",
        "work that would need more than the item's approved scope",
    ):
        assert condition in text, condition
    assert "Do not start a further stage" in text
    assert "the developer asked you to stop" in text
    # Defect 6 of the session: an undecided edge case is an assumption, not a stop condition.
    assert "These conditions are about material things" in text
    assert "is not one of them: record it as a `minor` finding in the evidence and go on" in text
    assert "`scopeConflicts` holds only conflicts that stop the item" in text


def test_nothing_is_bypassed_or_rolled_back(apply: InstructionFile, text: str) -> None:
    assert "Do not skip a test, a validation, a specification merge or an approval" in text
    assert "never pass `--skip-specs` or `--no-validate` to OpenSpec" in text
    assert (
        "never reset, clean, check out, stash, rebase or otherwise roll back the worktree" in text
    )
    assert "Partially finished work stays where it is" in text
    git = [words.split() for words in code_texts(apply.body) if words.startswith("git ")]
    assert git
    assert {command[1] for command in git} <= READ_ONLY_GIT
    assert "Use Git only to look" in text


def test_final_stage_and_report(apply: InstructionFile, text: str) -> None:
    headings = (
        "## Approved revision",
        "## Outcomes",
        "## OpenSpec archives",
        "## Check results",
        "## Criterion coverage",
        "## Deviations",
        "## Unresolved risks",
        "## Alternative verification evidence",
    )

    positions = [apply.body.index(f"| `{heading}` |") for heading in headings]

    assert positions == sorted(positions)
    assert "**Write `report.md`** at the `reportPath` of the context before you close" in text
    assert "no unfiltered command output, no secrets, no run token" in text
    assert "Only an initiative whose final verification the command line accepted" in text
    assert "`planStatus` is `completed`, or `archived` when the configuration archives" in text
    assert "corrective work needs a new item in a revised, newly approved plan" in text
    assert "archived changes are never reopened" in text


def test_the_run_is_always_ended(apply: InstructionFile, text: str) -> None:
    assert "sinsekvo run release <plan-id> --run-id <run-id> --run-token <run-token>" in apply.body
    assert "sinsekvo run pause <plan-id> --run-id <run-id> --run-token <run-token>" in apply.body
    assert "so that the repository lock is never left behind" in text
    assert "that invoking apply again continues from there" in text


def test_run_credentials_stay_in_the_session(text: str) -> None:
    assert "pass them explicitly on every command that takes them" in text
    assert "never write it to a file, to evidence, to `report.md` or into a delegation" in text
    assert "restate the plan ID, the run ID and the token" in text


def test_host_notes(apply: InstructionFile, text: str) -> None:
    notes = normalized(apply.body[apply.body.index("## Host notes") :])

    assert "**Claude Code.** Delegate with the Agent tool" in notes
    assert 'ps -o pid=,comm= -p "$PPID"' in notes
    assert "Pass that number, written out as digits, as `--owner-pid`" in notes
    assert "**Codex.** Codex is not yet supported" in notes
    assert "$PPID" not in text.replace(notes, "")


def test_owner_lookup_is_one_exact_command_and_its_denial_is_reported(
    apply: InstructionFile,
) -> None:
    """Defect 1 of the session: the lookup was denied and the owner silently left out."""
    notes = apply.body[apply.body.index("## Host notes") :]
    text = normalized(notes)
    lookups = [fence.content for fence in fences(notes) if fence.info == "bash"]

    assert lookups == ['ps -o pid=,comm= -p "$PPID"\n']
    assert "with exactly this command, character for character and as a command of its own" in text
    assert "Do not put a shell variable into any other command" in text
    assert (
        "the host does not match a command that contains one against the developer's permission "
        "rules" in text
    )
    assert "If the host denies this command" in text
    assert "do not look for the process in another way" in text
    assert "Start the run without `--owner-pid`, and tell the developer what that means" in text
    assert "will ask them to confirm the takeover" in text


def test_evidence_examples_of_the_four_parent_kinds(apply: InstructionFile) -> None:
    examples = [
        parse_evidence(raw, f"sinsekvo-apply example {number}")
        for number, (raw, _) in enumerate(evidence_examples(apply.body), 1)
    ]

    assert [(example.kind, example.stage) for example in examples] == [
        ("exploration", "explore"),
        ("proposal", "propose"),
        ("implementation", "apply"),
        ("archive", "archive"),
    ]
    assert [example.outcome for example in examples] == ["passed", "passed", "passed", "blocked"]
    for example in examples[:3]:
        assert example.blocking_findings() == []
    assert examples[3].blocking_findings()
    assert all(example.item_id == "001" for example in examples)

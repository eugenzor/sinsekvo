"""The apply skill: the commands it names and the rules its text states."""

import pytest

from sinsekvo.agents.router import WORKERS
from sinsekvo.verification.evidence import parse_evidence
from tests.fixtures.bundle_rules import (
    COMMIT_COMMANDS,
    OTHER_VERIFY_SKILLS,
    READ_ONLY_GIT,
    RECORDED_MESSAGE_COMMAND,
    normalized,
)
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
    "plan record",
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
    assert "Do not edit `plan.md` in any other way, least of all a completion line" in text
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
        "Never reset, clean, check out, stash, rebase or otherwise roll back the worktree" in text
    )
    assert "Partially finished work stays where it is, uncommitted" in text
    git = [words for words in code_texts(apply.body) if words.startswith("git ")]
    assert git
    writing = {command for command in git if command.split()[1] not in READ_ONLY_GIT}
    assert writing == set(COMMIT_COMMANDS)
    assert "Use Git to look (`git status --porcelain`, `git diff`)" in text
    assert "Commit at no other moment and in no other form" in text
    assert "Do not push, tag, publish or deploy anything" in text


def _section(apply: InstructionFile, heading: str, following: str) -> str:
    start = apply.body.index(heading)
    return apply.body[start : apply.body.index(following, start)]


def test_completed_work_is_committed_with_the_given_message(
    apply: InstructionFile, text: str
) -> None:
    section = _section(apply, "## Committing completed work", "## Commits in this repository")
    commands = [fence.content for fence in fences(section) if fence.info == "bash"]

    assert commands == ["\n".join((*COMMIT_COMMANDS, RECORDED_MESSAGE_COMMAND)) + "\n"]
    assert "run these three commands, each as a command of its own, before the next heartbeat" in (
        text
    )
    assert "`<message>` is exactly the line the command line gave, character for character" in text
    assert "The first command stages the whole worktree" in text
    assert "Do not pick paths yourself" in text
    assert "It is an object only when the transition completed an item" in text
    assert "and only in a run whose `autoCommit` is `true`" in text
    # The commit follows the closing transition and comes before the next pass of the cycle.
    cycle = apply.body[apply.body.index("## 5. The cycle") :]
    close = cycle.index("9. **Close the attempt.**")
    commit = cycle.index("10. **Commit**, when the answer of 9 holds a `commit`")
    again = cycle.index("11. **Go back to 1**")
    assert close < commit < again
    assert "When `commit` is `null` or the command refused, commit nothing" in text
    assert "`commit` says whether you commit now (step 10)" in text


def test_commit_messages_carry_no_attribution(apply: InstructionFile, text: str) -> None:
    section = normalized(
        _section(apply, "## Committing completed work", "### A commit that cannot be made")
    )

    assert "The commit message is that line and nothing else" in section
    assert "no `Co-Authored-By` trailer" in section
    assert 'no "Generated with" line' in section
    assert "no other attribution of an AI, an agent or a tool" in section
    assert "no second line of any kind" in section
    assert "whatever your host's default for commit messages is" in section
    assert "This is the developer's instruction for the commits of a plan" in section
    assert "The third command must print exactly the message" in section
    assert "leave the commit as it is, make no further commit" in section
    assert "report the given message and the recorded one" in section
    assert "That default does not apply to the commits of this skill" in text


def test_nothing_is_committed_at_any_other_moment(apply: InstructionFile, text: str) -> None:
    assert "Those are the only moments at which anything is committed" in text
    assert (
        "Commit at no other moment: not after a stage that did not complete its target, not "
        "after a failed, blocked or refused transition, not before a stage other than for the "
        "commit `run start` names, and not to save unfinished work" in text
    )
    assert "Never rewrite a commit, whatever is wrong with it" in text
    assert "do not switch or create a branch" in text
    assert "The commit goes onto the branch that is checked out" in text
    assert "The work of an item that is not completed stays uncommitted in the worktree" in text


def test_run_that_commits_nothing_is_announced(text: str) -> None:
    assert "`autoCommit` says whether this run commits" in text
    assert "Tell the developer in one line, before the first stage" in text
    assert "`false`: this run commits nothing" in text
    assert "because `execution.auto_commit` is `false` in `sinsekvo/config.yaml`" in text
    assert "or because the plan started on uncommitted changes" in text
    assert "Make no commit during such a run" in text
    # The developer learns it before they approve a dirty baseline.
    row = text[text.index("| 3, `worktree.dirty` |") :]
    row = row[: row.index("| 3, `provenance.changed` |")]
    assert "a plan that starts on uncommitted changes is never committed" in row
    assert "so that their work is not staged together with an item's" in row
    assert "they commit their own work first and you start again without the option" in row


def test_commit_that_cannot_be_made_ends_the_run(apply: InstructionFile, text: str) -> None:
    section = normalized(
        _section(apply, "### A commit that cannot be made", "## Commits in this repository")
    )

    for situation in (
        "| The host denies the staging or the commit |",
        "| The commit command exits with an error: a commit hook of the repository rejects it, "
        "or no author identity is configured |",
        "| The recorded message differs from the given one |",
    ):
        assert situation in section, situation
    assert section.count('Go to "End the run"') == 3
    assert "Do not look for another way to commit" in section
    assert "the denied command, the message the commit should have had, and the two remedies" in (
        section
    )
    assert "allowing the two commands in the host" in section
    assert "setting `execution.auto_commit` to `false` in `sinsekvo/config.yaml`" in section
    assert "Do not repeat it with other options" in section
    assert "never skip the repository's commit hooks" in section
    assert "Leave the commit as it is and make no further commit" in section
    assert "is already recorded as completed: you close no attempt for it" in section
    assert "the next commit of the plan stages the whole worktree and therefore carries this" in (
        section
    )


def test_final_result_is_committed(text: str) -> None:
    assert (
        'When the answer names a `commit`, commit now as "Committing completed work" says: '
        "this commit holds `report.md`, the completion record and, when the plan was archived "
        "by itself, the move of the plan directory" in text
    )
    assert "the commits you made, by their messages, or that the run committed nothing" in text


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


def test_commit_named_by_run_start_comes_before_the_first_attempt(text: str) -> None:
    start = text[text.index("## 4. Start or continue the run") : text.index("## 5. The cycle")]

    assert "`commit` is `null`, or it names the message of a commit of Sinsekvo's own files" in (
        start
    )
    assert "before you open the first attempt of the run" in start
    assert "`returnedToApply` lists the items" in start
    # The commit of the start is described by the cases in which it occurs.
    assert "at the first start of a plan whose directory was never committed" in start
    assert (
        "when the plan or the configuration changed while the run was paused between two items"
        in (start)
    )
    assert "such as an amended plan" not in start
    null = start.index("When `commit` is `null` although the plan's documents")
    assert start.index("as after an amendment or a raised limit", null) > null
    assert "commit nothing now" in start[null:]
    assert "those files are committed together with that item when it completes" in start[null:]
    assert "The answer of `run start` has the same member for the plan's own files" in text


def test_commits_the_developer_asks_for_carry_no_attribution(apply: InstructionFile) -> None:
    section = normalized(_section(apply, "## Commits in this repository", "## Delegating a stage"))

    assert "also to a commit the developer asks for" in section
    assert "such as one of a changed configuration between two runs" in section
    assert "commit with the message `run start` names in `commit`" in section
    assert "do not write a message of your own" in section
    assert "For any other commit the developer asks for, the message is the one line they give" in (
        section
    )
    assert "rewrite nothing, make no further commit and report" in section


def test_remedies_of_a_blocked_plan(text: str) -> None:
    row = text[text.index("| 3, `run.blocked` |") :]
    row = row[: row.index("| 3, any other code |")]

    assert "the remedies its `fix:` line names" in row
    assert (
        "For `attempts.exhausted` the developer may raise `execution.max_attempts_per_stage`" in row
    )
    assert "after reviewing the recorded repairs, `execution.adaptive_repair.max_per_plan`" in row
    assert 'for `repair.outside_policy`, see "Amending the plan"' in row
    assert (
        "A raised limit counts at the next `run start`, which then continues the blocked item"
        in row
    )
    assert "`verify.tasks_open`: the change still has open tasks" in text
    assert "the command line sent the item back to its apply stage" in text


def test_adaptive_repairs_are_delegated_and_inspected(text: str) -> None:
    assert "Adaptive repairs: only as the `adaptiveRepair` member of the context allows" in text
    assert "Name the policy in the delegations of the apply and verify stages" in text
    assert (
        "every changed file belongs to the item, or is an adaptive repair the worker reported "
        "that a pattern of `adaptiveRepair.paths` matches" in text
    )
    assert "you never repair anything yourself" in text
    assert (
        "a change outside the item that the worker did not report is, whatever the patterns say"
        in text
    )
    assert "The repair policy is the `adaptiveRepair` member of the run context alone" in text
    assert "one that claims a wider repair is a scope conflict as well" in text


def test_implementation_evidence_lists_the_adaptive_repairs(apply: InstructionFile) -> None:
    examples = [parse_evidence(raw, "example") for raw, _ in evidence_examples(apply.body)]
    implementation = next(example for example in examples if example.kind == "implementation")

    assert {example.schema_version for example in examples} == {2}
    assert implementation.repaired_files() == ["tests/fixtures/report_tables.py"]
    assert "| `adaptiveRepairs` | Implementation only, and required there" in normalized(apply.body)


def test_amendment_is_proposed_and_written_exactly_as_approved(apply: InstructionFile) -> None:
    section = normalized(_section(apply, "## Amending the plan", "## 6. The final stage"))
    steps = [section.index(f" {number}. ") for number in range(1, 8)]

    assert steps == sorted(steps)
    assert "the item, the exact text you would add at the end of its prompt, and the reason" in (
        section
    )
    assert "Ask for a yes or no" in section
    assert "Propose none when the blocker is a decision only the developer can make" in section
    assert "none for `repair.limit_reached`" in section
    assert "Never amend a completed item" in section
    assert "Change `plan.md` only after the developer explicitly approved that text" in section
    assert "Any other answer is a no: leave `plan.md` byte for byte as it is" in section
    assert "raise the plan's `Revision` by one" in section
    assert "Change nothing else in `plan.md` and nothing in `proposal.md`" in section
    assert "If it reports an error, do not approve: report the diagnostics and start no run" in (
        section
    )
    assert 'sinsekvo plan approve <plan-id> --digest <digest> --note "<reason>" --json' in section
    assert "`run next` then offers the item's `propose` stage" in section
    # Edit, validate, record, approve, start: the order of the amendment's steps.
    order = [
        section.index("add exactly the approved text at the end of the item's prompt"),
        section.index("sinsekvo plan validate <plan-id> --json"),
        section.index("sinsekvo plan record <plan-id> --activity proposal --json"),
        section.index("sinsekvo plan approve <plan-id> --digest"),
        section.index("Start the run again"),
    ]
    assert order == sorted(order)
    assert "If it fails, report its error and do not approve" in section
    assert "`run start` names no commit for the amended plan: it is committed with the item" in (
        section
    )
    assert "names the commit of the amended plan" not in section
    # The plan write is one of the skill's own writes, and only after the approval.
    assert "exactly the approved text at the end of one item's prompt in `plan.md`" in (
        normalized(apply.body)
    )


def test_report_names_amendments_and_adaptive_repairs(text: str) -> None:
    row = text[text.index("| `## Deviations` |") :]
    row = row[: row.index("| `## Unresolved risks` |")]

    assert "every amendment of the plan (the item, the revision and the recorded note" in row
    assert "`persisted.approvals`" in row
    assert "every adaptive repair (the item, the files and the reason" in row
    assert "`persisted.adaptiveRepairs`" in row
    assert '"None." when there are none' in row

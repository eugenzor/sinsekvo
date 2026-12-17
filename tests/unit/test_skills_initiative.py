"""The explore, propose, status and archive skills: what their text makes an agent do."""

from pathlib import Path

import pytest

from sinsekvo.core.paths import ProjectLayout
from sinsekvo.plans.service import validate_plan
from tests.fixtures.bundle_rules import (
    COMMIT_COMMANDS,
    READ_ONLY_GIT,
    RECORDED_MESSAGE_COMMAND,
    normalized,
)
from tests.fixtures.instructions import (
    InstructionFile,
    bundled_instructions,
    check_file,
    code_texts,
    fences,
    instruction,
)

MUTATING_COMMANDS = {
    "plan approve",
    "run start",
    "run recover",
    "run transition",
    "run pause",
    "run release",
    "run heartbeat",
    "init",
    "update",
}


def _skill(name: str) -> InstructionFile:
    return instruction(bundled_instructions(), "skill", name)


@pytest.fixture(scope="module")
def explore() -> InstructionFile:
    return _skill("sinsekvo-explore")


@pytest.fixture(scope="module")
def propose() -> InstructionFile:
    return _skill("sinsekvo-propose")


@pytest.fixture(scope="module")
def status() -> InstructionFile:
    return _skill("sinsekvo-status")


@pytest.fixture(scope="module")
def archive() -> InstructionFile:
    return _skill("sinsekvo-archive")


# Explore


def test_explore_names_what_to_examine(explore: InstructionFile) -> None:
    text = normalized(explore.body)

    for source in (
        "the source code",
        "the tests",
        "the existing OpenSpec specifications in `openspec/specs/`",
        "the active OpenSpec changes (`openspec list --json`)",
    ):
        assert source in text, source
    for goal in ("current behavior", "dependencies", "alternatives", "constraints", "risks"):
        assert goal in text, goal


def test_explore_names_the_nine_parts(explore: InstructionFile) -> None:
    parts = (
        "Problem statement",
        "Current state",
        "Target state",
        "Options",
        "Constraints",
        "Affected capabilities",
        "Decisions",
        "Open questions",
        "Evidence references",
    )

    positions = [explore.body.index(f"| {part} |") for part in parts]

    assert positions == sorted(positions)
    assert "these nine parts" in explore.body


def test_explore_writes_only_the_exploration_document(explore: InstructionFile) -> None:
    text = normalized(explore.body)

    assert (
        "You write exactly one file of your own: `sinsekvo/plans/<plan-id>/exploration.md`" in text
    )
    assert "Do not change application code or tests." in text
    assert "Do not create or change an OpenSpec change" in text
    assert "Do not write `plan.md` or `proposal.md`." in text
    assert "leave that plan and its `proposal.md` exactly as they are" in text


def test_explore_plan_identity_and_questions(explore: InstructionFile) -> None:
    text = normalized(explore.body)

    assert "derive a short one from the initiative" in text
    assert "say which ID you used" in text
    assert "Ask the developer only when a decision materially changes the plan" in text
    assert "record it under Decisions as an assumption" in text
    assert "do not wait" in text


def test_explore_commands(explore: InstructionFile) -> None:
    findings = check_file(explore)

    assert findings.problems == []
    assert findings.command_paths == {"list", "plan record"}
    assert "sinsekvo plan record <plan-id> --activity exploration" in explore.body
    assert findings.openspec_paths == {("list",)}


# Propose


def test_propose_names_the_seven_parts_of_the_proposal(propose: InstructionFile) -> None:
    parts = (
        "Why",
        "Scope",
        "Non-goals",
        "Approach",
        "Architecture decisions",
        "Risks",
        "Acceptance criteria",
    )

    positions = [propose.body.index(f"| {part} |") for part in parts]

    assert positions == sorted(positions)
    assert "these seven parts" in propose.body
    assert "Migration, compatibility, security and integration risks" in propose.body


def test_propose_states_the_item_rules(propose: InstructionFile) -> None:
    text = normalized(propose.body)

    for rule in (
        "cohesive: one concern, deliverable as one OpenSpec change",
        "small enough to verify on its own",
        "ordered after everything it depends on",
        "able to complete its own lifecycle",
        "what must change, why, and within which boundaries",
        "Do not split tightly coupled work",
    ):
        assert rule in text, rule


def test_propose_states_the_grammar(propose: InstructionFile) -> None:
    text = normalized(propose.body)

    for element in (
        "`Plan ID`",
        "`Schema version`",
        "`Revision`",
        "`Goal`",
        "`Acceptance criteria`",
        "`Items`",
        "`<item-id> — <title>`",
        "`- [ ] Complete`",
        "`- Change ID: <change-id>`",
        "`- Depends on: none`",
        "`Prompt`",
        "opens with three backticks and `text`",
        "Every item of a new plan starts unchecked",
    ):
        assert element in text, element


def test_propose_keeps_item_criteria_checkable_before_the_archive(
    propose: InstructionFile,
) -> None:
    """Defect 4 of the session: an item criterion about the merged specification blocked Verify."""
    text = normalized(propose.body)

    assert "An item's criteria are judged while its change is still active" in text
    assert "before the archive, which is what merges the change's specifications" in text
    assert (
        "never write an item criterion about a file or a capability in `openspec/specs/`, or "
        "about the archive" in text
    )
    assert "it blocks the item" in text
    assert "The criteria of the initiative are judged at the end, after every archive" in text
    assert "A criterion is read strictly, by workers that look for contradictions" in text
    assert "Criteria of one item must not contradict each other" in text
    (example,) = [fence for fence in fences(propose.body) if fence.info == "markdown"]
    items = example.content[example.content.index("## Items") :]
    assert "openspec/specs" not in items
    assert "archive" not in items.lower()


def test_propose_validates_and_records(propose: InstructionFile) -> None:
    findings = check_file(propose)
    text = normalized(propose.body)

    assert findings.problems == []
    assert findings.command_paths == {"list", "plan validate", "plan record", "status"}
    assert "sinsekvo plan validate <plan-id> --json" in propose.body
    assert "sinsekvo plan record <plan-id> --activity proposal" in propose.body
    assert "repair each one in `plan.md` and validate again" in text
    assert "Never present a plan as ready that is not valid" in text
    assert "say that the plan is not ready to apply" in text
    assert "the approval digest that `plan validate` printed under `digest.value`" in text


def test_propose_discovers_with_and_without_an_exploration(propose: InstructionFile) -> None:
    text = normalized(propose.body)

    assert "When `exploration.md` exists, read it" in text
    assert "carry its decisions into the proposal" in text
    assert "resolve its open questions" in text
    assert "When there is no exploration, perform the discovery yourself before you draft" in text


def test_propose_never_approves_starts_or_edits(propose: InstructionFile) -> None:
    findings = check_file(propose)
    text = normalized(propose.body)

    assert not findings.command_paths & MUTATING_COMMANDS
    assert "Do not approve the plan and do not start a run." in text
    assert "Do not change application code or tests." in text
    assert "Do not create or change an OpenSpec change" in text
    assert "Do not write a JSON plan and do not write prompts to separate files." in text


def test_propose_states_the_revision_rules(propose: InstructionFile) -> None:
    text = normalized(propose.body)

    assert "Never change a completed item" in text
    assert "It stays byte for byte as it is" in text
    assert "Never change the change ID of a started item" in text
    assert "placed after every started item" in text
    assert "Raise `Revision` by one" in text
    assert "must be reviewed and approved again when it is applied" in text


def test_plan_example_of_the_propose_skill_is_valid(
    propose: InstructionFile, tmp_path: Path
) -> None:
    (example,) = [fence for fence in fences(propose.body) if fence.info == "markdown"]
    plan_id = "csv-export"
    layout = ProjectLayout(tmp_path)
    directory = layout.plans_dir / plan_id
    directory.mkdir(parents=True)
    (directory / "plan.md").write_text(example.content, encoding="utf-8")
    (tmp_path / "openspec" / "changes").mkdir(parents=True)

    result = validate_plan(layout, plan_id, openspec_dir=tmp_path / "openspec")

    assert result.diagnostics == ()
    assert result.valid
    assert result.document is not None
    plan = result.document.plan
    assert plan.plan_id == plan_id
    assert [item.checked for item in plan.items] == [False, False]
    assert example.content.count("```text\n") == len(plan.items)
    assert all(item.prompt.strip() for item in plan.items)
    assert plan.items[1].depends_on == ("001",)
    assert [item.change_id for item in plan.items] == [
        f"sv-{plan_id}-001-csv-writer",
        f"sv-{plan_id}-002-download-endpoint",
    ]


# Status


def test_status_runs_only_read_only_commands(status: InstructionFile) -> None:
    findings = check_file(status)
    text = normalized(status.body)

    assert findings.problems == []
    assert findings.command_paths == {"list", "status"}
    assert findings.openspec_paths == set()
    assert "Do not start, continue, pause or release a run" in text
    assert "do not recover or repair anything" in text
    assert "Do not approve or archive a plan." in text
    assert "Do not edit a plan, a completion line" in text


def test_status_explains_the_report(status: InstructionFile) -> None:
    text = normalized(status.body)

    for member in (
        "`planRevision`, `approvedRevision`",
        "`progress`",
        "`items`",
        "`blockers`",
        "`archivedChanges`",
        "`nextAction`",
        "`completedAt`, `archivePath`",
    ):
        assert member in text, member
    assert "with several, show them with their progress and ask which one is meant" in text
    assert "that it can be archived with the archive workflow" in text


def test_status_separates_drift_from_the_records(status: InstructionFile) -> None:
    text = normalized(status.body)

    assert "**Explain what the records state.**" in text
    assert "**Report drift separately.**" in text
    assert "a difference, not progress" in text
    assert "never merge it into the progress" in text
    assert "its `code`" in text
    for action in ("`repair`", "`confirm`", "`review`", "`resolve`"):
        assert f"| {action} |" in text


# Archive


def test_archive_runs_status_and_archive(archive: InstructionFile) -> None:
    findings = check_file(archive)

    assert findings.problems == []
    assert findings.command_paths == {"list", "status", "archive"}
    assert "sinsekvo status <plan-id> --json" in archive.body
    assert "sinsekvo archive <plan-id> --json" in archive.body
    assert findings.openspec_paths == set()


def test_archive_never_moves_or_forces(archive: InstructionFile) -> None:
    text = normalized(archive.body)

    assert (
        "Do not move, copy, rename or delete the plan directory or any file in it yourself" in text
    )
    assert "Do not complete items, run stages, start a run or approve anything" in text
    assert "Do not touch `openspec/changes/archive/`" in text
    assert "do not perform the move by hand" in text


def test_archive_handles_unfinished_and_archived_plans(archive: InstructionFile) -> None:
    text = normalized(archive.body)

    assert "`archived`: the plan was archived before. Report `archivePath` and stop" in text
    assert "anything else: the initiative is not finished" in text
    assert "say that the apply workflow continues it, and stop" in text
    assert "`sinsekvo/archive/YYYY-MM-DD-<plan-id>/`" in text


def test_archive_notes_the_worktree_before_it_archives(archive: InstructionFile) -> None:
    steps = archive.body[archive.body.index("## Steps") :]
    order = [
        steps.index(step)
        for step in (
            "2. **Check it.**",
            "3. **Note the worktree.** Run `git status --porcelain`",
            "4. **Archive it:**",
            "5. **Commit the move**",
            "6. **Report.**",
        )
    ]

    assert order == sorted(order)
    assert "Uncommitted changes that are there now are not the archive's" in normalized(steps)


def test_archive_commits_the_move_only_in_a_clean_worktree(archive: InstructionFile) -> None:
    text = normalized(archive.body)
    step = archive.body[
        archive.body.index("5. **Commit the move**") : archive.body.index(
            "## Commits in this repository"
        )
    ]
    commands = [fence.content for fence in fences(step) if fence.info == "bash"]

    assert commands == ["\n".join((*COMMIT_COMMANDS, RECORDED_MESSAGE_COMMAND)) + "\n"]
    assert "when both hold: the answer's `commit` is not `null`, and step 3 printed nothing" in text
    assert "`<message>` is exactly the line the command line gave in `commit.message`" in text
    assert "In every other case make no commit" in text
    assert "`commit` is `null`: the plan is not committed" in text
    assert "or the command moved nothing" in text
    assert "the worktree held other uncommitted changes, which must not be committed" in text
    assert "Say that the move is left uncommitted, and name the message" in text
    assert "whether the move was committed, with the message, or is left uncommitted and why" in (
        text
    )
    git = [words for words in code_texts(archive.body) if words.startswith("git ")]
    writing = {command for command in git if command.split()[1] not in READ_ONLY_GIT}
    assert writing == set(COMMIT_COMMANDS)
    assert "Commit at no other moment and in no other form" in text
    assert "do not push, tag or publish anything" in text


def test_archive_commit_carries_no_attribution_and_is_checked(archive: InstructionFile) -> None:
    text = normalized(archive.body)

    assert "The commit message is that line and nothing else" in text
    assert "no `Co-Authored-By` trailer" in text
    assert 'no "Generated with" line' in text
    assert "no other attribution of an AI, an agent or a tool" in text
    assert "whatever your host's default for commit messages is" in text
    assert "The third command must print exactly the message" in text
    assert "leave the commit as it is, make no further commit" in text
    assert "If the host denies the staging or the commit, do not look for another way" in text
    assert "do not repeat it with other options and never skip the repository's commit hooks" in (
        text
    )
    assert "Never rewrite a commit, and do not switch or create a branch" in text


def test_status_and_archive_name_no_starting_or_approving_command(
    status: InstructionFile, archive: InstructionFile
) -> None:
    for skill in (status, archive):
        assert not check_file(skill).command_paths & MUTATING_COMMANDS, skill.name

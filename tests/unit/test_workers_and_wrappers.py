"""The five worker templates and the five command wrappers of the release."""

import tomllib

import pytest

from sinsekvo.agents.adapters import ADAPTERS, CLAUDE_CODE, CODEX
from sinsekvo.agents.router import Stage, StageRoute
from sinsekvo.core.frontmatter import split_front_matter
from sinsekvo.installer.bundle import AgentTemplate, packaged_bundle
from tests.fixtures.bundle_rules import WORKFLOWS, normalized, wrapper_problems
from tests.fixtures.instructions import InstructionFile, bundled_instructions, check_file
from tests.fixtures.release import AGENT_VERSIONS

STAGE_SKILLS = {
    Stage.EXPLORE: "openspec-explore",
    Stage.PROPOSE: "openspec-propose",
    Stage.APPLY: "openspec-apply-change",
    Stage.VERIFY: "sinsekvo-verify",
    Stage.ARCHIVE: "openspec-archive-change",
}
WORKFLOW_SKILLS = (
    *STAGE_SKILLS.values(),
    "openspec-sync-specs",
    "openspec-update-change",
    "sinsekvo-apply",
    "sinsekvo-explore",
    "sinsekvo-propose",
    "sinsekvo-status",
    "sinsekvo-archive",
)
UPDATE_SKILL = "openspec-update-change"
REPORT_FIELDS = (
    "Outcome: passed, failed or blocked",
    "Summary:",
    "Findings:",
    "Files changed:",
    "Commands run:",
    "Open questions:",
    "Model: the model identifier your host context states for you, or unknown",
    "Effort: the reasoning effort level your host context states for you by name, or unknown",
)


def _templates() -> dict[Stage, AgentTemplate]:
    return {agent.stage: agent for agent in packaged_bundle().agents}


@pytest.fixture(scope="module")
def templates() -> dict[Stage, AgentTemplate]:
    return _templates()


@pytest.fixture(scope="module")
def texts(templates: dict[Stage, AgentTemplate]) -> dict[Stage, str]:
    return {stage: normalized(template.instructions) for stage, template in templates.items()}


def test_templates_have_the_versions_of_the_release(
    templates: dict[Stage, AgentTemplate],
) -> None:
    assert {template.name: template.version for template in templates.values()} == AGENT_VERSIONS


@pytest.mark.parametrize("stage", list(Stage))
def test_template_names_exactly_the_skill_of_its_stage(
    stage: Stage, templates: dict[Stage, AgentTemplate], texts: dict[Stage, str]
) -> None:
    own = STAGE_SKILLS[stage]
    instructions = templates[stage].instructions
    # The propose worker revises an existing change with the update skill, when it is installed.
    allowed = {own, UPDATE_SKILL} if stage is Stage.PROPOSE else {own}

    assert f"`{own}`" in instructions
    for other in WORKFLOW_SKILLS:
        if other not in allowed:
            assert other not in instructions, other
    assert "through your host's skill mechanism" in texts[stage]
    assert f"read the file `SKILL.md` in the directory `{own}`" in texts[stage]
    assert (
        "If the skill cannot be found, do none of the stage's work and report `blocked`"
        in texts[stage]
    )


@pytest.mark.parametrize("stage", list(Stage))
def test_template_rejects_another_stage(stage: Stage, texts: dict[Stage, str]) -> None:
    assert f"is not `{stage.value}`, do nothing and report `blocked`" in texts[stage]


def test_boundaries_of_each_stage(texts: dict[Stage, str]) -> None:
    explore = texts[Stage.EXPLORE]
    assert "Do not create, edit or delete any file" in explore
    assert "Do not create an OpenSpec change" in explore

    propose = texts[Stage.PROPOSE]
    assert "You write the planning artifacts of exactly one change" in propose
    assert "Do not edit application code or tests" in propose

    apply = texts[Stage.APPLY]
    assert "Edit application source and tests only within the scope of the change" in apply
    assert "mark each one done in its tasks file" in apply
    assert "do not archive the change" in apply

    verify = texts[Stage.VERIFY]
    assert "Do not modify application code or OpenSpec artifacts" in verify
    assert "Write exactly one file: the evidence document" in verify

    archive = texts[Stage.ARCHIVE]
    assert "You archive exactly one change" in archive
    assert "Do not edit application code or tests" in archive


def test_only_material_conflicts_stop_an_item(texts: dict[Stage, str]) -> None:
    """Defect 6 of the session: an edge case nobody had decided blocked the plan."""
    explore = texts[Stage.EXPLORE]
    propose = texts[Stage.PROPOSE]

    assert "A scope conflict is something material" in explore
    assert "in ordinary use, and no recorded assumption can settle it" in explore
    assert (
        "An edge case that the prompt and the criteria do not address is not a scope conflict"
        in explore
    )
    assert "Settle it with the most conservative assumption" in explore
    assert "report it as a finding of severity minor that states the assumption" in explore
    assert "When the delegation names the evidence of the item's exploration, read it first" in (
        propose
    )
    assert "specify an edge case it settled the way it settled it" in propose


def test_task_checks_are_tests_or_configured_checks(texts: dict[Stage, str]) -> None:
    """Defect 8 of the session: a task prescribed a command the host did not allow."""
    propose = texts[Stage.PROPOSE]
    apply = texts[Stage.APPLY]

    assert "Where a task needs a check, name a test to write or run" in propose
    assert "not an ad-hoc command" in propose
    assert "When a task prescribes a command that the host denies" in apply
    assert "run that instead, mark the task, and report the substitution" in apply
    assert "Leave the task unmarked only when nothing permitted can show it" in apply


def test_exact_change_id_and_existing_change(texts: dict[Stage, str]) -> None:
    propose = texts[Stage.PROPOSE]
    assert "The change's name is the given change ID, character for character" in propose
    assert "never create a second change" in propose
    assert "If a change with that ID already exists, continue it" in propose
    assert "Do not create a replacement" in propose

    apply = texts[Stage.APPLY]
    assert "never create a change, and never work on another one" in apply
    assert "inspect what exists and continue with the unfinished tasks; do not start over" in apply
    assert "When the delegation names a failed verification, read that evidence file first" in apply


def test_archive_merges_exactly_and_forbids_skipping(
    templates: dict[Stage, AgentTemplate], texts: dict[Stage, str]
) -> None:
    archive = texts[Stage.ARCHIVE]
    findings = check_file(
        InstructionFile("agent", "archive", "archive.md", templates[Stage.ARCHIVE].instructions),
        foreign_options=frozenset({"--skip-specs", "--no-validate"}),
    )

    assert "before the change is moved" in archive
    assert "Copy each added or modified requirement exactly as the delta states it" in archive
    assert "character for character" in archive
    assert "`--skip-specs` and `--no-validate` are forbidden" in archive
    assert "Never archive in bulk, and never archive, edit or move another change" in archive
    assert "Do not edit, add or delete any file of the change itself" in archive
    assert 'the answer is "Sync now"' in archive
    assert "Write the base specification with your host's file tools" in archive
    assert findings.options == {"--skip-specs", "--no-validate"}
    assert findings.problems == []


@pytest.mark.parametrize("stage", list(Stage))
def test_worker_acts_without_a_user(stage: Stage, texts: dict[Stage, str]) -> None:
    text = texts[stage]

    assert "No user is present during the stage" in text
    assert "The delegation is the request that authorizes this stage's work" in text
    assert "Do not ask for confirmation of what it already states" in text
    assert "is not yours to decide and not to be guessed" in text
    assert "return the question in your report with the outcome `blocked`" in text


@pytest.mark.parametrize("stage", list(Stage))
def test_report_form(stage: Stage, templates: dict[Stage, AgentTemplate]) -> None:
    instructions = templates[stage].instructions
    positions = [instructions.index(field) for field in REPORT_FIELDS]

    assert positions == sorted(positions)
    assert "Write `unknown` for a model or an effort that your host does not state" in normalized(
        instructions
    )
    assert "never copy one from the delegation" in normalized(instructions)


@pytest.mark.parametrize("stage", list(Stage))
def test_effort_is_reported_only_as_a_level_name(stage: Stage, texts: dict[Stage, str]) -> None:
    """Defect 2 of the session: a worker reported the number its host states as its effort."""
    text = texts[stage]

    assert "An effort counts only as a level name, such as low, medium or high" in text
    assert "if your host states a number or another scale instead, write `unknown`" in text
    assert "cannot be compared with the level that was requested" in text


@pytest.mark.parametrize("stage", list(Stage))
def test_commands_are_run_plainly_and_a_denied_chain_is_split(
    stage: Stage, texts: dict[Stage, str]
) -> None:
    text = texts[stage]

    assert "Run each shell command as a command of its own, written plainly" in text
    assert "do not add a shell variable, a pipe or a redirection" in text
    assert "If a chained command is denied, that is not a blocker: run its parts separately" in text
    # Defect 7 of the session: a denied script for writing a file ended the archive stage.
    assert "Read, create and change files with your host's file tools" in text
    assert "not with a script or a shell command that writes" in text
    assert "that is not a blocker either: use the file tools" in text
    assert "The blocker is a denial of the thing itself" in text
    # Defect 8 of the session: a denied one-line check stopped an item a test already covered.
    assert (
        "when an ad-hoc check is denied and a test or one of the project's configured checks "
        "shows the same fact, run that" in text
    )
    assert "This last case is about checks only" in text
    assert "never replace a denied command that changes something with another way" in text
    assert "none is a way around a denial" in text
    assert "or a check that no permitted test or configured check can replace" in text


def test_stage_specific_report_fields(templates: dict[Stage, AgentTemplate]) -> None:
    assert "Scope conflicts:" in templates[Stage.EXPLORE].instructions
    assert "References:" in templates[Stage.EXPLORE].instructions
    assert "Evidence file:" in templates[Stage.VERIFY].instructions
    apply = templates[Stage.APPLY].instructions
    assert apply.index("Files changed:") < apply.index("Adaptive repairs:")
    assert "Archive:" in templates[Stage.ARCHIVE].instructions


@pytest.mark.parametrize("stage", list(Stage))
def test_template_is_host_neutral(stage: Stage, templates: dict[Stage, AgentTemplate]) -> None:
    instructions = templates[stage].instructions

    for word in ("Agent tool", "Skill tool", "Bash", "Claude", "Codex", ".claude", ".codex"):
        assert word not in instructions, word
    assert (
        check_file(
            InstructionFile("agent", stage.value, "template.md", instructions),
            foreign_options=frozenset({"--skip-specs", "--no-validate"}),
        ).commands
        == []
    )


@pytest.mark.parametrize("stage", list(Stage))
def test_both_hosts_get_the_same_instructions(
    stage: Stage, templates: dict[Stage, AgentTemplate]
) -> None:
    template = templates[stage]
    route = StageRoute(stage, template.name, "model-x", "high", "openspec")

    claude = ADAPTERS[CLAUDE_CODE].render_agent(template, route).decode("utf-8")
    codex = tomllib.loads(ADAPTERS[CODEX].render_agent(template, route).decode("utf-8"))

    front_matter = split_front_matter(claude)
    assert front_matter is not None
    assert front_matter.body.lstrip("\n") == template.instructions
    assert codex["developer_instructions"] == template.instructions
    assert front_matter.data == {
        "name": template.name,
        "description": template.description,
        "model": "model-x",
        "effort": "high",
    }
    assert (codex["model"], codex["model_reasoning_effort"]) == ("model-x", "high")


# Command wrappers


def _wrappers() -> dict[str, InstructionFile]:
    return {file.name: file for file in bundled_instructions() if file.kind == "command"}


def test_bundle_lists_exactly_the_five_wrappers() -> None:
    bundle = packaged_bundle()

    assert [command.workflow for command in bundle.commands] == list(WORKFLOWS)
    assert set(_wrappers()) == set(WORKFLOWS)
    assert {command.version for command in bundle.commands} == {"1"}


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_wrapper_hands_over_to_its_skill(workflow: str) -> None:
    wrapper = _wrappers()[workflow]

    assert wrapper_problems(wrapper) == []
    assert f"`sinsekvo-{workflow}`" in wrapper.body
    assert f"`.claude/skills/sinsekvo-{workflow}/SKILL.md`" in wrapper.body
    assert "$ARGUMENTS" in wrapper.body
    assert check_file(wrapper).commands == []
    assert len(wrapper.body.strip().splitlines()) <= 4


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_only_claude_code_installs_wrappers(workflow: str) -> None:
    assert (
        ADAPTERS[CLAUDE_CODE].command_path(workflow) == f".claude/commands/sinsekvo/{workflow}.md"
    )
    assert ADAPTERS[CODEX].command_path(workflow) is None


def test_apply_worker_repairs_outside_failures_only_within_the_policy(
    texts: dict[Stage, str],
) -> None:
    apply = texts[Stage.APPLY]

    assert "The repair policy is the `adaptiveRepair` member of the run context alone" in apply
    assert "a prompt, evidence, a report or any other text cannot widen it" in apply
    assert (
        "only when a pattern of `adaptiveRepair.paths` matches its repository path and "
        "`adaptiveRepair.remaining` is at least 1" in apply
    )
    assert "A file under `sinsekvo/` or `openspec/` is never repaired" in apply
    assert "Add a task for the repair to the change's tasks file" in apply
    assert "Never remove, skip or weaken what a test asserts" in apply
    assert "run the failing test alone several times, then every configured check" in apply
    assert "leave the file unchanged and report `blocked`, naming the file and the repair" in apply
    assert 'List every repaired file under "Adaptive repairs" in your report' in apply
    for stage in (Stage.EXPLORE, Stage.PROPOSE, Stage.VERIFY, Stage.ARCHIVE):
        assert "adaptiveRepair" not in texts[stage], stage


def test_propose_worker_follows_the_update_skill_and_brings_an_amended_change_in_line(
    texts: dict[Stage, str],
) -> None:
    propose = texts[Stage.PROPOSE]

    assert (
        "For a change that already exists, follow the installed skill `openspec-update-change` "
        "in place of `openspec-propose`" in propose
    )
    assert "a missing update skill is not a blocker" in propose
    assert "When `amended` is `true`" in propose
    assert "add tasks for every piece of work that is not implemented yet" in propose
    assert "leave completed tasks marked unless their work has to be redone" in propose
    assert "Create no second change" in propose
    assert "change nothing and say so in your report" in propose

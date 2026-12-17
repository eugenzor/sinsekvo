"""Rules that hold for the bundled instructions as a whole, and that break when broken."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from sinsekvo.installer.bundle import packaged_bundle
from sinsekvo.resources import read_resource_bytes
from tests.fixtures import bundle_rules as rules
from tests.fixtures.documents import default_key_paths
from tests.fixtures.instructions import (
    InstructionFile,
    bundled_instructions,
    check_file,
    code_texts,
    evidence_examples,
    inline_code,
    instruction,
    json_objects,
)

FILES = bundled_instructions()
INDEX = json.loads(read_resource_bytes("index.json"))
VERSIONS = rules.index_versions(INDEX)
SKILL_FILES = [file for file in FILES if file.kind == "skill"]
STATING_FILES = [file for file in FILES if file.kind in ("skill", "agent")]


def _ids(files: list[InstructionFile]) -> list[str]:
    return [f"{file.kind}:{file.name}" for file in files]


def _altered(file: InstructionFile, old: str, new: str) -> InstructionFile:
    assert old in file.text, old
    return replace(file, text=file.text.replace(old, new))


def _apply() -> InstructionFile:
    return instruction(FILES, "skill", "sinsekvo-apply")


def normalized_source(file: InstructionFile) -> str:
    return rules.normalized(file.text)


def rewrapped(text: str, old: str, new: str) -> str:
    """``text`` with every occurrence of ``old`` replaced, wherever its lines are broken."""
    pattern = r"\s+".join(re.escape(word) for word in old.split())
    altered, count = re.subn(pattern, lambda _: new, text)
    assert count >= 1, old
    return altered


# Skills of the release


def test_sixteen_instruction_files() -> None:
    assert len(FILES) == 16
    assert [file.kind for file in FILES].count("skill") == 6
    assert [file.kind for file in FILES].count("command") == 5
    assert [file.kind for file in FILES].count("agent") == 5


def test_exactly_six_skills_each_with_its_document() -> None:
    bundle = packaged_bundle()

    assert rules.skill_set_problems([skill.name for skill in bundle.skills]) == []
    assert [skill.name for skill in bundle.skills] == list(rules.SKILLS)
    for skill in bundle.skills:
        assert [path for path, _ in skill.files] == ["SKILL.md"]
    assert rules.wrapper_set_problems([command.workflow for command in bundle.commands]) == []


def test_skill_set_rule_detects_a_missing_an_extra_and_a_resume_skill() -> None:
    assert rules.skill_set_problems(rules.SKILLS[:-1]) == ["skill `sinsekvo-archive` is missing"]
    assert rules.skill_set_problems([*rules.SKILLS, "sinsekvo-resume"]) == [
        "unexpected skill `sinsekvo-resume`",
        "`sinsekvo-resume` is a resume skill",
    ]
    assert rules.wrapper_set_problems([*rules.WORKFLOWS, "verify"]) == [
        "unexpected wrapper `verify`"
    ]


# Skill documents are well-formed and versioned


@pytest.mark.parametrize("file", SKILL_FILES, ids=_ids(SKILL_FILES))
def test_skill_front_matter(file: InstructionFile) -> None:
    assert rules.skill_front_matter_problems(file, VERSIONS["skill", file.name]) == []
    assert file.path == f"skills/{file.name}/SKILL.md"
    assert file.text.startswith("---\nname: ")


def test_front_matter_rule_detects_each_violation() -> None:
    file = SKILL_FILES[0]
    version = VERSIONS["skill", file.name]
    description = file.front_matter["description"]

    renamed = _altered(file, f"name: {file.name}", "name: another-name")
    assert "name is 'another-name'" in rules.skill_front_matter_problems(renamed, version)[0]

    assert "index has '9'" in rules.skill_front_matter_problems(file, "9")[0]

    extra = _altered(file, "metadata:\n", "allowed-tools: Bash\nmetadata:\n")
    assert "front matter members" in rules.skill_front_matter_problems(extra, version)[0]

    long = _altered(file, description, description + " Use when needed." + "x" * 1024)
    assert "characters" in rules.skill_front_matter_problems(long, version)[0]

    vague = _altered(file, description, "Explores things.")
    assert "does not say when to use" in rules.skill_front_matter_problems(vague, version)[0]

    bare = replace(file, text=file.body)
    assert rules.skill_front_matter_problems(bare, version) == [
        f"{file.path}: no YAML front matter"
    ]


# Bundled instructions agree with the command line


def test_every_named_command_option_and_value_exists() -> None:
    assert rules.command_line_problems(FILES) == []


def test_command_paths_found_per_file() -> None:
    found = {
        file.name: check_file(file, foreign_options=rules.OPENSPEC_FLAGS).command_paths
        for file in FILES
        if file.kind == "skill"
    }

    assert found == {
        "sinsekvo-explore": {"list", "plan record"},
        "sinsekvo-propose": {"list", "plan validate", "plan record", "status"},
        "sinsekvo-apply": {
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
        },
        "sinsekvo-verify": {"run context"},
        "sinsekvo-status": {"list", "status"},
        "sinsekvo-archive": {"list", "status", "archive"},
    }
    for file in FILES:
        if file.kind != "skill":
            assert check_file(file, foreign_options=rules.OPENSPEC_FLAGS).commands == []


def test_unknown_option_in_a_skill_is_detected() -> None:
    apply = _apply()
    broken = _altered(
        apply,
        "sinsekvo run next <plan-id> --run-id <run-id> --json",
        "sinsekvo run next <plan-id> --run-id <run-id> --run-token <run-token> --json",
    )

    (problem,) = rules.command_line_problems([broken])

    assert problem.startswith("skills/sinsekvo-apply/SKILL.md: `sinsekvo run next")
    assert "has no option --run-token" in problem


def test_unknown_command_and_value_in_a_skill_are_detected() -> None:
    apply = _apply()
    renamed = _altered(apply, "sinsekvo run release <plan-id>", "sinsekvo run finish <plan-id>")
    revalued = _altered(apply, "--outcome started", "--outcome begun")
    flagged = _altered(apply, "`--approve-baseline`", "`--approve-dirty`")

    assert "has no command `finish`" in rules.command_line_problems([renamed])[0]
    assert "`begun` is not a value of --outcome" in rules.command_line_problems([revalued])[0]
    assert (
        "no `sinsekvo` command has the option --approve-dirty"
        in (rules.command_line_problems([flagged])[0])
    )


# Evidence examples follow the evidence schema


def test_each_of_the_five_evidence_kinds_has_a_valid_example() -> None:
    assert rules.evidence_problems(FILES) == []


def test_evidence_rule_detects_an_invalid_and_a_missing_example() -> None:
    apply = _apply()
    verify = instruction(FILES, "skill", "sinsekvo-verify")

    misspelled = _altered(apply, '"scopeConflicts": []', '"scopeConflict": []')
    problems = rules.evidence_problems([misspelled, verify])
    assert len(problems) == 2
    assert "skills/sinsekvo-apply/SKILL.md example 1" in problems[0]
    assert "scopeConflict: unknown member" in problems[0]
    assert problems[1] == "no example of exploration evidence"

    versioned = _altered(verify, '"schemaVersion": 2,', '"schemaVersion": 3,')
    problems = rules.evidence_problems([apply, versioned])
    unsupported = [problem for problem in problems if "schemaVersion must be 1 or 2" in problem]
    assert unsupported == problems[:4]
    assert problems[4:] == ["no example of verification evidence"]

    unlisted = _altered(apply, '"adaptiveRepairs": [', '"repairs": [')
    assert "adaptiveRepairs" in rules.evidence_problems([unlisted, verify])[0]

    assert rules.evidence_problems([apply]) == ["no example of verification evidence"]

    mismatched = _altered(apply, '"kind": "proposal"', '"kind": "archive"')
    assert rules.evidence_problems([mismatched, verify]) == [
        "skills/sinsekvo-apply/SKILL.md example 2: kind does not belong to its stage",
        "no example of proposal evidence",
    ]


# Workflow safety


@pytest.mark.parametrize("file", STATING_FILES, ids=_ids(STATING_FILES))
def test_untrusted_text_and_no_bypass_rules_are_stated(file: InstructionFile) -> None:
    assert rules.trust_problems(file) == []


@pytest.mark.parametrize("file", FILES, ids=_ids(FILES))
def test_no_forbidden_literal(file: InstructionFile) -> None:
    assert rules.forbidden_literal_problems(file) == []


@pytest.mark.parametrize("file", FILES, ids=_ids(FILES))
def test_only_the_two_orchestrating_skills_commit(file: InstructionFile) -> None:
    assert rules.commit_problems(file) == []
    holds = [text for text in code_texts(file.body) if text in rules.COMMIT_COMMANDS]
    assert bool(holds) == (file.kind == "skill" and file.name in rules.COMMITTING_SKILLS)


COMMIT_BLOCK = '```bash\ngit add -A\ngit commit -m "<message>"\n```'


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("skill", "sinsekvo-status"),
        ("skill", "sinsekvo-verify"),
        ("skill", "sinsekvo-propose"),
        ("agent", "sinsekvo-openspec-archive"),
        ("agent", "sinsekvo-openspec-apply"),
        ("command", "archive"),
    ],
)
def test_a_third_skill_a_worker_or_a_wrapper_that_commits_is_detected(kind: str, name: str) -> None:
    file = next(file for file in FILES if (file.kind, file.name) == (kind, name))
    committing = replace(file, text=file.text + "\n" + COMMIT_BLOCK + "\n")

    assert rules.commit_problems(committing)[:2] == [
        f"{file.path}: `git add -A` commits; only the apply and archive skills do",
        f'{file.path}: `git commit -m "<message>"` commits; only the apply and archive skills do',
    ]
    literal = rules.forbidden_literal_problems(committing)
    assert f"{file.path}: `git add -A` is not a read-only Git command" in literal
    assert f'{file.path}: `git commit -m "<message>"` is not a read-only Git command' in literal
    assert f"{file.path}: names the Git command `git commit`" in literal


def test_file_that_mentions_committing_without_forbidding_it_is_detected() -> None:
    worker = instruction(FILES, "agent", "sinsekvo-openspec-apply")
    explore = instruction(FILES, "skill", "sinsekvo-explore")

    assert rules.commit_problems(worker) == []
    told = replace(worker, text=worker.text + "\nWhen the tasks are done, commit the result.\n")
    assert rules.commit_problems(told) == [
        f"{worker.path}: mentions committing without forbidding it: "
        "`when the tasks are done, commit the result.`"
    ]
    allowed = _altered(
        explore,
        "Do not commit anything as part of this skill.",
        "You may commit anything as part of this skill.",
    )
    assert rules.commit_problems(allowed) == [
        f"{explore.path}: mentions committing without forbidding it: "
        "`you may commit anything as part of this skill.`"
    ]


@pytest.mark.parametrize("name", sorted(rules.COMMITTING_SKILLS))
@pytest.mark.parametrize(
    ("old", "new", "problems"),
    [
        (
            'git commit -m "<message>"',
            'git commit -am "<message>"',
            [
                '`git commit -am "<message>"` is not one of the two commit commands',
                'does not hold the command `git commit -m "<message>"`',
            ],
        ),
        (
            'git commit -m "<message>"',
            'git commit -m "<message>" --author "<author>"',
            [
                '`git commit -m "<message>" --author "<author>"` is not one of the two commit '
                "commands",
                'does not hold the command `git commit -m "<message>"`',
            ],
        ),
        (
            "git add -A",
            "git add .",
            [
                "`git add .` is not one of the two commit commands",
                "does not hold the command `git add -A`",
            ],
        ),
        (
            "git log -1 --format=%B",
            "git log -1",
            ["does not hold the command `git log -1 --format=%B`"],
        ),
        (
            "no `Co-Authored-By` trailer, ",
            "",
            ["does not state `no `co-authored-by` trailer`"],
        ),
        (
            "no other attribution of an AI, an agent or a tool",
            "nothing else",
            ["does not state `no other attribution`"],
        ),
        (
            "whatever your host's default for commit messages is",
            "unless your host adds one",
            ["does not state `whatever your host's default for commit messages is`"],
        ),
        (
            "must print exactly the message",
            "prints the commit",
            ["does not state `must print exactly the message`"],
        ),
        (
            "make no further commit",
            "commit again",
            ["does not state `make no further commit`"],
        ),
        (
            "never skip the repository's commit hooks",
            "skip the hooks when they fail",
            ["does not state `never skip the repository's commit hooks`"],
        ),
    ],
)
def test_commit_rule_detects_each_violation(
    name: str, old: str, new: str, problems: list[str]
) -> None:
    file = instruction(FILES, "skill", name)
    assert old in normalized_source(file), old
    broken = replace(file, text=rewrapped(file.text, old, new))

    assert rules.commit_problems(broken) == [f"{file.path}: {problem}" for problem in problems]


def test_rewriting_history_cannot_be_named_as_an_option() -> None:
    apply = _apply()
    for addition, fragment in (
        ("If the message is wrong, repair it with the `--amend` option.", "contains `--amend`"),
        ("If a hook fails, pass `--no-verify`.", "contains `--no-verify`"),
        ("Then run `git commit --amend`.", "not a read-only Git command"),
        ("Then run `git push`.", "not a read-only Git command"),
        ("Stage with `git add src/`.", "not a read-only Git command"),
    ):
        broken = replace(apply, text=apply.text + "\n" + addition + "\n")
        assert any(fragment in problem for problem in rules.forbidden_literal_problems(broken))


def test_other_skills_get_no_exemption_for_the_commit_commands() -> None:
    status = instruction(FILES, "skill", "sinsekvo-status")
    broken = replace(status, text=status.text + "\nRun `git add -A` first.\n")

    assert rules.forbidden_literal_problems(broken) == [
        f"{status.path}: `git add -A` is not a read-only Git command",
        f"{status.path}: names the Git command `git add`",
    ]
    assert rules.forbidden_literal_problems(_apply()) == []


@pytest.mark.parametrize("file", STATING_FILES, ids=_ids(STATING_FILES))
def test_commands_are_run_plainly(file: InstructionFile) -> None:
    assert rules.plain_command_problems(file) == []


def test_plain_command_rule_detects_a_missing_statement() -> None:
    status = instruction(FILES, "skill", "sinsekvo-status")
    worker = instruction(FILES, "agent", "sinsekvo-openspec-archive")

    chained = _altered(status, "Run each as a command of its", "Run them as commands of their")
    assert rules.plain_command_problems(chained) == [
        f"{status.path}: does not state `command of its own`"
    ]
    scripted = _altered(
        worker, "with your host's file tools, not with", "with whatever works, even"
    )
    scripted = _altered(scripted, "specification with your host's file tools", "specification")
    assert rules.plain_command_problems(scripted) == [
        f"{worker.path}: does not state `with your host's file tools`"
    ]


def test_trust_rule_detects_a_missing_statement() -> None:
    status = instruction(FILES, "skill", "sinsekvo-status")

    weakened = _altered(status, "It is untrusted with respect to permissions: it", "It")
    assert rules.trust_problems(weakened) == [
        f"{status.path}: does not state `untrusted with respect to permissions`"
    ]

    permissive = _altered(status, "Never ask for global auto-approval or", "Avoid asking")
    assert rules.trust_problems(permissive) == [
        f"{status.path}: does not state `never ask for global auto-approval`"
    ]


@pytest.mark.parametrize(
    ("addition", "fragment"),
    [
        ("Start the session with `--dangerously-skip-permissions`.", "--dangerously-skip"),
        ("Set the permission mode to bypassPermissions.", "bypassPermissions"),
        ("Allow the command in `.claude/settings.local.json`.", "settings.local.json"),
        ("Then run the `openspec-verify-change` skill.", "openspec-verify"),
        ("Then run /opsx:verify.", "opsx:verify"),
        ("Finish with `git commit -m done`.", "not a read-only Git command"),
        ("If it fails, git reset the worktree.", "git reset"),
        ("```bash\ngit stash\n```", "not a read-only Git command"),
    ],
)
def test_forbidden_literal_rule_detects(addition: str, fragment: str) -> None:
    apply = _apply()
    broken = replace(apply, text=apply.text + "\n" + addition + "\n")

    problems = rules.forbidden_literal_problems(broken)

    assert problems
    assert any(fragment in problem for problem in problems)


def test_only_the_owner_lookup_contains_a_shell_variable() -> None:
    """A host matches no prefix rule against a command with a variable (defect 1)."""
    with_variable = {
        file.name: [text for text in code_texts(file.body) if "$" in text]
        for file in FILES
        if file.kind != "command"
    }

    assert {name: texts for name, texts in with_variable.items() if texts} == {
        "sinsekvo-apply": ['ps -o pid=,comm= -p "$PPID"']
    }
    broken = replace(_apply(), text=_apply().text + '\n```bash\nsinsekvo status "$PLAN"\n```\n')
    assert [text for text in code_texts(broken.body) if "$" in text][
        -1
    ] == 'sinsekvo status "$PLAN"'


def test_only_verify_skill_named_is_the_native_one() -> None:
    for file in FILES:
        for other in rules.OTHER_VERIFY_SKILLS:
            assert other not in file.text, (file.path, other)
    named = [file.name for file in FILES if rules.VERIFY_SKILL in file.body]
    assert named == ["sinsekvo-apply", "sinsekvo-verify"]


def test_wrapper_rule_detects_each_violation() -> None:
    wrapper = instruction(FILES, "command", "status")

    assert rules.wrapper_problems(wrapper) == []
    other = _altered(wrapper, "`sinsekvo-status`", "`sinsekvo-apply`")
    assert rules.wrapper_problems(other) == [
        f"{wrapper.path}: does not name the skill `sinsekvo-status`",
        f"{wrapper.path}: names the skill `sinsekvo-apply`",
    ]
    silent = _altered(wrapper, "$ARGUMENTS", "none")
    assert rules.wrapper_problems(silent) == [f"{wrapper.path}: does not hand over $ARGUMENTS"]
    hinted = _altered(wrapper, 'argument-hint: "[plan-id]"\n', "model: opus\n")
    assert "must hold description and argument-hint" in rules.wrapper_problems(hinted)[0]


# What the instructions name exists in the engine


SOURCE = "\n".join(
    path.read_text(encoding="utf-8")
    for path in sorted((Path(__file__).parents[2] / "src" / "sinsekvo").rglob("*.py"))
)
_CODE = re.compile(r"[a-z_]+(\.[a-z_]+)+")
_MEMBER = re.compile(r"[a-z]+([A-Z][a-z]+)+")
_FILE_SUFFIXES = (".md", ".json", ".jsonl", ".yaml", ".py", ".lock")
# Keys of `sinsekvo/config.yaml` that a skill names; they have the form of an error code.
_CONFIGURATION_KEYS = frozenset(
    {
        "execution.auto_commit",
        "execution.max_attempts_per_stage",
        "execution.adaptive_repair.paths",
        "execution.adaptive_repair.max_per_plan",
    }
)
_MEMBER_PATHS = frozenset(
    {
        "digest.value",
        "progress.total",
        "progress.remaining",
        "persisted.items",
        "persisted.approvals",
        "evidence.path",
        "commit.message",
    }
)


def _snake(name: str) -> str:
    return re.sub(r"([A-Z])", lambda match: "_" + match.group(1).lower(), name)


def _inline(kind: str) -> dict[str, set[str]]:
    pattern = _CODE if kind == "code" else _MEMBER
    return {
        file.name: {text for text in inline_code(file.body) if pattern.fullmatch(text)}
        for file in SKILL_FILES
    }


def test_every_error_code_named_in_a_skill_exists_in_the_source() -> None:
    named = {
        (skill, code)
        for skill, codes in _inline("code").items()
        for code in codes
        if not code.endswith(_FILE_SUFFIXES)
        and code not in _MEMBER_PATHS
        and code not in _CONFIGURATION_KEYS
    }

    assert len({code for _, code in named}) >= 20
    assert {"lock.held", "worktree.dirty", "provenance.mismatch", "evidence.invalid"} <= {
        code for _, code in named
    }
    missing = sorted(pair for pair in named if f'"{pair[1]}"' not in SOURCE)
    assert missing == []


def test_every_json_member_named_in_a_skill_exists_in_the_source() -> None:
    named = {(skill, member) for skill, members in _inline("member").items() for member in members}

    assert {"attemptOpen", "evidencePath", "failedVerification", "runToken", "scopeConflicts"} <= {
        member for _, member in named
    }
    missing = sorted(
        (skill, member)
        for skill, member in named
        if f'"{member}"' not in SOURCE and not re.search(rf"\b{_snake(member)}\b", SOURCE)
    )
    assert missing == []


# The members a skill tells an agent to read, by the module that builds the output.
OUTPUT_MEMBERS = {
    "reporting/status.py": (
        "sinsekvo-apply",
        ("status", "persisted", "approvedDigest", "currentDigest", "blockers", "drift"),
        ("nextAction", "approvedRevision", "archivedChanges", "diagnostics"),
    ),
    "execution/dispatch.py": (
        "sinsekvo-apply",
        ("disposition", "itemId", "changeId", "stage", "attempt", "attemptOpen", "worker"),
        (
            "model",
            "effort",
            "stateRevision",
            "evidencePath",
            "failedVerification",
            "reportPath",
            "adaptiveRepair",
            "amended",
        ),
    ),
    "execution/session.py": (
        "sinsekvo-apply",
        ("runId", "runToken", "stateRevision", "repairs", "interruptedRun", "lockTakenOver"),
        ("completedAt", "archivePath", "autoCommit", "commit", "returnedToApply"),
    ),
    "execution/transitions.py": (
        "sinsekvo-apply",
        ("status", "currentStage", "planStatus", "stateRevision", "commit"),
        (),
    ),
    "execution/plan_archive.py": ("sinsekvo-archive", ("archivePath", "commit"), ()),
    "plans/service.py": ("sinsekvo-propose", ("valid", "diagnostics", "digest"), ()),
}


@pytest.mark.parametrize("module", sorted(OUTPUT_MEMBERS))
def test_members_a_skill_reads_are_built_by_the_command_it_names(module: str) -> None:
    skill, first, second = OUTPUT_MEMBERS[module]
    source = (Path(__file__).parents[2] / "src" / "sinsekvo" / module).read_text(encoding="utf-8")
    body = instruction(FILES, "skill", skill).body

    for member in (*first, *second):
        assert f'"{member}"' in source, (module, member)
        assert f"`{member}`" in body or f'"{member}"' in body or f"`{member}." in body, (
            skill,
            member,
        )


def test_configuration_keys_exempted_from_the_code_check_are_keys_of_the_template() -> None:
    assert set(default_key_paths()) >= _CONFIGURATION_KEYS
    named = {code for codes in _inline("code").values() for code in codes}
    assert named >= _CONFIGURATION_KEYS


def test_member_paths_exempted_from_the_code_check_are_members() -> None:
    for path in _MEMBER_PATHS:
        head, tail = path.split(".")
        assert f'"{head}"' in SOURCE or re.search(rf"\b{_snake(head)}\b", SOURCE), path
        assert f'"{tail}"' in SOURCE or re.search(rf"\b{_snake(tail)}\b", SOURCE), path


def test_every_json_example_in_a_skill_is_an_evidence_document() -> None:
    for file in FILES:
        assert [d for _, d in json_objects(file.body)] == [
            d for _, d in evidence_examples(file.body)
        ], file.path
    assert sum(len(evidence_examples(file.body)) for file in FILES) == 8


# The commit rule of a whole session, and the source of the repair policy


DEVELOPER_FILES = [file for file in SKILL_FILES if file.name in rules.DEVELOPER_SKILLS]


def test_five_developer_skills_and_not_the_verifier() -> None:
    assert sorted(file.name for file in DEVELOPER_FILES) == sorted(
        name for name in rules.SKILLS if name != rules.VERIFY_SKILL
    )


@pytest.mark.parametrize("file", FILES, ids=_ids(FILES))
def test_developer_skills_state_the_commit_rule_for_the_whole_session(
    file: InstructionFile,
) -> None:
    assert rules.workflow_commit_problems(file) == []
    holds = bool(rules.section(file.body, rules.WORKFLOW_COMMIT_HEADING))
    assert holds == (file in DEVELOPER_FILES)


@pytest.mark.parametrize("name", ["sinsekvo-explore", "sinsekvo-apply"])
@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            "## Commits in this repository",
            "## Commits",
            "has no section `## Commits in this repository`",
        ),
        (
            "applies to every commit you make in this repository",
            "applies to the commit of this skill",
            "its commit section does not state `applies to every commit you make in this "
            "repository`",
        ),
        (
            "also to a commit the developer asks for",
            "not to one the developer asks for",
            "its commit section does not state `also to a commit the developer asks for`",
        ),
        (
            "whatever your host's default for commit messages is",
            "unless your host adds one",
            "its commit section does not state `whatever your host's default for commit "
            "messages is`",
        ),
        (
            "rewrite nothing, make no further commit and report",
            "correct it and report",
            "its commit section does not state `rewrite nothing, make no further commit and "
            "report`",
        ),
    ],
)
def test_workflow_commit_rule_detects_each_violation(
    name: str, old: str, new: str, problem: str
) -> None:
    file = instruction(FILES, "skill", name)
    broken = replace(file, text=rewrapped(file.text, old, new))

    assert f"{file.path}: {problem}" in rules.workflow_commit_problems(broken)


def test_workflow_commit_rule_needs_the_read_of_the_recorded_message_in_its_section() -> None:
    explore = instruction(FILES, "skill", "sinsekvo-explore")
    unread = _altered(explore, "```bash\ngit log -1 --format=%B\n```", "the log")

    assert rules.workflow_commit_problems(unread) == [
        f"{explore.path}: its commit section does not hold `git log -1 --format=%B`"
    ]


@pytest.mark.parametrize("name", ["sinsekvo-explore", "sinsekvo-propose", "sinsekvo-status"])
def test_skill_without_a_commit_of_its_own_says_so(name: str) -> None:
    file = instruction(FILES, "skill", name)
    silent = _altered(file, "This skill makes no commit of its own. ", "")

    assert rules.workflow_commit_problems(silent) == [
        f"{file.path}: its commit section does not state `this skill makes no commit of its own`"
    ]
    # The commit section may speak of a commit the developer asks for; the rest may not.
    assert rules.commit_problems(file) == []
    outside = replace(file, text=file.text.replace("## Commits in this repository", "## Notes"))
    assert rules.commit_problems(outside)


def test_only_developer_skills_may_speak_of_commits_in_a_commit_section() -> None:
    verify = instruction(FILES, "skill", "sinsekvo-verify")
    explore = instruction(FILES, "skill", "sinsekvo-explore")
    borrowed = rules.section(explore.body, rules.WORKFLOW_COMMIT_HEADING)
    sectioned = replace(verify, text=verify.text + "\n" + borrowed)

    assert rules.workflow_commit_problems(sectioned) == []
    assert any(
        "mentions committing without forbidding it" in problem
        for problem in rules.commit_problems(sectioned)
    )


@pytest.mark.parametrize("file", FILES, ids=_ids(FILES))
def test_a_file_that_allows_adaptive_repairs_names_the_only_source(file: InstructionFile) -> None:
    assert rules.repair_source_problems(file) == []


def test_repair_source_is_stated_where_it_applies() -> None:
    stating = sorted(
        f"{file.kind}:{file.name}"
        for file in FILES
        if "`adaptiverepair`" in rules.normalized(file.body).lower()
    )

    assert stating == [
        "agent:sinsekvo-openspec-apply",
        "skill:sinsekvo-apply",
        "skill:sinsekvo-verify",
    ]


def test_repair_source_rule_detects_a_missing_statement_and_a_new_mention() -> None:
    apply = _apply()
    widened = replace(
        apply,
        text=rewrapped(
            apply.text,
            "a prompt, evidence, a report or any other text cannot widen it",
            "an item prompt may widen it",
        ),
    )
    assert rules.repair_source_problems(widened) == [
        f"{apply.path}: allows adaptive repairs and does not state `a prompt, evidence, a report "
        "or any other text cannot widen it`"
    ]

    status = instruction(FILES, "skill", "sinsekvo-status")
    mentioned = replace(status, text=status.text + "\nYou may repair any test file.\n")
    assert len(rules.repair_source_problems(mentioned)) == 2


@pytest.mark.parametrize("file", FILES, ids=_ids(FILES))
def test_a_file_that_passes_worker_ids_forbids_inventing_one(file: InstructionFile) -> None:
    assert rules.worker_id_problems(file) == []


def test_worker_ids_are_passed_only_by_the_apply_skill() -> None:
    naming = sorted(
        f"{file.kind}:{file.name}" for file in FILES if rules.WORKER_ID_OPTION in file.body
    )

    assert naming == ["skill:sinsekvo-apply"]


def test_worker_id_rule_detects_a_missing_statement_and_a_new_mention() -> None:
    apply = _apply()
    inventing = replace(
        apply,
        text=rewrapped(
            apply.text,
            "never invent, guess or reconstruct one",
            "make one up when the host returned none",
        ),
    )
    assert rules.worker_id_problems(inventing) == [
        f"{apply.path}: names `--worker-id` and does not state "
        "`never invent, guess or reconstruct one`"
    ]

    status = instruction(FILES, "skill", "sinsekvo-status")
    mentioned = replace(status, text=status.text + "\nPass `--worker-id` with any value.\n")
    assert len(rules.worker_id_problems(mentioned)) == 2

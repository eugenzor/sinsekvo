"""The checker of bundled instructions, tried on synthetic documents."""

from tests.fixtures.instructions import (
    check_document,
    code_texts,
    command_tree,
    evidence_examples,
    fences,
    json_objects,
    logical_lines,
)

FILE = "skills/example/SKILL.md"


def _problems(body: str, foreign_options: frozenset[str] = frozenset()) -> list[str]:
    findings = check_document(FILE, body, foreign_options=foreign_options)
    return [problem.describe() for problem in findings.problems]


def test_tree_holds_groups_commands_and_choices() -> None:
    tree = command_tree()

    assert tree[()].group
    assert tree[("run",)].group
    transition = tree[("run", "transition")]
    assert not transition.group
    assert transition.arguments == 2
    assert transition.options["--outcome"].choices == frozenset(
        {"started", "passed", "failed", "blocked"}
    )
    assert transition.options["--final"].flag
    assert not transition.options["--evidence"].flag
    assert tree[("plan", "record")].options["--activity"].choices == frozenset(
        {"exploration", "proposal"}
    )


def test_valid_invocations_are_collected() -> None:
    body = (
        "Run `sinsekvo plan validate <plan-id> --json` first.\n\n"
        "```bash\n"
        "sinsekvo run transition <plan-id> <item-id> --run-id <run-id> \\\n"
        '  --run-token "$TOKEN" --expected-revision <n> \\\n'
        "  --stage verify --outcome passed --evidence <file> --json\n"
        "sinsekvo run context <plan-id> --final --json\n"
        "```\n"
    )

    findings = check_document(FILE, body)

    assert findings.problems == []
    assert findings.command_paths == {"plan validate", "run transition", "run context"}
    assert {"--run-token", "--outcome", "--final", "--json"} <= findings.options


def test_unknown_command_is_reported_with_file_and_text() -> None:
    (problem,) = _problems("Then run `sinsekvo run resume <plan-id>`.\n")

    assert problem.startswith(f"{FILE}: `sinsekvo run resume <plan-id>`")
    assert "`sinsekvo run` has no command `resume`" in problem


def test_unknown_top_level_command() -> None:
    (problem,) = _problems("```bash\nsinsekvo verify <plan-id>\n```\n")

    assert "`sinsekvo` has no command `verify`" in problem


def test_unknown_option_is_reported() -> None:
    (problem,) = _problems("Run `sinsekvo run next <plan-id> --run-id <id> --run-token <t>`.\n")

    assert FILE in problem
    assert "`sinsekvo run next` has no option --run-token" in problem


def test_value_outside_the_fixed_choices() -> None:
    (problem,) = _problems(
        "```bash\n"
        "sinsekvo run transition <plan-id> 001 --run-id <id> --run-token <t> \\\n"
        "  --expected-revision 3 --stage verify --outcome skipped\n"
        "```\n"
    )

    assert "`skipped` is not a value of --outcome" in problem
    assert "--outcome skipped" in problem


def test_placeholder_value_of_a_choice_option_is_accepted() -> None:
    body = (
        "`sinsekvo run transition <plan-id> <item-id> --run-id <id> --run-token <t> "
        "--expected-revision <n> --stage <stage> --outcome started`\n"
    )

    assert _problems(body) == []


def test_unknown_bare_option() -> None:
    (problem,) = _problems("Never pass `--force` to anything.\n")

    assert problem == f"{FILE}: `--force`: no `sinsekvo` command has the option --force"


def test_bare_option_with_a_value() -> None:
    assert _problems("Close it with `--outcome blocked`, record `--activity proposal`.\n") == []
    (problem,) = _problems("Close it with `--outcome done`.\n")
    assert "`done` is not a value of --outcome" in problem


def test_foreign_options_are_named_explicitly() -> None:
    body = "Never pass `--skip-specs` or `--no-validate`.\n"

    assert len(_problems(body)) == 2
    assert _problems(body, foreign_options=frozenset({"--skip-specs", "--no-validate"})) == []


def test_too_many_arguments() -> None:
    (problem,) = _problems("`sinsekvo status <plan-id> <item-id>`\n")

    assert "takes 1 argument(s), not 2" in problem


def test_missing_option_value() -> None:
    (problem,) = _problems("`sinsekvo plan approve <plan-id> --digest`\n")

    assert "--digest needs a value" in problem


def test_paths_prose_and_other_programs_are_not_invocations() -> None:
    body = (
        "The file `sinsekvo/plans/<plan-id>/plan.md` and the directory `sinsekvo/.runtime/`.\n"
        "The program `sinsekvo` itself, the skill `sinsekvo-verify`.\n"
        "Plain text: sinsekvo run resume is not code.\n\n"
        "```text\nsinsekvo/archive/2026-01-01-demo/\n```\n\n"
        "```bash\ngit status --porcelain\nopenspec status --change <change-id> --json\n```\n"
    )

    findings = check_document(FILE, body)

    assert findings.problems == []
    assert findings.commands == []
    assert findings.openspec_paths == {("status",)}


def test_openspec_command_paths() -> None:
    body = (
        "`openspec new change <change-id>`, `openspec validate <id> --type change --strict`,\n"
        '`openspec instructions apply --change "$CHANGE" --json` and `openspec list --json`.\n'
    )

    assert check_document(FILE, body).openspec_paths == {
        ("new", "change"),
        ("validate",),
        ("instructions", "apply"),
        ("list",),
    }


def test_chained_or_piped_invocation_is_reported() -> None:
    piped = check_document(FILE, "```bash\nsinsekvo list --json | head -n 5\n```\n")
    chained = check_document(FILE, "Run `sinsekvo doctor --json; sinsekvo list --json`.\n")

    assert piped.command_paths == {"list"}
    assert [problem.message for problem in piped.problems] == [
        "the command is chained or piped; instructions show one plain command"
    ]
    assert chained.command_paths == {"doctor"}
    assert len(chained.problems) == 1


def test_command_behind_another_word_is_reported() -> None:
    for text in (
        "cd repo && sinsekvo run resume <plan-id>",
        "FOO=1 sinsekvo list",
        "uv run sinsekvo status <plan-id>",
        'X="$(sinsekvo list --json)"',
    ):
        problems = _problems(f"```bash\n{text}\n```\n")
        assert problems, text
        assert "is not the first word" in problems[0] or "chained" in problems[0], text
    assert (
        _problems("The directory `sinsekvo/plans` and `uv tool install sinsekvo-extras`.\n") == []
    )


def test_indented_code_block_is_read() -> None:
    (problem,) = _problems("Run this:\n\n    sinsekvo run resume <plan-id>\n\nDone.\n")

    assert "`sinsekvo run` has no command `resume`" in problem


def test_command_named_without_the_program_is_resolved() -> None:
    body = "When `run next` offers a stage, read `run context`; see also `plan validate`.\n"

    findings = check_document(FILE, body)

    assert findings.problems == []
    assert findings.command_paths == {"run next", "run context", "plan validate"}
    (problem,) = _problems(
        "Then `run resume` continues, and `plan.md` or `run.blocked` are not commands.\n"
    )
    assert "`sinsekvo run` has no command `resume`" in problem
    assert _problems("```text\nrun the checks\n```\n") == []


def test_complete_invocation_needs_its_required_arguments_and_options() -> None:
    missing_option = _problems("```bash\nsinsekvo run next <plan-id> --json\n```\n")
    missing_argument = _problems("```bash\nsinsekvo status --json\n```\n")
    several = _problems("```bash\nsinsekvo run transition <plan-id> 001 --run-id <id>\n```\n")

    assert "`sinsekvo run next` needs --run-id" in missing_option[0]
    assert "`sinsekvo status` needs 1 argument(s)" in missing_argument[0]
    assert "needs --expected-revision, --outcome, --run-token, --stage" in several[0]
    assert _problems("Mention `sinsekvo run next` or `sinsekvo status` inline.\n") == []
    assert _problems("```bash\nsinsekvo run context <plan-id> --final --json\n```\n") == []


def test_continued_lines_are_joined() -> None:
    assert logical_lines("a \\\n  b \\\n  c\n\nd\n") == ["a b c", "d"]
    assert logical_lines("tail \\\n") == ["tail"]


def test_code_is_found_inside_lists_and_nested_fences() -> None:
    body = (
        "1. First `one`.\n\n"
        "   ```bash\n   sinsekvo list\n   ```\n\n"
        "````markdown\n# Title\n\n```text\ninner line\n```\n````\n"
    )

    assert code_texts(body) == ["one", "sinsekvo list", "# Title", "```text", "inner line", "```"]
    assert [fence.info for fence in fences(body)] == ["bash", "markdown"]


def test_json_objects_and_evidence_examples() -> None:
    body = (
        '```json\n{"kind": "archive", "schemaVersion": 1}\n```\n\n'
        '```json\n{"disposition": "stage"}\n```\n\n'
        "```json\n[1, 2]\n```\n\n"
        '```text\n{"kind": "archive", "schemaVersion": 1}\n```\n'
    )

    assert [document for _, document in json_objects(body)] == [
        {"kind": "archive", "schemaVersion": 1},
        {"disposition": "stage"},
    ]
    ((raw, document),) = evidence_examples(body)
    assert document["kind"] == "archive"
    assert raw == b'{"kind": "archive", "schemaVersion": 1}\n'

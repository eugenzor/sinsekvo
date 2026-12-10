"""The stream summary and the sanitized record of the session harness."""

import json
from pathlib import Path

import pytest

from tests.fixtures.sessions import (
    MODELS,
    PLAN_ID,
    RUN_1,
    SESSION_ID,
    TOKEN,
    apply_stream,
    assistant_line,
    conforming_commits,
    conforming_state,
    final_line,
    init_line,
    result_line_of_tool,
    text_line,
)
from tests.smoke import record
from tests.smoke.phases import PHASES, PhaseRun, phase_command
from tests.smoke.record import Sanitizer
from tests.smoke.stream import PARENT, summarize

WORKDIR = Path("/work/smoke")
HOME = Path("/home/someone")


@pytest.fixture
def sanitizer() -> Sanitizer:
    return Sanitizer(
        workdir=WORKDIR,
        home=HOME,
        user="someone",
        host="elephant",
        tokens=frozenset({TOKEN}),
        session_ids=frozenset({SESSION_ID}),
    )


def _run(name: str = "apply", *, interrupted: bool = False) -> PhaseRun:
    return PhaseRun(
        name,
        phase_command(PHASES[name]),
        -9 if interrupted else 0,
        interrupted,
        "2026-12-05T10:00:00Z",
        "2026-12-05T11:00:00Z",
        f"{name}.jsonl",
    )


# The stream summary


def test_summary_of_a_session() -> None:
    summary = summarize(apply_stream())

    assert summary.session is not None
    assert (summary.session.model, summary.session.permission_mode) == (MODELS["fable"], "dontAsk")
    assert summary.session.version == "2.1.332"
    assert summary.result is not None
    assert (summary.result.subtype, summary.result.turns, summary.result.cost_usd) == (
        "success",
        12,
        1.25,
    )
    assert summary.skills_loaded_by(PARENT) == ["sinsekvo-apply"]
    assert summary.parent_models == {MODELS["fable"]}
    assert summary.run_tokens == {TOKEN}
    assert [delegation.worker for delegation in summary.delegations] == [
        "sinsekvo-openspec-explore",
        "sinsekvo-openspec-propose",
        "sinsekvo-openspec-apply",
        "sinsekvo-verify",
        "sinsekvo-openspec-archive",
    ]


def test_subagent_messages_are_attributed_to_their_worker_and_model() -> None:
    summary = summarize(apply_stream())
    apply = summary.delegations[2]
    calls = [call for call in summary.calls if call.actor == "sinsekvo-openspec-apply"]

    assert apply.models == [MODELS["opus"]]
    assert apply.skills == ["openspec-apply-change"]
    assert apply.report == f"Outcome: passed\nModel: {MODELS['opus']}"
    assert [(call.tool, call.detail, call.model) for call in calls] == [
        ("Skill", "openspec-apply-change", MODELS["opus"]),
        ("Bash", "python -m pytest -q", MODELS["opus"]),
    ]
    assert {call.parent_tool_use_id for call in calls} == {apply.tool_use_id}


def test_truncated_and_foreign_lines_are_ignored() -> None:
    lines = [*apply_stream(with_result=False), '{"type": "assistant", "mess', "not json", "[1]"]

    summary = summarize(lines)

    assert summary.result is None
    assert len(summary.delegations) == 5


def test_denials_and_final_text() -> None:
    summary = summarize(
        [
            init_line(),
            text_line("Checking the plan."),
            final_line("Blocked.", denials=(("Bash", {"command": "rm -rf shelf"}),)),
        ]
    )

    assert summary.result is not None
    assert [(denial.tool, denial.detail) for denial in summary.result.denials] == [
        ("Bash", "rm -rf shelf")
    ]
    assert summary.result.text == "Blocked."
    assert summary.texts == ("Checking the plan.",)


# The sanitizer


def test_run_token_is_masked_as_an_option_value_and_as_a_member(sanitizer: Sanitizer) -> None:
    other = "anotherTokenThatWasNeverCollected0123456789"
    text = (
        f"sinsekvo run heartbeat lending --run-id {RUN_1} --run-token {other}\n"
        f"sinsekvo run release lending --run-token={other} --run-id {RUN_1}\n"
        f'sinsekvo run pause lending --run-token "{other}"\n'
        f"SINSEKVO_RUN_TOKEN={other} sinsekvo run next lending\n"
        f'{{"runId": "{RUN_1}", "runToken": "{other}"}}\n'
        f'{{\\"runToken\\": \\"{other}\\"}}\n'
        f"The token {TOKEN} appears in prose."
    )

    cleaned = sanitizer.clean(text)

    assert other not in cleaned
    assert TOKEN not in cleaned
    assert cleaned.count("<run-token>") == 7
    assert f"--run-id {RUN_1} --run-token <run-token>" in cleaned
    assert '"runToken": "<run-token>"' in cleaned


def test_machine_paths_account_and_session_are_removed(sanitizer: Sanitizer) -> None:
    text = (
        f"cat {WORKDIR}/repo/shelf/library.py {HOME}/.claude/skills/x/SKILL.md\n"
        f'"session_id": "{SESSION_ID}" and again {SESSION_ID}\n'
        '"session_id": "11111111-aaaa-4bbb-8ccc-222222222222"\n'
        "held on elephant as someone, process 4242; someone-else and elephants stay"
    )

    cleaned = sanitizer.clean(text)

    assert "<workdir>/repo/shelf/library.py <home>/.claude/skills/x/SKILL.md" in cleaned
    assert str(WORKDIR) not in cleaned and str(HOME) not in cleaned
    assert SESSION_ID not in cleaned
    assert "11111111-aaaa-4bbb-8ccc-222222222222" not in cleaned
    assert "held on <host> as <user>, process 4242" in cleaned
    assert "someone-else and elephants stay" in cleaned
    assert sanitizer.leaks(cleaned) == []


def test_work_directory_inside_the_home_directory() -> None:
    nested = Sanitizer(workdir=HOME / "work" / "smoke", home=HOME)

    cleaned = nested.clean(f"{HOME}/work/smoke/repo and {HOME}/.config")

    assert cleaned == "<workdir>/repo and <home>/.config"


def test_leaks_are_named(sanitizer: Sanitizer) -> None:
    leaks = sanitizer.leaks(f"{TOKEN} {SESSION_ID} {WORKDIR}/repo {HOME}")

    assert len(leaks) == 5
    assert "user name someone" in leaks
    assert sanitizer.leaks("held on elephant; elephants and someone-else are fine") == [
        "host name elephant"
    ]
    assert any(leak.startswith("run token") for leak in leaks)
    assert f"path {WORKDIR}" in leaks


def test_session_identifiers_are_collected_from_the_raw_stream() -> None:
    assert record.session_ids([*apply_stream(), "not json"]) == {SESSION_ID}


# The record


def test_timeline_names_actor_worker_and_stream_model(sanitizer: Sanitizer) -> None:
    lines = record.timeline(summarize(apply_stream()), sanitizer)

    assert f"- parent ({MODELS['fable']}) · Skill: sinsekvo-apply" in lines
    assert f"- parent ({MODELS['fable']}) · Agent: delegates to sinsekvo-openspec-apply" in lines
    assert f"- sinsekvo-openspec-apply ({MODELS['opus']}) · Skill: openspec-apply-change" in lines
    assert f"- sinsekvo-openspec-apply ({MODELS['opus']}) · Bash: python -m pytest -q" in lines
    assert f"- sinsekvo-verify ({MODELS['fable']}) · Skill: sinsekvo-verify" in lines
    assert (
        f"- parent ({MODELS['fable']}) · Bash: sinsekvo run heartbeat {PLAN_ID} "
        f"--run-id {RUN_1} --run-token <run-token>"
    ) in lines
    assert (
        f"- parent ({MODELS['fable']}) · Write: <workdir>/repo/sinsekvo/.runtime/{PLAN_ID}/"
        "evidence/item-001-explore-1.json"
    ) in lines


def test_tool_results_are_not_copied(sanitizer: Sanitizer) -> None:
    lines = [
        *apply_stream(),
        assistant_line("Bash", {"command": "cat secrets.env"}, tool_use_id="leak"),
        result_line_of_tool("leak", "API_KEY=very-secret-output"),
    ]
    summary = summarize(lines)
    document = record.timeline_document(_run(), summary, sanitizer)
    overview = record.summary_document(
        versions={"claude": "2.1.332 (Claude Code)", "openspec": "2.2.0", "sinsekvo": "0.1.0"},
        date="2026-12-05",
        model="fable",
        runs=[_run()],
        summaries={"apply": summary},
        checks=[],
        defects="",
        sanitizer=sanitizer,
    )

    for text in (document, overview):
        assert "very-secret-output" not in text
        assert "6 passed" not in text
        assert TOKEN not in text
        assert SESSION_ID not in text
        assert "/home/someone" not in text
    assert "Bash: cat secrets.env" in document
    assert "Tool output is not recorded." in document


def test_long_details_are_shortened(sanitizer: Sanitizer) -> None:
    command = "echo " + "x" * 2000
    summary = summarize(
        [init_line(), assistant_line("Bash", {"command": command}, tool_use_id="b")]
    )

    (line,) = record.timeline(summary, sanitizer)

    assert len(line) < 500
    assert line.endswith("…")


def test_timeline_document_of_an_interrupted_phase(sanitizer: Sanitizer) -> None:
    summary = summarize(apply_stream(with_result=False))

    document = record.timeline_document(
        _run("apply-interrupted", interrupted=True), summary, sanitizer
    )

    assert document.startswith("# Timeline of the phase `apply-interrupted`")
    assert "- Exit status -9 (killed by the harness)" in document
    assert "- Result" not in document
    assert (
        f"- sinsekvo-openspec-archive: models {MODELS['sonnet']}; skills openspec-archive-change"
        in document
    )


def test_provenance_lists_every_attempt_without_run_identifiers() -> None:
    document = record.provenance(conforming_state())
    text = json.dumps(document)

    assert RUN_1 not in text
    assert [run["endReason"] for run in document["runs"]] == ["interrupted", "released"]
    assert [run["run"] for run in document["runs"]] == [1, 2]
    assert len(document["attempts"]) == 16
    assert document["attempts"][0] == {
        "target": "item 001",
        "stage": "explore",
        "attempt": 1,
        "run": 1,
        "worker": "sinsekvo-openspec-explore",
        "requestedModel": "fable",
        "requestedEffort": "high",
        "observedModel": MODELS["fable"],
        "observedEffort": "unknown",
        "result": "passed",
        "startedAt": "2026-12-05T10:00:00Z",
        "finishedAt": "2026-12-05T10:00:00Z",
    }
    assert document["attempts"][-1]["target"] == "final"
    assert document["attempts"][7]["run"] == 1
    assert document["attempts"][8]["run"] == 2


def test_summary_holds_versions_phases_checks_and_defects(sanitizer: Sanitizer) -> None:
    denied = [
        *apply_stream(with_result=False),
        final_line(denials=(("Bash", {"command": f"cat {HOME}/.ssh/id_rsa"}),)),
    ]
    checks = [
        {
            "name": "apply: items completed in order",
            "passed": True,
            "problems": [],
            "facts": ["3 items"],
        },
        {
            "name": "provenance: honest",
            "passed": False,
            "problems": [f"found in {WORKDIR}/repo/x"],
            "facts": [],
        },
    ]

    document = record.summary_document(
        versions={
            "claude": "2.1.332 (Claude Code)",
            "openspec": "2.2.0",
            "sinsekvo": "0.1.0",
            "wheel": "sinsekvo-0.1.0-py3-none-any.whl",
        },
        date="2026-12-05",
        model="fable",
        runs=[_run("apply-interrupted", interrupted=True), _run()],
        summaries={
            "apply-interrupted": summarize(apply_stream(with_result=False)),
            "apply": summarize(denied),
        },
        checks=checks,
        defects="### 1. Owner lookup denied\n\nSymptom, cause, fix and test.",
        sanitizer=sanitizer,
    )

    assert "- Date: 2026-12-05" in document
    assert "- Agent host: 2.1.332 (Claude Code)" in document
    assert "- OpenSpec: 2.2.0" in document
    assert (
        "- Sinsekvo: 0.1.0 (installed from the wheel `sinsekvo-0.1.0-py3-none-any.whl`)" in document
    )
    assert "- Checks: 1 of 2 passed" in document
    assert "### apply-interrupted" in document and "### apply\n" in document
    assert 'claude -p "/sinsekvo:apply lending" --output-format stream-json' in document
    assert "--allowedTools <allow-list> --max-budget-usd" in document
    assert "- Permission mode: `dontAsk`; setting sources: `project,local`" in document
    assert "`Bash(sinsekvo run start:*)`" in document
    assert "- Exit status: -9 (killed by the harness)" in document
    assert "- Result: none; the session did not finish" in document
    assert "- Result: `success`, 12 turns, $1.25" in document
    assert "- Denied actions: `Bash` cat <home>/.ssh/id_rsa" in document
    assert "| passed | apply: items completed in order |" in document
    assert "| FAILED | provenance: honest |" in document
    assert "- found in <workdir>/repo/x" in document
    assert "### 1. Owner lookup denied" in document
    assert "No part of this record comes from a simulated agent." in document
    assert sanitizer.leaks(document) == []


def test_summary_without_defects_says_none(sanitizer: Sanitizer) -> None:
    document = record.summary_document(
        versions={},
        date="2026-12-05",
        model="fable",
        runs=[],
        summaries={},
        checks=[],
        defects="  \n",
        sanitizer=sanitizer,
    )

    assert document.rstrip().endswith("## Defects the session exposed\n\nNone.")
    assert "## Commits\n\nNone.\n" in document


def test_summary_lists_the_commits_with_their_whole_messages(sanitizer: Sanitizer) -> None:
    commits = [commit.to_json() for commit in conforming_commits()]
    commits[1]["message"] += "\n\nCo-Authored-By: someone <x@example.com>"

    document = record.summary_document(
        versions={},
        date="2026-12-05",
        model="fable",
        runs=[],
        summaries={},
        checks=[],
        defects="",
        sanitizer=sanitizer,
        commits=commits,
    )

    section = document[document.index("## Commits\n") : document.index("## Defects")]
    assert [line for line in section.splitlines() if line.startswith("- ")] == [
        "- `1111111` Loans (sv-lending-001-loans)",
        "- `2222222` Overdue (sv-lending-002-overdue)\\n\\nCo-Authored-By: <user> <x@example.com>",
        "- `3333333` Report (sv-lending-003-report)",
        "- `4444444` Final report (lending)",
        "- `5555555` Archive plan lending",
    ]
    assert "oldest first, each with its whole recorded message." in section
    assert sanitizer.leaks(document) == []

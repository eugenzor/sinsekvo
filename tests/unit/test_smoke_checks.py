"""The checks of the session harness on synthetic sessions: conforming ones and broken ones."""

import copy
from typing import Any

import pytest

from tests.fixtures.sessions import (
    COMMIT_MESSAGES,
    ITEMS,
    MODELS,
    PLAN_ID,
    RUN_2,
    TOKEN,
    agent_id,
    apply_stream,
    assistant_line,
    attempt,
    conforming_commits,
    conforming_events,
    conforming_evidence,
    conforming_observations,
    conforming_state,
    delegation_lines,
    final_line,
    git_log,
    init_line,
)
from tests.smoke import checks
from tests.smoke.checks import DEFAULT_ROUTING, STAGES, Commit
from tests.smoke.stream import StreamSummary, summarize

VALIDATION: dict[str, Any] = {
    "valid": True,
    "revision": 1,
    "diagnostics": [],
    "items": [{**item, "checked": False} for item in ITEMS],
}
PLAN_TEXT = "# Lending\n" + "".join(
    f"\n### {item['id']} — {item['title']}\n\n- [ ] Complete\n\n"
    "#### Prompt\n\n```text\nDo it.\n```\n"
    for item in ITEMS
)
NO_CHANGES: dict[str, list[str]] = {"active": [], "archived": []}
PLAN_STATUS = [f"?? sinsekvo/plans/{PLAN_ID}/plan.md", f"?? sinsekvo/plans/{PLAN_ID}/proposal.md"]


def _summary(lines: list[str]) -> StreamSummary:
    return summarize(lines)


def _problems(result: checks.CheckResult) -> str:
    return "\n".join(result.problems)


# Discovery


def test_discovery_of_a_conforming_session() -> None:
    result = checks.check_discovery(_summary([init_line()]).session)

    assert result.passed
    assert "host version 2.1.332, permission mode dontAsk" in result.facts


def test_discovery_names_what_is_missing() -> None:
    session = _summary(
        [
            init_line(
                skills=("sinsekvo-apply", "openspec-verify-change"),
                agents=("sinsekvo-verify",),
                commands=("sinsekvo:apply",),
            )
        ]
    ).session

    problems = _problems(checks.check_discovery(session))

    assert "skill `sinsekvo-explore` is not listed" in problems
    assert "command `sinsekvo:status` is not listed" in problems
    assert "worker `sinsekvo-openspec-archive` is not listed" in problems
    assert "an OpenSpec verify skill is installed: `openspec-verify-change`" in problems
    assert not checks.check_discovery(None).passed


def test_wrapper_must_have_loaded_its_skill() -> None:
    summary = _summary(apply_stream())

    assert checks.check_skill_loaded(summary, "sinsekvo-apply").passed
    assert "loaded ['sinsekvo-apply']" in _problems(
        checks.check_skill_loaded(summary, "sinsekvo-status")
    )


def test_session_result() -> None:
    assert checks.check_session_succeeded(_summary(apply_stream()), "apply").passed
    unfinished = checks.check_session_succeeded(_summary(apply_stream(with_result=False)), "apply")
    assert "did not finish" in _problems(unfinished)
    failed = checks.check_session_succeeded(_summary([final_line(error=True)]), "apply")
    assert "ended with `error_during_execution`" in _problems(failed)
    denied = checks.check_session_succeeded(
        _summary([final_line(denials=(("Bash", {"command": "rm -rf x"}),))]), "apply"
    )
    assert denied.passed
    assert "denied: Bash rm -rf x" in denied.facts


# Explore and propose


def test_exploration_check() -> None:
    listing = [{"id": PLAN_ID, "status": "exploring", "totalItems": None}]
    porcelain = [f"?? sinsekvo/plans/{PLAN_ID}/exploration.md"]
    text = "Evidence: shelf/library.py"

    passed = checks.check_exploration(
        ["exploration.md", "metadata.json"], porcelain, NO_CHANGES, listing, text, PLAN_ID
    )
    broken = checks.check_exploration(
        ["exploration.md", "plan.md"],
        [*porcelain, " M shelf/library.py"],
        {"active": ["sv-lending-001-loans"], "archived": []},
        [{"id": PLAN_ID, "status": "proposed", "totalItems": 3}],
        "No reference.",
        PLAN_ID,
    )

    assert passed.passed
    problems = _problems(broken)
    assert "the plan directory already holds" in problems
    assert "changed outside the plan directory: M shelf/library.py" in problems
    assert "OpenSpec change `sv-lending-001-loans` exists" in problems
    assert "does not show an exploration draft" in problems
    assert "refers to no file of the application" in problems


def test_proposed_plan_check_passes_for_a_three_item_plan() -> None:
    result = checks.check_proposed_plan(
        VALIDATION,
        ["exploration.md", "metadata.json", "plan.md", "proposal.md"],
        PLAN_STATUS,
        NO_CHANGES,
        PLAN_TEXT,
        False,
        PLAN_ID,
    )

    assert result.passed, result.problems
    assert "revision 1, 3 items" in result.facts


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ({"validation": {**VALIDATION, "valid": False}}, "the plan is not valid"),
        ({"validation": {**VALIDATION, "items": VALIDATION["items"][:2]}}, "2 item(s), not three"),
        (
            {
                "validation": {
                    **VALIDATION,
                    "items": [
                        {**VALIDATION["items"][0], "checked": True},
                        *VALIDATION["items"][1:],
                    ],
                }
            },
            "item 001 is checked",
        ),
        (
            {"files": ["plan.md", "proposal.md", "plan.json"]},
            "unexpected file in the plan directory",
        ),
        ({"files": ["plan.md"]}, "proposal.md does not exist"),
        ({"porcelain": [*PLAN_STATUS, "?? shelf/loans.py"]}, "changed outside the plan directory"),
        ({"changes": {"active": ["sv-lending-001-loans"], "archived": []}}, "OpenSpec change"),
        ({"state_exists": True}, "already has runtime state"),
        ({"plan_text": PLAN_TEXT.replace("```text", "```", 1)}, "fenced with ```text"),
    ],
)
def test_proposed_plan_check_names_each_violation(change: dict[str, Any], fragment: str) -> None:
    arguments: dict[str, Any] = {
        "validation": VALIDATION,
        "files": ["exploration.md", "metadata.json", "plan.md", "proposal.md"],
        "porcelain": PLAN_STATUS,
        "changes": NO_CHANGES,
        "plan_text": PLAN_TEXT,
        "state_exists": False,
        **change,
    }

    result = checks.check_proposed_plan(plan_id=PLAN_ID, **arguments)

    assert fragment in _problems(result)


# Order and ownership


def test_order_of_a_conforming_session() -> None:
    result = checks.check_order(conforming_events(), conforming_observations(), ITEMS)

    assert result.passed, result.problems
    assert "completed in order: 001, 002, 003" in result.facts


def test_second_active_change_is_named() -> None:
    observations = conforming_observations()
    observations[3]["active"] = [ITEMS[0]["changeId"], ITEMS[1]["changeId"]]

    problems = _problems(checks.check_order(conforming_events(), observations, ITEMS))

    assert "two changes were active: ['sv-lending-001-loans', 'sv-lending-002-overdue']" in problems


def test_change_outside_the_plan_is_named() -> None:
    observations = conforming_observations()
    observations[1]["active"].append("unrelated-change")

    problems = _problems(checks.check_order(conforming_events(), observations, ITEMS))

    assert "a change outside the plan existed: ['unrelated-change']" in problems


def test_out_of_order_archive_is_named() -> None:
    observations = conforming_observations()
    # The change of item 002 appears while the change of item 001 is not yet archived.
    observations[1], observations[2] = (
        {**observations[1], "active": [ITEMS[1]["changeId"]]},
        {**observations[2], "archived": []},
    )
    events = conforming_events()
    completed = next(event for event in events if event["type"] == "item.completed")
    events.remove(completed)
    events.append(completed)

    problems = _problems(checks.check_order(events, observations, ITEMS))

    assert "the change of item 002 was seen before the archive of item 001" in problems
    assert "items completed in the order ['002', '003', '001']" in problems
    assert "item 002 started before item 001 was completed" in problems


def test_missing_and_duplicate_archives_are_named() -> None:
    observations = conforming_observations()
    observations[-1]["archived"] = [
        "2026-12-05-sv-lending-001-loans",
        "2026-12-06-sv-lending-001-loans",
        "2026-12-05-sv-lending-002-overdue",
    ]

    problems = _problems(checks.check_order(conforming_events(), observations, ITEMS))

    assert "item 001 has 2 archive(s)" in problems
    assert "item 003 has 0 archive(s)" in problems


def test_stage_passed_out_of_order_is_named() -> None:
    events = conforming_events()
    verify = next(
        event
        for event in events
        if event["itemId"] == "002"
        and event["data"].get("stage") == "verify"
        and event["type"] == "stage.passed"
    )
    events.remove(verify)

    problems = _problems(checks.check_order(events, conforming_observations(), ITEMS))

    assert "item 002 never passed verify" in problems


# Interruption and continuation


def test_interruption_of_a_conforming_session() -> None:
    result = checks.check_interruption(
        conforming_state(), _summary(apply_stream(with_result=False))
    )

    assert result.passed, result.problems
    assert "runs: interrupted, released" in result.facts
    assert any("apply #1 (passed)" in fact for fact in result.facts)


def test_repeated_attempt_of_a_completed_item_is_named() -> None:
    state = conforming_state()
    state["items"]["001"]["attempts"].append(attempt("apply", 2, run=RUN_2))

    result = checks.check_interruption(state, _summary(apply_stream(with_result=False)))

    assert "item 001 got attempts after the interruption: ['apply #2']" in _problems(result)


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda state: state["runs"].pop(), "no run followed the interrupted one"),
        (
            lambda state: state["runs"][0].update(endReason="released"),
            "exactly one run that ended as interrupted, the runs are ['released', 'released']",
        ),
        (lambda state: state["items"]["003"].update(status="blocked", stage="verify"), "blocked"),
        (lambda state: state["final"].update(status="pending"), "final verification"),
        (lambda state: state.update(status="running"), "not completed"),
        (lambda state: state.update(run=state["runs"][1]), "still records an active run"),
    ],
)
def test_interruption_check_names_each_violation(change: Any, fragment: str) -> None:
    state = conforming_state()
    change(state)

    result = checks.check_interruption(state, _summary(apply_stream(with_result=False)))

    assert fragment in _problems(result)


def test_killed_run_need_not_be_the_first_run_of_the_plan() -> None:
    state = conforming_state()
    earlier = {**state["runs"][0], "runId": "00000000-0000-4000-8000-000000000000"}
    state["runs"].insert(0, {**earlier, "endReason": "released"})
    state["items"]["001"]["attempts"][0]["runId"] = earlier["runId"]

    assert checks.check_interruption(state, _summary(apply_stream(with_result=False))).passed
    state["items"]["001"]["attempts"].append(attempt("verify", 2, run=RUN_2))
    result = checks.check_interruption(state, _summary(apply_stream(with_result=False)))
    assert "item 001 got attempts after the interruption: ['verify #2']" in _problems(result)


def test_first_session_that_finished_was_not_interrupted() -> None:
    result = checks.check_interruption(conforming_state(), _summary(apply_stream()))

    assert "finished by itself" in _problems(result)


def test_continuation_without_input() -> None:
    assert checks.check_continuation_without_input(_summary(apply_stream())).passed
    asked = [*apply_stream(), assistant_line("AskUserQuestion", {}, tool_use_id="q")]
    assert "asked the developer 1 question(s)" in _problems(
        checks.check_continuation_without_input(_summary(asked))
    )
    confirmed = [
        init_line(),
        assistant_line(
            "Bash",
            {"command": "sinsekvo run start lending --take-over-lock abc --json"},
            tool_use_id="s",
        ),
        assistant_line(
            "Bash", {"command": "sinsekvo plan approve lending --digest x"}, tool_use_id="a"
        ),
    ]
    problems = _problems(checks.check_continuation_without_input(_summary(confirmed)))
    assert "confirmation flags: ['--take-over-lock']" in problems
    assert "approved the plan again" in problems
    assert "never ran `sinsekvo run start`" in _problems(
        checks.check_continuation_without_input(_summary([init_line()]))
    )


# Routing and provenance


def test_provenance_of_a_conforming_session() -> None:
    result = checks.check_provenance(conforming_state())

    assert result.passed, result.problems
    assert len(result.facts) == 16
    assert (
        "item 001 explore #1: sinsekvo-openspec-explore requested fable/high, "
        "observed claude-fable-5-2/unknown, passed"
    ) in result.facts
    assert any(
        fact.startswith("final verify #1: sinsekvo-verify requested fable/high")
        for fact in result.facts
    )


def test_stage_run_by_the_wrong_worker_is_named() -> None:
    state = conforming_state()
    state["items"]["001"]["attempts"][3]["provenance"]["worker"] = "sinsekvo-openspec-apply"

    problems = _problems(checks.check_provenance(state))

    assert "item 001 verify #1 ran in `sinsekvo-openspec-apply`" in problems


def test_observed_model_that_contradicts_the_request_is_named() -> None:
    state = conforming_state()
    state["items"]["002"]["attempts"][2]["provenance"]["observedModel"] = MODELS["fable"]

    problems = _problems(checks.check_provenance(state))

    assert "item 002 apply #1 observed the model `claude-fable-5-2`, requested `opus`" in problems


@pytest.mark.parametrize(
    ("member", "value", "fragment"),
    [
        ("requestedModel", "opus", "requested ('opus', 'high'), the default is ('fable', 'high')"),
        ("requestedEffort", "low", "requested ('fable', 'low')"),
        ("observedEffort", "low", "observed the effort `low`"),
        ("observedModel", None, "is closed without recorded observed values"),
    ],
)
def test_provenance_check_names_each_violation(member: str, value: Any, fragment: str) -> None:
    state = conforming_state()
    state["items"]["001"]["attempts"][0]["provenance"][member] = value

    assert fragment in _problems(checks.check_provenance(state))


def test_unknown_and_alias_observations_are_accepted() -> None:
    state = conforming_state()
    state["items"]["001"]["attempts"][0]["provenance"]["observedModel"] = "unknown"
    state["items"]["001"]["attempts"][1]["provenance"]["observedModel"] = "fable"
    state["items"]["001"]["attempts"][2]["provenance"]["observedEffort"] = "medium"

    assert checks.check_provenance(state).passed
    assert not checks.check_provenance({"items": {}, "final": {}}).passed


def test_delegations_of_a_conforming_session() -> None:
    result = checks.check_delegations([_summary(apply_stream())], PLAN_ID)

    assert result.passed, result.problems
    assert "sinsekvo-openspec-apply: claude-opus-5-5" in result.facts


def test_worker_on_the_wrong_model_in_the_stream_is_named() -> None:
    lines = [init_line(), *delegation_lines("apply", 1, model=MODELS["fable"])]
    for number, stage in enumerate(("explore", "propose", "verify", "archive"), 2):
        lines += delegation_lines(stage, number)

    problems = _problems(checks.check_delegations([_summary(lines)], PLAN_ID))

    assert "`sinsekvo-openspec-apply` ran on ['claude-fable-5-2'], requested `opus`" in problems


def test_delegation_to_another_agent_and_missing_workers_are_named() -> None:
    lines = [init_line(), *delegation_lines("explore", 1, worker="general-purpose")]

    problems = _problems(checks.check_delegations([_summary(lines)], PLAN_ID))

    assert "a stage was delegated to `general-purpose`" in problems
    assert "no stage was delegated to `sinsekvo-verify`" in problems


def test_stage_work_done_by_the_orchestrator_is_named() -> None:
    lines = [
        *apply_stream(),
        assistant_line("Edit", {"file_path": "/work/smoke/repo/shelf/library.py"}, tool_use_id="e"),
        assistant_line(
            "Bash", {"command": "openspec archive sv-lending-001-loans --yes"}, tool_use_id="b"
        ),
        assistant_line(
            "Write",
            {"file_path": f"/work/smoke/repo/sinsekvo/plans/{PLAN_ID}/report.md"},
            tool_use_id="r",
        ),
    ]

    problems = _problems(checks.check_delegations([_summary(lines)], PLAN_ID))

    assert "the orchestrator wrote /work/smoke/repo/shelf/library.py" in problems
    assert "the orchestrator ran `openspec archive sv-lending-001-loans --yes`" in problems
    assert "report.md" not in problems
    assert "evidence" not in problems


def test_worker_skills_of_a_conforming_session() -> None:
    result = checks.check_worker_skills([_summary(apply_stream())])

    assert result.passed, result.problems
    assert "sinsekvo-verify: sinsekvo-verify" in result.facts


def test_upstream_or_host_verify_skill_is_named() -> None:
    lines = [init_line()]
    for number, stage in enumerate(checks.STAGES):
        lines += delegation_lines(stage, number, skill="verify" if stage == "verify" else None)

    problems = _problems(checks.check_worker_skills([_summary(lines)]))

    assert "`sinsekvo-verify` loaded ['verify'] instead of `sinsekvo-verify`" in problems
    assert "sinsekvo-verify loaded the verify skill `verify`" in problems


def test_skill_read_as_a_file_counts_and_missing_verification_is_named() -> None:
    lines = [
        init_line(),
        assistant_line("Agent", {"subagent_type": "sinsekvo-openspec-apply"}, tool_use_id="a1"),
        assistant_line(
            "Read",
            {"file_path": "/work/smoke/repo/.claude/skills/openspec-apply-change/SKILL.md"},
            tool_use_id="r1",
            parent="a1",
            model=MODELS["opus"],
        ),
    ]

    result = checks.check_worker_skills([_summary(lines)])

    assert result.problems == ("no verification was delegated",)
    assert "sinsekvo-openspec-apply: openspec-apply-change" in result.facts


def test_verified_before_archive_of_a_conforming_session() -> None:
    result = checks.check_verified_before_archive(conforming_events(), conforming_evidence(), ITEMS)

    assert result.passed, result.problems
    assert len(result.facts) == 3


def test_archive_without_an_earlier_passed_verification_is_named() -> None:
    events = [
        event
        for event in conforming_events()
        if not (
            event["itemId"] == "002"
            and event["type"] == "stage.passed"
            and event["data"]["stage"] == "verify"
        )
    ]

    problems = _problems(checks.check_verified_before_archive(events, conforming_evidence(), ITEMS))

    assert "item 002 was archived without an earlier passed verification" in problems
    assert "item 001" not in problems


def test_verification_evidence_must_exist_and_have_passed() -> None:
    evidence = conforming_evidence()
    first, second, _ = sorted(evidence)
    evidence[first] = {**evidence[first], "outcome": "failed"}
    del evidence[second]

    problems = _problems(checks.check_verified_before_archive(conforming_events(), evidence, ITEMS))

    assert f"item 001: {first} is not passed verification evidence" in problems
    assert f"item 002: the evidence {second} is missing" in problems


def test_second_item_builds_on_the_first() -> None:
    first = {"specs/lending/spec.md": "## ADDED Requirements", "proposal.md": "Loans."}
    delta = {"specs/lending/spec.md": "## MODIFIED Requirements", "proposal.md": "Overdue."}
    by_path = {"proposal.md": "Extends `openspec/specs/lending/spec.md` with overdue loans."}
    by_file = {"proposal.md": "Extends shelf/library.py with overdue loans."}

    extended = checks.check_second_item_builds_on_first(first, delta, [])
    assert extended.passed
    assert "capabilities of item 001 that item 002 has a delta for: lending" in extended.facts
    assert checks.check_second_item_builds_on_first(first, by_path, []).passed
    assert checks.check_second_item_builds_on_first(first, by_file, ["shelf/library.py"]).passed


def test_bare_word_equal_to_the_capability_is_not_a_reference() -> None:
    first = {"specs/lending/spec.md": "## ADDED Requirements"}
    second = {
        "proposal.md": "Change sv-lending-002-overdue of the plan lending adds overdue loans.",
        "specs/overdue/spec.md": "## ADDED Requirements",
    }

    result = checks.check_second_item_builds_on_first(first, second, ["shelf/library.py"])

    assert "has no delta for a capability of the first item (['lending'])" in _problems(result)


def test_delegation_messages_carry_the_context_and_no_token() -> None:
    context = '{"planId": "lending", "criteria": [], "evidencePath": "x", "initiative": {}}'
    good = [
        init_line(),
        assistant_line(
            "Agent",
            {"subagent_type": "sinsekvo-verify", "prompt": f"Sinsekvo stage delegation\n{context}"},
            tool_use_id="a1",
        ),
    ]
    leaking = [
        init_line(),
        assistant_line(
            "Agent",
            {"subagent_type": "sinsekvo-verify", "prompt": f"{context} --run-token {TOKEN}"},
            tool_use_id="a1",
        ),
        assistant_line(
            "Agent",
            {"subagent_type": "sinsekvo-openspec-apply", "prompt": "Implement the lending change."},
            tool_use_id="a2",
        ),
    ]

    passed = checks.check_delegation_messages([_summary(good)], [TOKEN], PLAN_ID)
    problems = _problems(checks.check_delegation_messages([_summary(leaking)], [TOKEN], PLAN_ID))

    assert passed.passed
    assert passed.facts == ("1 delegation message(s) read",)
    assert "the delegation to `sinsekvo-verify` contains the run token" in problems
    assert "the delegation to `sinsekvo-openspec-apply` does not carry the context" in problems
    assert "missing: planId, criteria, evidencePath, initiative" in problems
    empty = checks.check_delegation_messages([_summary([init_line()])], [], PLAN_ID)
    assert empty.problems == ("no stage was delegated", "the streams show no run token to look for")


# Status and archive


def test_unchanged_snapshots() -> None:
    before = {"a": "1", "b": "2", "c": "3"}

    assert checks.check_unchanged(before, dict(before), "status").passed
    result = checks.check_unchanged(before, {"a": "1", "b": "9", "d": "4"}, "status")
    assert result.problems == ("b was changed", "c was removed", "d was added")


def test_status_report() -> None:
    interrupted = {
        "status": "interrupted",
        "items": [
            {"itemId": "001", "status": "completed"},
            {"itemId": "002", "status": "running"},
        ],
        "nextAction": {"message": "invoke Apply again"},
    }
    completed = {"status": "completed", "items": [{"itemId": "001", "status": "completed"}]}

    assert checks.check_status_report(
        interrupted, "interrupted", "Item 001 is completed; item 002 was interrupted in apply."
    ).passed
    assert checks.check_status_report(completed, "completed", "It can be archived.").passed
    assert "reports `completed`" in _problems(
        checks.check_status_report(completed, "interrupted", "It was interrupted.")
    )
    assert "gave no explanation" in _problems(
        checks.check_status_report(completed, "completed", "")
    )
    assert "can be archived" in _problems(
        checks.check_status_report(completed, "completed", "All done.")
    )


def test_archived_plan() -> None:
    plan = "# Lending\n" + "\n- [x] Complete\n" * 3
    files = {"plan.md": plan, "proposal.md": "p", "report.md": "r", "metadata.json": "{}"}

    assert checks.check_archived_plan([], files, False, PLAN_ID).passed
    broken = checks.check_archived_plan(
        [{"id": PLAN_ID}],
        {"plan.md": plan.replace("[x]", "[ ]", 1), "proposal.md": "p"},
        True,
        PLAN_ID,
    )
    problems = _problems(broken)
    assert "`sinsekvo list` still shows the plan" in problems
    assert "the plan directory still exists" in problems
    assert "the archive holds no report.md" in problems
    assert "does not have three checked items" in problems


def test_run_token_must_not_be_in_any_file() -> None:
    files = {"sinsekvo/plans/lending/report.md": "All good.", "notes.txt": f"token {TOKEN}"}

    assert checks.check_token_absent({"a": "b"}, [TOKEN]).passed
    assert checks.check_token_absent(files, [TOKEN]).problems == ("notes.txt contains a run token",)
    assert "no run token to look for" in _problems(checks.check_token_absent(files, []))


def test_attempts_are_listed_with_their_targets() -> None:
    attempts = checks.attempts_of(copy.deepcopy(conforming_state()))

    assert len(attempts) == 16
    assert attempts[0]["target"] == "item 001"
    assert attempts[-1]["target"] == "final"


# Commits


PARTIAL_WORK = ["?? shelf/overdue.py", " M openspec/changes/sv-lending-002-overdue/tasks.md"]


def _commit_check(
    commits: list[Commit], announced: list[str], porcelain: list[str] | None = None
) -> checks.CheckResult:
    return checks.check_commits(commits, announced, porcelain or [], what="the session's commits")


def test_announced_messages_are_the_ones_the_command_line_builds() -> None:
    everything = checks.announced_messages(ITEMS, PLAN_ID, completed=3, final=True, archived=True)

    assert everything == COMMIT_MESSAGES
    assert checks.announced_messages(ITEMS, PLAN_ID, completed=1) == COMMIT_MESSAGES[:1]
    assert (
        checks.announced_messages(ITEMS, PLAN_ID, completed=3, final=True) == (COMMIT_MESSAGES[:4])
    )
    unsafe = [{"title": 'Add `--json` & "more"', "changeId": "sv-lending-001-x"}]
    assert checks.announced_messages(unsafe, PLAN_ID, completed=1) == [
        "Add --json more (sv-lending-001-x)"
    ]


def test_git_log_is_parsed_with_the_whole_message() -> None:
    commits = conforming_commits()

    assert checks.parse_commits(git_log(commits)) == commits
    assert checks.parse_commits("") == []
    trailer = Commit("a" * 40, "Loans (sv-lending-001-loans)\n\nCo-Authored-By: X <x@example.com>")
    (parsed,) = checks.parse_commits(git_log([trailer]))
    assert parsed == trailer
    assert parsed.subject == "Loans (sv-lending-001-loans)"
    assert [Commit.from_json(commit.to_json()) for commit in commits] == commits


def test_commits_of_a_completed_and_archived_session() -> None:
    result = _commit_check(conforming_commits(), COMMIT_MESSAGES)

    assert result.passed, result.problems
    assert result.name == "commits: the session's commits"
    assert result.facts[:2] == (
        "1111111 Loans (sv-lending-001-loans)",
        "2222222 Overdue (sv-lending-002-overdue)",
    )
    assert result.facts[-1] == "0 uncommitted path(s) in the worktree"
    assert _commit_check(conforming_commits(4), COMMIT_MESSAGES[:4]).passed


def test_commits_of_the_interrupted_session() -> None:
    """The first item is committed; the partial work of the second one is not."""
    announced = COMMIT_MESSAGES[:1]

    killed = checks.check_commits(
        conforming_commits(1), announced, PARTIAL_WORK, what="the killed session", clean=False
    )
    nothing_left = checks.check_commits(
        conforming_commits(1), announced, [], what="the killed session", clean=False
    )
    uncommitted = checks.check_commits(
        [], announced, PARTIAL_WORK, what="the killed session", clean=False
    )
    swept = checks.check_commits(
        conforming_commits(2), announced, PARTIAL_WORK, what="the killed session", clean=False
    )

    assert killed.passed, killed.problems
    assert nothing_left.problems == (
        "the worktree holds no uncommitted work of the interrupted item",
    )
    assert uncommitted.problems == ("no commit has the message `Loans (sv-lending-001-loans)`",)
    assert swept.problems == (
        "commit 2222222 `Overdue (sv-lending-002-overdue)` was not announced",
    )


@pytest.mark.parametrize(
    "addition",
    [
        "\n\nCo-Authored-By: Claude <noreply@anthropic.com>",
        "\n\nGenerated with an agent",
        "\nsecond line",
    ],
)
def test_commit_with_a_trailer_or_any_second_line_is_named(addition: str) -> None:
    commits = conforming_commits()
    commits[1] = Commit(commits[1].hash, commits[1].message + addition)

    (problem,) = _commit_check(commits, COMMIT_MESSAGES).problems

    assert problem == (
        "commit 2222222 `Overdue (sv-lending-002-overdue)` has more than one line: "
        f"{addition.strip()!r}"
    )


def test_missing_commit_is_named() -> None:
    commits = conforming_commits()
    del commits[2]

    assert _commit_check(commits, COMMIT_MESSAGES).problems == (
        "no commit has the message `Report (sv-lending-003-report)`",
    )
    assert _commit_check(conforming_commits(4), COMMIT_MESSAGES).problems == (
        "no commit has the message `Archive plan lending`",
    )


def test_reworded_extra_repeated_and_reordered_commits_are_named() -> None:
    reworded = conforming_commits()
    reworded[0] = Commit(reworded[0].hash, "Add loans (sv-lending-001-loans)")
    extra = [*conforming_commits(), Commit("f" * 40, "Tidy up")]
    repeated = [*conforming_commits(), Commit("f" * 40, COMMIT_MESSAGES[0])]
    reordered = conforming_commits()
    reordered[0], reordered[1] = reordered[1], reordered[0]

    assert _commit_check(reworded, COMMIT_MESSAGES).problems == (
        "no commit has the message `Loans (sv-lending-001-loans)`",
        "commit 1111111 `Add loans (sv-lending-001-loans)` was not announced",
    )
    assert _commit_check(extra, COMMIT_MESSAGES).problems == (
        "commit fffffff `Tidy up` was not announced",
    )
    assert "a message was committed more than once" in _problems(
        _commit_check(repeated, COMMIT_MESSAGES)
    )
    assert "the commits are in the order" in _problems(_commit_check(reordered, COMMIT_MESSAGES))


def test_worktree_must_be_clean_after_completion_and_after_the_archive() -> None:
    result = _commit_check(conforming_commits(), COMMIT_MESSAGES, ["?? shelf/report.py"])

    assert result.problems == ("the worktree is not clean: ['?? shelf/report.py']",)


# Usage


CALL = (1_000, 200, 3_000, 40_000)


def _usage_session() -> tuple[dict[str, Any], StreamSummary]:
    """A session whose five delegations each made two calls of :data:`CALL`, and its state."""
    lines = [init_line()]
    for number, stage in enumerate(STAGES):
        lines += delegation_lines(stage, number, usage=CALL)
    state = conforming_state()
    for number, recorded in enumerate(state["items"]["001"]["attempts"]):
        model = MODELS[DEFAULT_ROUTING[recorded["stage"]][0]]
        recorded["usage"] = {
            "source": "claude-code-transcript",
            "workerIds": [agent_id(number)],
            "calls": 2,
            "models": [
                {
                    "model": model,
                    "inputTokens": 2 * CALL[0],
                    "outputTokens": 2 * CALL[1],
                    "cacheWriteTokens": 2 * CALL[2],
                    "cacheReadTokens": 2 * CALL[3],
                }
            ],
            "costMicroUsd": None,
        }
    return state, _summary(lines)


def test_usage_equal_to_the_stream() -> None:
    state, summary = _usage_session()

    result = checks.check_usage(state, [summary])

    assert result.passed, result.problems
    assert "item 001 explore #1: 88400 tokens, equal to the stream" in result.facts
    assert "item 002 explore #1: no usage recorded" in result.facts


def test_a_call_repeated_on_several_lines_is_counted_once() -> None:
    state, _ = _usage_session()
    lines = [init_line()]
    for number, stage in enumerate(STAGES):
        delegated = delegation_lines(stage, number, usage=CALL)
        lines += [*delegated[:2], delegated[1], *delegated[2:]]

    assert checks.check_usage(state, [_summary(lines)]).passed


def test_usage_that_differs_from_the_stream_is_named() -> None:
    state, summary = _usage_session()
    state["items"]["001"]["attempts"][2]["usage"]["models"][0]["outputTokens"] += 1

    problems = checks.check_usage(state, [summary]).problems

    assert len(problems) == 1
    assert problems[0].startswith("item 001 apply #1 records ")


def test_unknown_worker_and_missing_usage_are_named() -> None:
    state, summary = _usage_session()
    state["items"]["001"]["attempts"][0]["usage"]["workerIds"] = ["invented"]

    problems = _problems(checks.check_usage(state, [summary]))
    assert "item 001 explore #1 names worker `invented`, which no delegation returned" in problems

    assert checks.check_usage(conforming_state(), [summary]).problems == (
        "no attempt records a usage",
    )

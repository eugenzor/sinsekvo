"""Synthetic sessions for the unit tests of the smoke harness.

The builders produce what a conforming three-item session leaves behind:
the lines of a ``stream-json`` output, the state document, the event log
and the observations of OpenSpec's directories. Tests alter one detail and
expect the matching check to name it.
"""

import json
from typing import Any

from tests.smoke.checks import DEFAULT_ROUTING, STAGES, WORKERS, Commit

PLAN_ID = "lending"
ITEMS: list[dict[str, Any]] = [
    {"id": "001", "title": "Loans", "changeId": "sv-lending-001-loans", "dependsOn": []},
    {"id": "002", "title": "Overdue", "changeId": "sv-lending-002-overdue", "dependsOn": ["001"]},
    {"id": "003", "title": "Report", "changeId": "sv-lending-003-report", "dependsOn": ["002"]},
]
MODELS = {
    "fable": "claude-fable-5-2",
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
}
RUN_1 = "11111111-1111-4111-8111-111111111111"
RUN_2 = "22222222-2222-4222-8222-222222222222"
TOKEN = "s3cr3tRunTokenValue0123456789abcdefghijklm"  # noqa: S105
SESSION_ID = "99b210dd-65f7-465a-a0d4-af890f26c380"
AT = "2026-12-05T10:00:00Z"


def _line(document: dict[str, Any]) -> str:
    return json.dumps(document)


def init_line(
    skills: tuple[str, ...] | None = None,
    agents: tuple[str, ...] | None = None,
    commands: tuple[str, ...] | None = None,
) -> str:
    from tests.smoke.checks import SKILLS, WORKFLOWS

    return _line(
        {
            "type": "system",
            "subtype": "init",
            "session_id": SESSION_ID,
            "model": MODELS["fable"],
            "permissionMode": "dontAsk",
            "claude_code_version": "2.1.332",
            "cwd": "/work/smoke/repo",
            "memory_paths": {"auto": "/home/someone/.claude/projects/x/memory/"},
            "skills": list(skills if skills is not None else (*SKILLS, "openspec-explore")),
            "agents": list(agents if agents is not None else (*WORKERS.values(), "Explore")),
            "slash_commands": list(
                commands
                if commands is not None
                else tuple(f"sinsekvo:{workflow}" for workflow in WORKFLOWS)
            ),
        }
    )


def assistant_line(
    tool: str,
    arguments: dict[str, Any],
    *,
    tool_use_id: str,
    parent: str | None = None,
    model: str = MODELS["fable"],
    message_id: str | None = None,
    usage: tuple[int, int, int, int] | None = None,
) -> str:
    message: dict[str, Any] = {
        "model": model,
        "content": [{"type": "tool_use", "id": tool_use_id, "name": tool, "input": arguments}],
    }
    if message_id is not None:
        message["id"] = message_id
    if usage is not None:
        message["usage"] = {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "cache_creation_input_tokens": usage[2],
            "cache_read_input_tokens": usage[3],
        }
    return _line(
        {
            "type": "assistant",
            "session_id": SESSION_ID,
            "parent_tool_use_id": parent,
            "message": message,
        }
    )


def text_line(text: str, *, parent: str | None = None, model: str = MODELS["fable"]) -> str:
    return _line(
        {
            "type": "assistant",
            "session_id": SESSION_ID,
            "parent_tool_use_id": parent,
            "message": {"model": model, "content": [{"type": "text", "text": text}]},
        }
    )


def result_line_of_tool(tool_use_id: str, content: str, *, parent: str | None = None) -> str:
    return _line(
        {
            "type": "user",
            "session_id": SESSION_ID,
            "parent_tool_use_id": parent,
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": content}]
            },
        }
    )


def final_line(
    text: str = "Done.",
    *,
    denials: tuple[tuple[str, dict[str, Any]], ...] = (),
    error: bool = False,
) -> str:
    return _line(
        {
            "type": "result",
            "session_id": SESSION_ID,
            "subtype": "error_during_execution" if error else "success",
            "is_error": error,
            "num_turns": 12,
            "total_cost_usd": 1.25,
            "result": text,
            "permission_denials": [
                {"tool_name": tool, "tool_use_id": "x", "tool_input": arguments}
                for tool, arguments in denials
            ],
        }
    )


def delegation_lines(
    stage: str,
    number: int,
    *,
    worker: str | None = None,
    model: str | None = None,
    skill: str | None = None,
    usage: tuple[int, int, int, int] | None = None,
) -> list[str]:
    """The parent's delegation of one stage and what its worker did, as stream lines.

    With ``usage``, each of the worker's two model calls states those token
    counts, and the Agent tool's result names the worker's agent ID
    (:func:`agent_id`).
    """
    from tests.smoke.checks import STAGE_SKILLS

    name = worker or WORKERS[stage]
    ran_on = model or MODELS[DEFAULT_ROUTING[stage][0]]
    identifier = f"toolu_agent_{number}"
    loaded = skill if skill is not None else STAGE_SKILLS.get(name, "sinsekvo-verify")
    return [
        assistant_line(
            "Agent",
            {"subagent_type": name, "prompt": f"Sinsekvo stage delegation\nStage: {stage}"},
            tool_use_id=identifier,
        ),
        assistant_line(
            "Skill",
            {"skill": loaded},
            tool_use_id=f"toolu_skill_{number}",
            parent=identifier,
            model=ran_on,
            message_id=None if usage is None else f"msg_{number}_1",
            usage=usage,
        ),
        assistant_line(
            "Bash",
            {"command": "python -m pytest -q"},
            tool_use_id=f"toolu_bash_{number}",
            parent=identifier,
            model=ran_on,
            message_id=None if usage is None else f"msg_{number}_2",
            usage=usage,
        ),
        result_line_of_tool(f"toolu_bash_{number}", "6 passed in 0.02s", parent=identifier),
        result_line_of_tool(
            identifier,
            f"Outcome: passed\nModel: {ran_on}"
            + ("" if usage is None else f"\nagentId: {agent_id(number)}"),
        ),
    ]


def agent_id(number: int) -> str:
    """The agent ID the host returns for the worker of delegation ``number``."""
    return f"a{number:02d}f3c9e1b7d"


def apply_stream(*, with_result: bool = True, first: int = 0) -> list[str]:
    """A session that loads the apply skill, starts a run and delegates every stage once."""
    lines = [
        init_line(),
        assistant_line("Skill", {"skill": "sinsekvo-apply"}, tool_use_id="toolu_skill"),
        assistant_line(
            "Bash",
            {"command": f"sinsekvo run start {PLAN_ID} --owner-pid 4242 --json"},
            tool_use_id="toolu_start",
        ),
        result_line_of_tool(
            "toolu_start", json.dumps({"runId": RUN_1, "runToken": TOKEN}, indent=2)
        ),
        assistant_line(
            "Bash",
            {"command": f"sinsekvo run heartbeat {PLAN_ID} --run-id {RUN_1} --run-token {TOKEN}"},
            tool_use_id="toolu_heartbeat",
        ),
    ]
    for number, stage in enumerate(STAGES, first):
        lines += delegation_lines(stage, number)
    evidence = f"/work/smoke/repo/sinsekvo/.runtime/{PLAN_ID}/evidence/item-001-explore-1.json"
    lines.append(assistant_line("Write", {"file_path": evidence}, tool_use_id="toolu_write"))
    if with_result:
        lines.append(final_line("The plan is completed."))
    return lines


def attempt(
    stage: str, number: int = 1, *, run: str = RUN_1, result: str = "passed", **provenance: Any
) -> dict[str, Any]:
    model, effort = DEFAULT_ROUTING[stage]
    closed = result != "open"
    return {
        "stage": stage,
        "number": number,
        "runId": run,
        "result": result,
        "startedAt": AT,
        "finishedAt": AT if closed else None,
        "provenance": {
            "worker": WORKERS[stage],
            "requestedModel": model,
            "requestedEffort": effort,
            "observedModel": MODELS[model] if closed else None,
            "observedEffort": "unknown" if closed else None,
            **provenance,
        },
    }


def conforming_state() -> dict[str, Any]:
    """A completed plan whose first run was interrupted during the apply stage of item 002."""
    routing = {
        stage: {"worker": WORKERS[stage], "model": model, "effort": effort}
        for stage, (model, effort) in DEFAULT_ROUTING.items()
    }
    run = {"startedAt": AT, "routing": routing, "skillVersions": {"sinsekvo-apply": "1"}}
    items = {
        "001": {"status": "completed", "stage": "done", "attempts": [attempt(s) for s in STAGES]},
        "002": {
            "status": "completed",
            "stage": "done",
            "attempts": [
                attempt("explore"),
                attempt("propose"),
                attempt("apply"),
                attempt("verify", run=RUN_2),
                attempt("archive", run=RUN_2),
            ],
        },
        "003": {
            "status": "completed",
            "stage": "done",
            "attempts": [attempt(s, run=RUN_2) for s in STAGES],
        },
    }
    return {
        "planId": PLAN_ID,
        "status": "completed",
        "run": None,
        "runs": [
            {**run, "runId": RUN_1, "endedAt": AT, "endReason": "interrupted"},
            {**run, "runId": RUN_2, "endedAt": AT, "endReason": "released"},
        ],
        "items": items,
        "final": {
            "status": "completed",
            "stage": "done",
            "attempts": [attempt("verify", run=RUN_2)],
        },
    }


def interrupted_state() -> dict[str, Any]:
    """The state at the moment of the kill: item 001 completed, item 002 with an open apply."""
    state = conforming_state()
    state.update(status="running", run=state["runs"][0])
    state["runs"] = [{**state["runs"][0], "endedAt": None, "endReason": None}]
    state["items"]["002"] = {
        "status": "running",
        "stage": "apply",
        "attempts": [attempt("explore"), attempt("propose"), attempt("apply", result="open")],
    }
    state["items"]["003"] = {"status": "pending", "stage": "explore", "attempts": []}
    state["final"] = {"status": "pending", "stage": "verify", "attempts": []}
    return state


def conforming_events() -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    def add(kind: str, item_id: str | None, **data: Any) -> None:
        events.append(
            {
                "eventId": f"event-{len(events)}",
                "type": kind,
                "itemId": item_id,
                "at": AT,
                "data": data,
            }
        )

    add("plan.approved", None)
    add("run.started", None)
    for item in ITEMS:
        for stage in STAGES:
            add("stage.started", item["id"], stage=stage, attempt=1)
            if stage == "archive":
                add("item.completed", item["id"], attempt=1, archivePath=f"a/{item['changeId']}")
            else:
                evidence = f"sinsekvo/.runtime/{PLAN_ID}/evidence/item-{item['id']}-{stage}-1.json"
                add("stage.passed", item["id"], stage=stage, attempt=1, evidence=evidence)
    add("stage.started", None, stage="verify", attempt=1)
    add("plan.completed", None)
    add("run.released", None)
    return events


def conforming_evidence() -> dict[str, dict[str, Any]]:
    return {
        f"sinsekvo/.runtime/{PLAN_ID}/evidence/item-{item['id']}-verify-1.json": {
            "kind": "verification",
            "outcome": "passed",
            "checks": [{"argv": ["python", "-m", "pytest", "-q"], "exitCode": 0}],
            "criteria": [{"criterion": "It works.", "result": "met"}],
        }
        for item in ITEMS
    }


def conforming_observations() -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = [
        {"at": AT, "phase": "apply", "active": [], "archived": []}
    ]
    archived: list[str] = []
    for item in ITEMS:
        observations.append(
            {"at": AT, "phase": "apply", "active": [item["changeId"]], "archived": list(archived)}
        )
        archived.append(f"2026-12-05-{item['changeId']}")
        observations.append({"at": AT, "phase": "apply", "active": [], "archived": list(archived)})
    return observations


COMMIT_MESSAGES = [
    "Loans (sv-lending-001-loans)",
    "Overdue (sv-lending-002-overdue)",
    "Report (sv-lending-003-report)",
    "Final report (lending)",
    "Archive plan lending",
]


def conforming_commits(count: int = len(COMMIT_MESSAGES)) -> list[Commit]:
    """The first ``count`` commits of a conforming session, each with its one-line message."""
    return [
        Commit(f"{number:x}" * 40, message)
        for number, message in enumerate(COMMIT_MESSAGES[:count], 1)
    ]


def git_log(commits: list[Commit]) -> str:
    """What ``git log -z --reverse --format=%H%n%B`` prints for ``commits``."""
    return "\0".join(f"{commit.hash}\n{commit.message}\n" for commit in commits)

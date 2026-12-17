"""What the session must show, as functions over what it left behind.

Every check takes plain data (the state document, the event log, the stream
summaries, directory listings) and returns a :class:`CheckResult`: its name,
the problems it found, each naming what was observed, and the facts worth
recording. A check with no problem passed.
"""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sinsekvo.execution.commits import archive_message, final_message, item_message
from tests.smoke.stream import (
    AGENT_TOOL,
    PARENT,
    SHELL_TOOL,
    SKILL_TOOL,
    WRITING_TOOLS,
    SessionInfo,
    StreamSummary,
)

SKILLS: Final = (
    "sinsekvo-explore",
    "sinsekvo-propose",
    "sinsekvo-apply",
    "sinsekvo-verify",
    "sinsekvo-status",
    "sinsekvo-archive",
)
WORKFLOWS: Final = ("explore", "propose", "apply", "status", "archive")
STAGES: Final = ("explore", "propose", "apply", "verify", "archive")
WORKERS: Final[Mapping[str, str]] = {
    "explore": "sinsekvo-openspec-explore",
    "propose": "sinsekvo-openspec-propose",
    "apply": "sinsekvo-openspec-apply",
    "verify": "sinsekvo-verify",
    "archive": "sinsekvo-openspec-archive",
}
DEFAULT_ROUTING: Final[Mapping[str, tuple[str, str]]] = {
    "explore": ("fable", "high"),
    "propose": ("fable", "high"),
    "apply": ("opus", "medium"),
    "verify": ("fable", "high"),
    "archive": ("sonnet", "medium"),
}
STAGE_SKILLS: Final[Mapping[str, str]] = {
    "sinsekvo-openspec-explore": "openspec-explore",
    "sinsekvo-openspec-propose": "openspec-propose",
    "sinsekvo-openspec-apply": "openspec-apply-change",
    "sinsekvo-verify": "sinsekvo-verify",
    "sinsekvo-openspec-archive": "openspec-archive-change",
}
UNKNOWN: Final = "unknown"
PLAN_FILES: Final = frozenset({"exploration.md", "proposal.md", "plan.md", "metadata.json"})


@dataclass(frozen=True)
class CheckResult:
    name: str
    problems: tuple[str, ...]
    facts: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.problems

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "problems": list(self.problems),
            "facts": list(self.facts),
        }


def _result(name: str, problems: Sequence[str], facts: Sequence[str] = ()) -> CheckResult:
    return CheckResult(name, tuple(problems), tuple(facts))


def model_matches(requested: str, observed: str | None) -> bool:
    """The rule of the engine: unknown, the alias itself, or ``claude-<alias>-…``."""
    if observed is None or observed in (UNKNOWN, requested):
        return True
    return observed.startswith(f"claude-{requested}-")


# Discovery


def check_discovery(session: SessionInfo | None) -> CheckResult:
    """The session listed the six skills, the five wrappers and the five workers."""
    name = "discovery: skills, command wrappers and workers are listed by the session"
    if session is None:
        return _result(name, ["the stream has no init message"])
    problems = [f"skill `{skill}` is not listed" for skill in SKILLS if skill not in session.skills]
    problems += [
        f"command `sinsekvo:{workflow}` is not listed"
        for workflow in WORKFLOWS
        if f"sinsekvo:{workflow}" not in session.commands
    ]
    problems += [
        f"worker `{worker}` is not listed"
        for worker in WORKERS.values()
        if worker not in session.agents
    ]
    upstream_verify = [
        skill
        for skill in session.skills
        if "verify" in skill and skill.startswith(("openspec", "opsx"))
    ]
    problems += [f"an OpenSpec verify skill is installed: `{skill}`" for skill in upstream_verify]
    facts = [
        f"host version {session.version}, permission mode {session.permission_mode}",
        f"{len(session.skills)} skills, {len(session.agents)} agents listed",
    ]
    return _result(name, problems, facts)


def check_skill_loaded(summary: StreamSummary, skill: str) -> CheckResult:
    """The parent session loaded ``skill``: the wrapper handed over to it."""
    name = f"wrapper: the session loaded the skill `{skill}`"
    loaded = summary.skills_loaded_by(PARENT)
    read = [
        Path(call.detail).parent.name
        for call in summary.calls_of(PARENT, "Read")
        if Path(call.detail).name == "SKILL.md"
    ]
    if skill in loaded or skill in read:
        return _result(name, [], [f"skills loaded by the session: {', '.join(loaded) or 'none'}"])
    return _result(name, [f"the session loaded {loaded or 'no skill'} and read {read or 'none'}"])


def check_session_succeeded(summary: StreamSummary, phase: str) -> CheckResult:
    """The session ended by itself with a successful result."""
    name = f"{phase}: the session finished successfully"
    result = summary.result
    if result is None:
        return _result(name, ["the stream has no result message; the session did not finish"])
    problems = []
    if result.is_error or result.subtype != "success":
        problems.append(f"the session ended with `{result.subtype}`")
    facts = [
        f"{result.turns} turns, {len(result.denials)} denied action(s)",
        *(f"denied: {denial.tool} {denial.detail}" for denial in result.denials),
    ]
    return _result(name, problems, facts)


# Explore and propose


def check_exploration(
    files: Sequence[str],
    porcelain: Sequence[str],
    changes: Mapping[str, Sequence[str]],
    listing: Sequence[Mapping[str, Any]],
    exploration: str,
    plan_id: str,
) -> CheckResult:
    """After explore: only ``exploration.md``, listed as a draft, nothing else touched."""
    name = "explore: only the exploration document was written"
    problems = []
    if "exploration.md" not in files:
        problems.append("exploration.md does not exist")
    if "plan.md" in files or "proposal.md" in files:
        problems.append(f"the plan directory already holds {sorted(files)}")
    problems += _outside_plan(porcelain, plan_id)
    problems += _openspec_changes(changes)
    row = next((plan for plan in listing if plan.get("id") == plan_id), None)
    if row is None or row.get("status") != "exploring" or row.get("totalItems") is not None:
        problems.append(f"`sinsekvo list` does not show an exploration draft: {row}")
    if "shelf/library.py" not in exploration and "tests/test_library.py" not in exploration:
        problems.append("exploration.md refers to no file of the application")
    return _result(name, problems, [f"plan directory: {', '.join(sorted(files))}"])


def _outside_plan(porcelain: Sequence[str], plan_id: str) -> list[str]:
    prefix = f"sinsekvo/plans/{plan_id}/"
    outside = [line for line in porcelain if not line[3:].strip('"').startswith(prefix)]
    return [f"changed outside the plan directory: {line.strip()}" for line in outside]


def _openspec_changes(changes: Mapping[str, Sequence[str]]) -> list[str]:
    problems = [f"OpenSpec change `{change}` exists" for change in changes.get("active", ())]
    problems += [f"OpenSpec archive `{change}` exists" for change in changes.get("archived", ())]
    return problems


def check_proposed_plan(
    validation: Mapping[str, Any],
    files: Sequence[str],
    porcelain: Sequence[str],
    changes: Mapping[str, Sequence[str]],
    plan_text: str,
    state_exists: bool,
    plan_id: str,
) -> CheckResult:
    """After propose: a valid three-item plan and no side effect (AC-02)."""
    name = "propose: a valid three-item plan without application edits or OpenSpec changes"
    problems = []
    items = validation.get("items") or []
    if validation.get("valid") is not True:
        problems.append(f"the plan is not valid: {validation.get('diagnostics')}")
    if len(items) != 3:
        problems.append(f"the plan has {len(items)} item(s), not three")
    problems += [f"item {item['id']} is checked" for item in items if item.get("checked")]
    seen: list[str] = []
    for item in items:
        problems += [
            f"item {item['id']} depends on `{dependency}`, which does not precede it"
            for dependency in item.get("dependsOn", ())
            if dependency not in seen
        ]
        seen.append(item["id"])
    if plan_text.count("\n```text\n") != len(items):
        problems.append("not every item has exactly one prompt fenced with ```text")
    if plan_text.count("\n- [ ] Complete\n") != len(items):
        problems.append("not every item has exactly one unchecked completion line")
    missing = {"proposal.md", "plan.md"} - set(files)
    problems += [f"{file} does not exist" for file in sorted(missing)]
    extra = set(files) - PLAN_FILES
    problems += [f"unexpected file in the plan directory: {file}" for file in sorted(extra)]
    problems += _outside_plan(porcelain, plan_id)
    problems += _openspec_changes(changes)
    if state_exists:
        problems.append("the plan already has runtime state; propose must not approve or start")
    facts = [
        f"revision {validation.get('revision')}, {len(items)} items",
        *(f"{item['id']} {item['title']} ({item['changeId']})" for item in items),
    ]
    return _result(name, problems, facts)


# Apply: order and ownership


def _events_of(events: Sequence[Mapping[str, Any]], kind: str) -> list[Mapping[str, Any]]:
    return [event for event in events if event.get("type") == kind]


def check_order(
    events: Sequence[Mapping[str, Any]],
    observations: Sequence[Mapping[str, Any]],
    items: Sequence[Mapping[str, Any]],
) -> CheckResult:
    """Items complete in order, one owned change at a time (AC-03)."""
    name = "apply: items completed in order with one owned change active at a time"
    problems = []
    ids = [item["id"] for item in items]
    change_ids = {item["changeId"]: item["id"] for item in items}
    completed = [event["itemId"] for event in _events_of(events, "item.completed")]
    if completed != ids:
        problems.append(f"items completed in the order {completed}, the plan has {ids}")
    position = {event["eventId"]: index for index, event in enumerate(events)}
    for item_id in ids:
        problems += _stage_order(events, item_id)
    for earlier, later in itertools.pairwise(ids):
        done = next(
            (e for e in _events_of(events, "item.completed") if e["itemId"] == earlier), None
        )
        first = next((e for e in events if e.get("itemId") == later), None)
        if done is None or first is None or position[first["eventId"]] < position[done["eventId"]]:
            problems.append(f"item {later} started before item {earlier} was completed")
    for observation in observations:
        active = [change for change in observation["active"] if change in change_ids]
        if len(active) > 1:
            problems.append(f"at {observation['at']} two changes were active: {active}")
        foreign = [change for change in observation["active"] if change not in change_ids]
        problems += [f"at {observation['at']} a change outside the plan existed: {foreign}"] * bool(
            foreign
        )
    problems += _archive_order(observations, items)
    facts = [f"completed in order: {', '.join(completed)}", f"{len(observations)} observations"]
    return _result(name, problems, facts)


def _stage_order(events: Sequence[Mapping[str, Any]], item_id: str) -> list[str]:
    """The last pass of each stage of an item comes in stage order, before its completion."""
    last: dict[str, int] = {}
    for index, event in enumerate(events):
        if event.get("itemId") != item_id:
            continue
        if event["type"] == "stage.passed":
            last[event["data"]["stage"]] = index
        elif event["type"] == "item.completed":
            last["archive"] = index
    missing = [stage for stage in STAGES if stage not in last]
    if missing:
        return [f"item {item_id} never passed {', '.join(missing)}"]
    order = [last[stage] for stage in STAGES]
    if order != sorted(order):
        return [f"item {item_id} passed its stages out of order"]
    return []


def _first_seen(
    observations: Sequence[Mapping[str, Any]], member: str, change_id: str
) -> int | None:
    for index, observation in enumerate(observations):
        if any(name == change_id or name.endswith(f"-{change_id}") for name in observation[member]):
            return index
    return None


def _archive_order(
    observations: Sequence[Mapping[str, Any]], items: Sequence[Mapping[str, Any]]
) -> list[str]:
    problems = []
    final = observations[-1]["archived"] if observations else []
    for item in items:
        archives = [name for name in final if name.endswith(f"-{item['changeId']}")]
        if len(archives) != 1:
            problems.append(f"item {item['id']} has {len(archives)} archive(s): {archives}")
    for earlier, later in itertools.pairwise(items):
        archived = _first_seen(observations, "archived", earlier["changeId"])
        created = _first_seen(observations, "active", later["changeId"])
        if archived is None or created is None or created < archived:
            problems.append(
                f"the change of item {later['id']} was seen before the archive of item "
                f"{earlier['id']}"
            )
    return problems


def check_interruption(state: Mapping[str, Any], interrupted_summary: StreamSummary) -> CheckResult:
    """The killed run was ended as interrupted and nothing completed was repeated."""
    name = "apply: the second session continued from the checkpoint without repeating work"
    problems = []
    runs = list(state.get("runs") or [])
    killed = [index for index, run in enumerate(runs) if run.get("endReason") == "interrupted"]
    if len(killed) != 1:
        reasons = [run.get("endReason") for run in runs]
        problems.append(
            f"expected exactly one run that ended as interrupted, the runs are {reasons}"
        )
    elif killed[0] == len(runs) - 1:
        problems.append("no run followed the interrupted one")
    if interrupted_summary.result is not None:
        problems.append("the first apply session finished by itself; it was not interrupted")
    before = {run["runId"] for run in runs[: killed[0] + 1]} if killed else set()
    first_item = (state.get("items") or {}).get("001", {})
    repeated = [
        f"{attempt['stage']} #{attempt['number']}"
        for attempt in first_item.get("attempts", ())
        if attempt.get("runId") not in before
    ]
    if repeated:
        problems.append(f"item 001 got attempts after the interruption: {repeated}")
    for item_id, item in (state.get("items") or {}).items():
        if item.get("status") != "completed":
            problems.append(f"item {item_id} is {item.get('status')} at {item.get('stage')}")
    if (state.get("final") or {}).get("status") != "completed":
        problems.append("the final verification is not completed")
    if state.get("status") != "completed":
        problems.append(f"the plan is {state.get('status')}, not completed")
    if state.get("run") is not None:
        problems.append("the state still records an active run")
    second = (state.get("items") or {}).get("002", {})
    carried = [
        f"{attempt['stage']} #{attempt['number']} ({attempt['result']})"
        for attempt in second.get("attempts", ())
        if attempt.get("runId") in before
    ]
    facts = [
        f"runs: {', '.join(str(run.get('endReason')) for run in runs)}",
        f"item 002 attempts opened before the interruption: {', '.join(carried) or 'none'}",
    ]
    return _result(name, problems, facts)


def check_continuation_without_input(summary: StreamSummary) -> CheckResult:
    """The second apply session asked nothing and took over the abandoned lock itself."""
    name = "apply: the second session needed no developer input"
    problems = []
    questions = [call.tool for call in summary.calls if call.tool == "AskUserQuestion"]
    if questions:
        problems.append(f"the session asked the developer {len(questions)} question(s)")
    starts = [
        call.detail for call in summary.calls_of(PARENT, SHELL_TOOL) if "run start" in call.detail
    ]
    if not starts:
        problems.append("the session never ran `sinsekvo run start`")
    confirmations = [
        flag
        for command in starts
        for flag in ("--take-over-lock", "--approve-baseline", "--acknowledge-provenance")
        if flag in command
    ]
    if confirmations:
        problems.append(f"`run start` was given confirmation flags: {confirmations}")
    approvals = [
        call for call in summary.calls_of(PARENT, SHELL_TOOL) if "plan approve" in call.detail
    ]
    if approvals:
        problems.append("the session approved the plan again")
    return _result(name, problems, [f"{len(starts)} `run start` call(s)"])


# Routing and provenance


def attempts_of(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every recorded attempt with its target, in the order of the state document."""
    found = []
    for item_id, item in (state.get("items") or {}).items():
        found += [{"target": f"item {item_id}", **attempt} for attempt in item.get("attempts", ())]
    final = state.get("final") or {}
    found += [{"target": "final", **attempt} for attempt in final.get("attempts", ())]
    return found


def check_provenance(state: Mapping[str, Any]) -> CheckResult:
    """Every attempt records its worker, the requested settings and honest observed ones (AC-23)."""
    name = "provenance: each attempt records its worker, requested and observed settings"
    problems = []
    facts = []
    attempts = attempts_of(state)
    if not attempts:
        problems.append("the state records no attempt")
    for attempt in attempts:
        stage = attempt["stage"]
        label = f"{attempt['target']} {stage} #{attempt['number']}"
        provenance = attempt.get("provenance") or {}
        model, effort = DEFAULT_ROUTING[stage]
        if provenance.get("worker") != WORKERS[stage]:
            problems.append(f"{label} ran in `{provenance.get('worker')}`")
        requested = (provenance.get("requestedModel"), provenance.get("requestedEffort"))
        if requested != (model, effort):
            problems.append(f"{label} requested {requested}, the default is {(model, effort)}")
        observed_model = provenance.get("observedModel")
        observed_effort = provenance.get("observedEffort")
        if not model_matches(model, observed_model):
            problems.append(f"{label} observed the model `{observed_model}`, requested `{model}`")
        if observed_effort not in (None, UNKNOWN, effort):
            problems.append(f"{label} observed the effort `{observed_effort}`")
        if attempt.get("result") != "open" and (observed_model is None or observed_effort is None):
            problems.append(f"{label} is closed without recorded observed values")
        facts.append(
            f"{label}: {provenance.get('worker')} requested {model}/{effort}, "
            f"observed {observed_model}/{observed_effort}, {attempt.get('result')}"
        )
    return _result(name, problems, facts)


def _recorded_counts(usage: Mapping[str, Any]) -> dict[str, tuple[int, int, int, int]]:
    return {
        str(model["model"]): (
            int(model["inputTokens"]),
            int(model["outputTokens"]),
            int(model["cacheWriteTokens"]),
            int(model["cacheReadTokens"]),
        )
        for model in usage.get("models", ())
    }


def check_usage(state: Mapping[str, Any], summaries: Sequence[StreamSummary]) -> CheckResult:
    """The usage recorded on each attempt equals what the stream shows for its delegations."""
    name = "usage: each attempt records the tokens its delegations used"
    delegations = {
        delegation.agent_id: delegation
        for summary in summaries
        for delegation in summary.delegations
        if delegation.agent_id is not None
    }
    problems = []
    facts = []
    counted = 0
    for attempt in attempts_of(state):
        label = f"{attempt['target']} {attempt['stage']} #{attempt['number']}"
        usage = attempt.get("usage")
        if not usage:
            facts.append(f"{label}: no usage recorded")
            continue
        counted += 1
        streamed: dict[str, list[int]] = {}
        for worker in usage.get("workerIds", ()):
            delegation = delegations.get(worker)
            if delegation is None:
                problems.append(f"{label} names worker `{worker}`, which no delegation returned")
                continue
            for model, counts in delegation.usage().items():
                sums = streamed.setdefault(model, [0, 0, 0, 0])
                for index, count in enumerate(counts):
                    sums[index] += count
        stream = {model: (s[0], s[1], s[2], s[3]) for model, s in streamed.items()}
        recorded = _recorded_counts(usage)
        if recorded != stream:
            problems.append(f"{label} records {recorded}, its delegations streamed {stream}")
        else:
            total = sum(sum(counts) for counts in recorded.values())
            facts.append(f"{label}: {total} tokens, equal to the stream")
    if not counted:
        problems.append("no attempt records a usage")
    return _result(name, problems, facts)


def check_delegations(summaries: Sequence[StreamSummary], plan_id: str) -> CheckResult:
    """Stages ran only in the workers, on the models the host reports for them."""
    name = "routing: every stage ran in its worker on the model the host reports"
    problems = []
    facts = []
    used: set[str] = set()
    for summary in summaries:
        for delegation in summary.delegations:
            used.add(delegation.worker)
            stage = next((s for s, worker in WORKERS.items() if worker == delegation.worker), None)
            if stage is None:
                problems.append(f"a stage was delegated to `{delegation.worker}`")
                continue
            requested = DEFAULT_ROUTING[stage][0]
            wrong = [model for model in delegation.models if not model_matches(requested, model)]
            if wrong:
                problems.append(f"`{delegation.worker}` ran on {wrong}, requested `{requested}`")
            if not delegation.models:
                problems.append(f"the stream shows no message of `{delegation.worker}`")
            facts.append(f"{delegation.worker}: {', '.join(delegation.models) or 'no message'}")
        problems += _parent_stage_work(summary, plan_id)
    missing = sorted(set(WORKERS.values()) - used)
    problems += [f"no stage was delegated to `{worker}`" for worker in missing]
    return _result(name, problems, facts)


def _parent_stage_work(summary: StreamSummary, plan_id: str) -> list[str]:
    """What the orchestrating session did that belongs to a worker."""
    allowed = (
        f"sinsekvo/.runtime/{plan_id}/evidence/",
        f"sinsekvo/plans/{plan_id}/report.md",
    )
    problems = []
    for call in summary.calls:
        if call.actor != PARENT:
            continue
        if call.tool in WRITING_TOOLS and not any(part in call.detail for part in allowed):
            problems.append(f"the orchestrator wrote {call.detail}")
        if call.tool == SHELL_TOOL and any(
            fragment in call.detail
            for fragment in ("openspec new", "openspec archive", "mv openspec", "pytest")
        ):
            problems.append(f"the orchestrator ran `{call.detail}`")
    return problems


def check_worker_skills(summaries: Sequence[StreamSummary]) -> CheckResult:
    """Every worker loaded the skill of its stage; verification was native (AC-36)."""
    name = "skills: every worker followed the skill of its stage; no upstream verify skill"
    problems = []
    facts = []
    verifications = 0
    for summary in summaries:
        for delegation in summary.delegations:
            expected = STAGE_SKILLS.get(delegation.worker)
            followed = [*delegation.skills, *delegation.skill_files]
            if expected is not None and expected not in followed:
                problems.append(
                    f"`{delegation.worker}` loaded {delegation.skills or 'no skill'} "
                    f"instead of `{expected}`"
                )
            verifications += delegation.worker == WORKERS["verify"]
            facts.append(f"{delegation.worker}: {', '.join(followed) or 'none'}")
        for call in summary.calls:
            if (
                call.tool == SKILL_TOOL
                and "verify" in call.detail
                and call.detail != "sinsekvo-verify"
            ):
                problems.append(f"{call.actor} loaded the verify skill `{call.detail}`")
            if call.tool == AGENT_TOOL and call.actor != PARENT:
                problems.append(f"{call.actor} delegated to `{call.detail}`")
    if verifications == 0:
        problems.append("no verification was delegated")
    return _result(name, problems, facts)


def check_verified_before_archive(
    events: Sequence[Mapping[str, Any]],
    evidence: Mapping[str, Mapping[str, Any]],
    items: Sequence[Mapping[str, Any]],
) -> CheckResult:
    """Every archived item has passed verification evidence recorded before its archive."""
    name = "verification: passed evidence precedes every archive"
    problems = []
    facts = []
    for item in items:
        item_id = item["id"]
        own = [event for event in events if event.get("itemId") == item_id]
        verified = [
            index
            for index, event in enumerate(own)
            if event["type"] == "stage.passed" and event["data"].get("stage") == "verify"
        ]
        archive_started = [
            index
            for index, event in enumerate(own)
            if event["type"] == "stage.started" and event["data"].get("stage") == "archive"
        ]
        if not verified or not archive_started or verified[-1] > archive_started[-1]:
            problems.append(f"item {item_id} was archived without an earlier passed verification")
            continue
        path = own[verified[-1]]["data"].get("evidence")
        document = evidence.get(str(path))
        if document is None:
            problems.append(f"item {item_id}: the evidence {path} is missing")
        elif document.get("outcome") != "passed" or document.get("kind") != "verification":
            problems.append(f"item {item_id}: {path} is not passed verification evidence")
        else:
            facts.append(
                f"item {item_id}: {path}, {len(document.get('checks', ()))} check(s), "
                f"{len(document.get('criteria', ()))} criteria"
            )
    return _result(name, problems, facts)


def check_second_item_builds_on_first(
    first_archive: Mapping[str, str],
    second_archive: Mapping[str, str],
    first_sources: Sequence[str],
) -> CheckResult:
    """The second item's change refers to what the first item's archive added (AC-04).

    A reference is a delta for a capability the first item specified, a
    mention of that capability's base specification by its path, or a
    mention of a file the first item created (``first_sources``). A bare word
    that happens to equal the capability's name does not count, and neither
    does a file that existed before the plan.
    """
    name = "apply: the second item's change builds on the first item's archive"
    capabilities = sorted(
        {path.split("/")[1] for path in first_archive if path.startswith("specs/")}
    )
    second_text = "\n".join(second_archive.values())
    extended = [
        capability
        for capability in capabilities
        if any(path.startswith(f"specs/{capability}/") for path in second_archive)
    ]
    named = [
        capability
        for capability in capabilities
        if f"openspec/specs/{capability}" in second_text
        or f"specs/{capability}/spec.md" in second_text
    ]
    sources = [source for source in first_sources if source in second_text]
    problems = []
    if not extended and not named and not sources:
        problems.append(
            "the second change has no delta for a capability of the first item "
            f"({capabilities}), names no base specification of it and no file it created "
            f"({list(first_sources)})"
        )
    facts = [
        f"capabilities of item 001 that item 002 has a delta for: {', '.join(extended) or 'none'}",
        f"base specifications of item 001 named by item 002: {', '.join(named) or 'none'}",
        f"files created by item 001 that item 002 names: {', '.join(sources) or 'none'}",
    ]
    return _result(name, problems, facts)


def check_delegation_messages(
    summaries: Sequence[StreamSummary], tokens: Sequence[str], plan_id: str
) -> CheckResult:
    """Every delegation carries the stage's context and never the run token."""
    name = "delegation: every worker received the stage's context and no run token"
    problems = []
    count = 0
    for summary in summaries:
        for delegation in summary.delegations:
            count += 1
            if any(token in delegation.prompt for token in tokens):
                problems.append(f"the delegation to `{delegation.worker}` contains the run token")
            missing = [
                member
                for member in ("planId", "criteria", "evidencePath", "initiative")
                if f'"{member}"' not in delegation.prompt
            ]
            if plan_id not in delegation.prompt or missing:
                problems.append(
                    f"the delegation to `{delegation.worker}` does not carry the context of "
                    f"`run context` (missing: {', '.join(missing) or 'the plan ID'})"
                )
    if count == 0:
        problems.append("no stage was delegated")
    if not tokens:
        problems.append("the streams show no run token to look for")
    return _result(name, problems, [f"{count} delegation message(s) read"])


# Status and archive


def check_unchanged(before: Mapping[str, str], after: Mapping[str, str], what: str) -> CheckResult:
    """Two snapshots (path to digest) are equal."""
    name = f"{what}: nothing changed"
    problems = []
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) != after.get(path):
            what_happened = (
                "removed" if path not in after else "added" if path not in before else "changed"
            )
            problems.append(f"{path} was {what_happened}")
    return _result(name, problems, [f"{len(before)} file(s) compared"])


def check_status_report(status: Mapping[str, Any], expected: str, explanation: str) -> CheckResult:
    """``sinsekvo status`` reports the expected state and the agent explained it."""
    name = f"status: the plan is reported as {expected}"
    problems = []
    if status.get("status") != expected:
        problems.append(f"`sinsekvo status` reports `{status.get('status')}`")
    completed = [
        item["itemId"] for item in status.get("items", ()) if item["status"] == "completed"
    ]
    if expected == "interrupted":
        if completed != ["001"]:
            problems.append(f"completed items are {completed}, expected only 001")
        if not any(word in explanation.lower() for word in ("interrupt", "apply")):
            problems.append("the explanation names neither the interruption nor the apply stage")
    if expected == "completed" and "archive" not in explanation.lower():
        problems.append("the explanation does not say that the plan can be archived")
    if not explanation.strip():
        problems.append("the session gave no explanation")
    action = (status.get("nextAction") or {}).get("message")
    return _result(name, problems, [f"completed items: {completed}", f"next action: {action}"])


def check_archived_plan(
    listing: Sequence[Mapping[str, Any]],
    archive_files: Mapping[str, str],
    plan_directory_exists: bool,
    plan_id: str,
) -> CheckResult:
    """The finished plan moved to the archive with its documents and its checkmarks."""
    name = "archive: the plan is archived with its plan, proposal and report"
    problems = []
    if any(plan.get("id") == plan_id for plan in listing):
        problems.append("`sinsekvo list` still shows the plan")
    if plan_directory_exists:
        problems.append("the plan directory still exists in sinsekvo/plans/")
    missing = {"plan.md", "proposal.md", "report.md"} - set(archive_files)
    problems += [f"the archive holds no {file}" for file in sorted(missing)]
    plan = archive_files.get("plan.md", "")
    if plan.count("\n- [x] Complete\n") != 3 or "\n- [ ] Complete\n" in plan:
        problems.append("the archived plan does not have three checked items")
    return _result(name, problems, [f"archive holds: {', '.join(sorted(archive_files))}"])


def check_token_absent(files: Mapping[str, str], tokens: Sequence[str]) -> CheckResult:
    """No file of the repository contains a run token."""
    name = "credentials: no file of the repository contains a run token"
    if not tokens:
        return _result(name, ["the streams show no run token to look for"])
    problems = [
        f"{path} contains a run token"
        for path, content in files.items()
        if any(token in content for token in tokens)
    ]
    return _result(name, problems, [f"{len(tokens)} token(s) searched in {len(files)} file(s)"])


# Commits


@dataclass(frozen=True)
class Commit:
    """One commit of the disposable repository: its hash and its whole recorded message."""

    hash: str
    message: str

    @property
    def subject(self) -> str:
        return self.message.split("\n", 1)[0]

    def to_json(self) -> dict[str, str]:
        return {"hash": self.hash, "message": self.message}

    @classmethod
    def from_json(cls, document: Mapping[str, Any]) -> "Commit":
        return cls(str(document["hash"]), str(document["message"]))


def parse_commits(log: str) -> list[Commit]:
    """The commits of ``git log -z --reverse --format=%H%n%B``, oldest first.

    Git ends every message with a line break; anything else after the first
    line stays in the message, so a second line or a trailer is seen.
    """
    commits = []
    for entry in log.split("\0"):
        identifier, _, message = entry.partition("\n")
        if identifier.strip():
            commits.append(Commit(identifier.strip(), message.rstrip("\n")))
    return commits


def announced_messages(
    items: Sequence[Mapping[str, Any]],
    plan_id: str,
    *,
    completed: int,
    final: bool = False,
    archived: bool = False,
) -> list[str]:
    """The messages the command line announces, in the order the commits are made.

    One for each of the first ``completed`` items, then the one of the final
    result and the one of the plan archive. They are built by the functions
    the command line itself answers with.
    """
    messages = [item_message(item["title"], item["changeId"]) for item in items[:completed]]
    if final:
        messages.append(final_message(plan_id))
    if archived:
        messages.append(archive_message(plan_id))
    return messages


def check_commits(
    commits: Sequence[Commit],
    announced: Sequence[str],
    porcelain: Sequence[str],
    *,
    what: str,
    clean: bool = True,
) -> CheckResult:
    """The history after the setup commit holds exactly the announced commits.

    Each commit has exactly the one-line message the command line announced
    for it, without a trailer or any other second line, in the order of the
    announcements. With ``clean`` the worktree holds no uncommitted change;
    without it, it must hold some: the work of the item a killed session left.
    """
    name = f"commits: {what}"
    problems = []
    for commit in commits:
        if "\n" in commit.message:
            rest = commit.message.split("\n", 1)[1].strip()
            problems.append(
                f"commit {commit.hash[:7]} `{commit.subject}` has more than one line: {rest!r}"
            )
    subjects = [commit.subject for commit in commits]
    problems += [
        f"no commit has the message `{message}`" for message in announced if message not in subjects
    ]
    problems += [
        f"commit {commit.hash[:7]} `{commit.subject}` was not announced"
        for commit in commits
        if commit.subject not in announced
    ]
    if sorted(subjects) == sorted(announced) and subjects != list(announced):
        problems.append(f"the commits are in the order {subjects}, announced was {list(announced)}")
    if len(subjects) != len(set(subjects)):
        problems.append(f"a message was committed more than once: {subjects}")
    if clean and porcelain:
        problems.append(f"the worktree is not clean: {[line.strip() for line in porcelain]}")
    if not clean and not porcelain:
        problems.append("the worktree holds no uncommitted work of the interrupted item")
    facts = [f"{commit.hash[:7]} {commit.subject}" for commit in commits]
    facts.append(f"{len(porcelain)} uncommitted path(s) in the worktree")
    return _result(name, problems, facts)

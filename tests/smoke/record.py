"""The sanitized record of a session: derived from what it left, never a raw copy.

The raw stream is not stored: its first message lists the user's tools,
connected services and memory paths, and its tool results hold unfiltered
output. The record holds what was asked for (commands, skills, delegations)
and what the command line recorded, with machine paths, the run token and
the host's session identifiers removed.
"""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from tests.smoke.checks import attempts_of
from tests.smoke.phases import PERMISSION_MODE, SETTING_SOURCES, PhaseRun
from tests.smoke.stream import AGENT_TOOL, StreamSummary

WORKDIR_PLACEHOLDER: Final = "<workdir>"
HOME_PLACEHOLDER: Final = "<home>"
TOKEN_PLACEHOLDER: Final = "<run-token>"  # noqa: S105
SESSION_PLACEHOLDER: Final = "<session-id>"
USER_PLACEHOLDER: Final = "<user>"
HOST_PLACEHOLDER: Final = "<host>"
MAX_DETAIL: Final = 400

_TOKEN_OPTION = re.compile(r"(--run-token[= ]+)(\"[^\"]*\"|'[^']*'|\S+)")
_TOKEN_MEMBER = re.compile(r"(\\?\"runToken\\?\"\s*:\s*\\?\")([^\"\\]+)")
_TOKEN_VARIABLE = re.compile(r"(SINSEKVO_RUN_TOKEN=)(\"[^\"]*\"|'[^']*'|\S+)")
_SESSION_MEMBER = re.compile(r"(\\?\"session_id\\?\"\s*:\s*\\?\")([^\"\\]+)")


def _whole_word(name: str) -> re.Pattern[str]:
    """``name`` where it is not part of a longer word, identifier or hyphenated name."""
    return re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])")


@dataclass(frozen=True)
class Sanitizer:
    """Replaces what identifies the machine, the account or the run's credentials."""

    workdir: Path
    home: Path
    user: str = ""
    host: str = ""
    tokens: frozenset[str] = frozenset()
    session_ids: frozenset[str] = frozenset()

    def clean(self, text: str) -> str:
        for token in sorted(self.tokens, key=len, reverse=True):
            text = text.replace(token, TOKEN_PLACEHOLDER)
        text = _TOKEN_OPTION.sub(rf"\g<1>{TOKEN_PLACEHOLDER}", text)
        text = _TOKEN_MEMBER.sub(rf"\g<1>{TOKEN_PLACEHOLDER}", text)
        text = _TOKEN_VARIABLE.sub(rf"\g<1>{TOKEN_PLACEHOLDER}", text)
        text = _SESSION_MEMBER.sub(rf"\g<1>{SESSION_PLACEHOLDER}", text)
        for identifier in sorted(self.session_ids, key=len, reverse=True):
            text = text.replace(identifier, SESSION_PLACEHOLDER)
        # The longer path first: the work directory may lie inside the home directory.
        paths = sorted(
            ((str(self.workdir), WORKDIR_PLACEHOLDER), (str(self.home), HOME_PLACEHOLDER)),
            key=lambda pair: len(pair[0]),
            reverse=True,
        )
        for path, placeholder in paths:
            if path and path != "/":
                text = text.replace(path, placeholder)
        for name, placeholder in ((self.host, HOST_PLACEHOLDER), (self.user, USER_PLACEHOLDER)):
            if len(name) > 2:
                text = _whole_word(name).sub(placeholder, text)
        return text

    def leaks(self, text: str) -> list[str]:
        """What a sanitized text must not contain but does."""
        found = [f"run token {token[:4]}…" for token in self.tokens if token in text]
        found += [f"session identifier {value[:8]}…" for value in self.session_ids if value in text]
        found += [
            f"path {path}"
            for path in (str(self.workdir), str(self.home))
            if path != "/" and path in text
        ]
        found += [
            f"{what} name {name}"
            for what, name in (("host", self.host), ("user", self.user))
            if len(name) > 2 and _whole_word(name).search(text)
        ]
        return found


def session_ids(lines: Iterable[str]) -> set[str]:
    """Every host session identifier a raw stream carries."""
    found: set[str] = set()
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get("session_id"), str):
            found.add(event["session_id"])
    return found


def _shorten(text: str) -> str:
    single = " ".join(text.split())
    return single if len(single) <= MAX_DETAIL else single[: MAX_DETAIL - 1] + "…"


def timeline(summary: StreamSummary, sanitizer: Sanitizer) -> list[str]:
    """One line per tool call: who, on which model, which tool, and what it asked for.

    Tool results are not part of the timeline.
    """
    workers = {delegation.tool_use_id: delegation.worker for delegation in summary.delegations}
    lines = []
    for call in summary.calls:
        detail = _shorten(sanitizer.clean(call.detail))
        actor = call.actor
        if call.tool == AGENT_TOOL:
            detail = f"delegates to {workers.get(call.tool_use_id, call.detail)}"
        lines.append(f"- {actor} ({call.model or 'unknown'}) · {call.tool}: {detail}".rstrip())
    return lines


def timeline_document(run: PhaseRun, summary: StreamSummary, sanitizer: Sanitizer) -> str:
    """The Markdown timeline of one phase."""
    result = summary.result
    lines = [
        f"# Timeline of the phase `{run.name}`",
        "",
        "Every tool call of the session in order: the actor (the session itself as `parent`, or",
        "the worker a stage was delegated to), the model the host's stream reports for that",
        "message, the tool, and what it was asked to do. Tool output is not recorded.",
        "",
        f"- Started {run.started_at}, ended {run.ended_at}",
        f"- Exit status {run.exit_code}" + (" (killed by the harness)" if run.interrupted else ""),
    ]
    if result is not None:
        lines.append(f"- Result `{result.subtype}`, {result.turns} turns")
    lines += ["", "## Delegations", ""]
    lines += [
        f"- {delegation.worker}: models {', '.join(delegation.models) or 'none'}; "
        f"skills {', '.join([*delegation.skills, *delegation.skill_files]) or 'none'}"
        for delegation in summary.delegations
    ] or ["None."]
    lines += ["", "## Tool calls", "", *timeline(summary, sanitizer), ""]
    return "\n".join(lines)


def provenance(state: Mapping[str, Any]) -> dict[str, Any]:
    """Every attempt as the state records it, with the runs numbered instead of named."""
    runs = {run["runId"]: number for number, run in enumerate(state.get("runs", ()), 1)}
    return {
        "planId": state.get("planId"),
        "status": state.get("status"),
        "runs": [
            {
                "run": number,
                "startedAt": run["startedAt"],
                "endedAt": run["endedAt"],
                "endReason": run["endReason"],
                "routing": run["routing"],
                "skillVersions": run["skillVersions"],
            }
            for number, run in enumerate(state.get("runs", ()), 1)
        ],
        "attempts": [
            {
                "target": attempt["target"],
                "stage": attempt["stage"],
                "attempt": attempt["number"],
                "run": runs.get(attempt.get("runId")),
                "worker": attempt["provenance"]["worker"],
                "requestedModel": attempt["provenance"]["requestedModel"],
                "requestedEffort": attempt["provenance"]["requestedEffort"],
                "observedModel": attempt["provenance"]["observedModel"],
                "observedEffort": attempt["provenance"]["observedEffort"],
                "result": attempt["result"],
                "startedAt": attempt["startedAt"],
                "finishedAt": attempt["finishedAt"],
            }
            for attempt in attempts_of(state)
        ],
    }


def _phase_section(run: PhaseRun, summary: StreamSummary, sanitizer: Sanitizer) -> list[str]:
    allowed_at = run.command.index("--allowedTools") + 1
    budget_at = run.command.index("--max-budget-usd")
    allowed = run.command[allowed_at:budget_at]
    shown = [*run.command[:allowed_at], "<allow-list>", *run.command[budget_at:]]
    result = summary.result
    lines = [
        f"### {run.name}",
        "",
        "```text",
        sanitizer.clean(" ".join(json.dumps(part) if " " in part else part for part in shown)),
        "```",
        "",
        f"- Permission mode: `{PERMISSION_MODE}`; setting sources: `{SETTING_SOURCES}`",
        "- Allow-list: " + ", ".join(f"`{rule}`" for rule in allowed),
        f"- Exit status: {run.exit_code}" + (" (killed by the harness)" if run.interrupted else ""),
    ]
    if summary.session is not None:
        lines.append(f"- Session model: `{summary.session.model}`")
    if result is None:
        lines.append("- Result: none; the session did not finish")
    else:
        lines.append(f"- Result: `{result.subtype}`, {result.turns} turns, ${result.cost_usd:.2f}")
        denials = [
            f"`{denial.tool}` {_shorten(sanitizer.clean(denial.detail))}"
            for denial in result.denials
        ]
        lines.append("- Denied actions: " + ("; ".join(denials) if denials else "none"))
    lines.append(f"- Timeline: [timeline-{run.name}.md](timeline-{run.name}.md)")
    return [*lines, ""]


def summary_document(
    *,
    versions: Mapping[str, str],
    date: str,
    model: str,
    runs: Sequence[PhaseRun],
    summaries: Mapping[str, StreamSummary],
    checks: Sequence[Mapping[str, Any]],
    defects: str,
    sanitizer: Sanitizer,
    commits: Sequence[Mapping[str, str]] = (),
) -> str:
    """``summary.md``: versions, phases, checks, commits and the defects the session exposed."""
    passed = sum(1 for check in checks if check["passed"])
    lines = [
        "# End-to-end session with Claude Code",
        "",
        "A real session, driven headless by `python -m tests.smoke` in a disposable repository.",
        "No part of this record comes from a simulated agent.",
        "",
        f"- Date: {date}",
        f"- Agent host: {versions.get('claude', 'unknown')}",
        f"- OpenSpec: {versions.get('openspec', 'unknown')}",
        f"- Sinsekvo: {versions.get('sinsekvo', 'unknown')} (installed from the wheel "
        f"`{versions.get('wheel', 'unknown')}`)",
        f"- Model of the orchestrating session: `{model}`",
        f"- Checks: {passed} of {len(checks)} passed",
        "",
        "## Phases",
        "",
    ]
    for run in runs:
        lines += _phase_section(run, summaries[run.name], sanitizer)
    lines += ["## Checks", "", "| Result | Check |", "| --- | --- |"]
    lines += [
        f"| {'passed' if check['passed'] else 'FAILED'} | {check['name']} |" for check in checks
    ]
    lines.append("")
    for check in checks:
        details = [*check["problems"], *check["facts"]]
        if details:
            lines += [f"**{check['name']}**", ""]
            lines += [f"- {sanitizer.clean(str(detail))}" for detail in details]
            lines.append("")
    lines += ["## Commits", "", *commit_lines(commits, sanitizer), ""]
    lines += ["## Defects the session exposed", "", defects.strip() or "None.", ""]
    return "\n".join(lines)


def commit_lines(commits: Sequence[Mapping[str, str]], sanitizer: Sanitizer) -> list[str]:
    """The commits the sessions made after the setup commit, oldest first.

    Each line holds the abbreviated hash and the whole recorded message; a
    line break inside a message is shown as ``\\n``, so that a second line is
    never hidden.
    """
    if not commits:
        return ["None."]
    lines = [
        "The commits the sessions made in the disposable repository after the setup commit,",
        "oldest first, each with its whole recorded message.",
        "",
    ]
    lines += [
        f"- `{commit['hash'][:7]}` {sanitizer.clean(commit['message']).replace(chr(10), '\\n')}"
        for commit in commits
    ]
    return lines

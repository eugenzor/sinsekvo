"""What a session's ``stream-json`` output says, reduced to what checks and the record use.

The stream has one JSON object per line: an ``init`` message that lists the
session's skills, agents and commands, then ``assistant`` and ``user``
messages, and a final ``result``. A message of a subagent carries the ID of
the parent's ``Agent`` tool call in ``parent_tool_use_id``; the model of every
assistant message is the host's own statement of what ran.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PARENT = "parent"
AGENT_TOOL = "Agent"
SKILL_TOOL = "Skill"
SHELL_TOOL = "Bash"
FILE_TOOLS = frozenset({"Read", "Write", "Edit", "NotebookEdit"})
WRITING_TOOLS = frozenset({"Write", "Edit", "NotebookEdit"})
SKILL_FILE = "SKILL.md"

_RUN_TOKEN = re.compile(r'"runToken"\s*:\s*"([^"]+)"')
# The Agent tool's result names the worker's agent ID, which `run transition --worker-id` passes.
_AGENT_ID = re.compile(r"agentId:\s*([A-Za-z0-9_-]+)")
# The token counts of a model call, in the order input, output, cache write, cache read.
_USAGE_MEMBERS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
Counts = tuple[int, int, int, int]


@dataclass(frozen=True)
class SessionInfo:
    """The ``init`` message: what the host loaded for the session."""

    model: str
    permission_mode: str
    version: str
    skills: tuple[str, ...]
    agents: tuple[str, ...]
    commands: tuple[str, ...]


@dataclass(frozen=True)
class ToolCall:
    """One tool call: who made it, on which model, and what it asked for."""

    actor: str
    model: str | None
    tool: str
    detail: str
    tool_use_id: str
    parent_tool_use_id: str | None


@dataclass
class Delegation:
    """One ``Agent`` call of the parent and what the stream shows of the subagent."""

    tool_use_id: str
    worker: str
    prompt: str
    models: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    skill_files: list[str] = field(default_factory=list)
    report: str = ""
    agent_id: str | None = None
    # The model and token counts of each model call of the worker, by message ID; a call that
    # appears on several lines is counted once, with its last line.
    calls: dict[str, tuple[str, Counts]] = field(default_factory=dict)

    def usage(self) -> dict[str, Counts]:
        """The token counts of the worker's model calls, summed per model."""
        totals: dict[str, Counts] = {}
        for model, counts in self.calls.values():
            before = totals.get(model, (0, 0, 0, 0))
            totals[model] = (
                before[0] + counts[0],
                before[1] + counts[1],
                before[2] + counts[2],
                before[3] + counts[3],
            )
        return totals


@dataclass(frozen=True)
class Denial:
    tool: str
    detail: str


@dataclass(frozen=True)
class SessionResult:
    """The final ``result`` message."""

    subtype: str
    is_error: bool
    turns: int
    cost_usd: float
    denials: tuple[Denial, ...]
    text: str


@dataclass(frozen=True)
class StreamSummary:
    session: SessionInfo | None
    calls: tuple[ToolCall, ...]
    delegations: tuple[Delegation, ...]
    result: SessionResult | None
    run_tokens: frozenset[str]
    texts: tuple[str, ...]

    @property
    def parent_models(self) -> set[str]:
        return {call.model for call in self.calls if call.actor == PARENT and call.model}

    def skills_loaded_by(self, actor: str) -> list[str]:
        return [
            call.detail for call in self.calls if call.actor == actor and call.tool == SKILL_TOOL
        ]

    def calls_of(self, actor: str, tool: str) -> list[ToolCall]:
        return [call for call in self.calls if call.actor == actor and call.tool == tool]


def tool_detail(tool: str, arguments: Mapping[str, Any]) -> str:
    """The one argument that says what a tool call did."""
    if tool == SHELL_TOOL:
        return str(arguments.get("command", ""))
    if tool == SKILL_TOOL:
        return str(arguments.get("skill", ""))
    if tool == AGENT_TOOL:
        return str(arguments.get("subagent_type", ""))
    if tool in FILE_TOOLS:
        return str(arguments.get("file_path") or arguments.get("notebook_path") or "")
    for name in ("pattern", "path", "query", "url"):
        if name in arguments:
            return str(arguments[name])
    return ""


def _blocks(message: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [block for block in content if isinstance(block, dict)]
    return []


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return ""


def _session(event: Mapping[str, Any]) -> SessionInfo:
    return SessionInfo(
        model=str(event.get("model", "")),
        permission_mode=str(event.get("permissionMode", "")),
        version=str(event.get("claude_code_version", "")),
        skills=tuple(event.get("skills", ())),
        agents=tuple(event.get("agents", ())),
        commands=tuple(event.get("slash_commands", ())),
    )


def _result(event: Mapping[str, Any]) -> SessionResult:
    denials = tuple(
        Denial(
            str(denial.get("tool_name", "")),
            tool_detail(str(denial.get("tool_name", "")), denial.get("tool_input") or {}),
        )
        for denial in event.get("permission_denials", ())
        if isinstance(denial, dict)
    )
    return SessionResult(
        subtype=str(event.get("subtype", "")),
        is_error=bool(event.get("is_error", False)),
        turns=int(event.get("num_turns", 0)),
        cost_usd=float(event.get("total_cost_usd", 0.0)),
        denials=denials,
        text=str(event.get("result") or ""),
    )


def summarize(lines: Iterable[str]) -> StreamSummary:
    """Reduce the lines of a stream; lines that are not JSON objects are ignored."""
    session: SessionInfo | None = None
    result: SessionResult | None = None
    calls: list[ToolCall] = []
    delegations: dict[str, Delegation] = {}
    tokens: set[str] = set()
    texts: list[str] = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            session = _session(event)
        elif kind == "result":
            result = _result(event)
        elif kind in ("assistant", "user"):
            parent_id = event.get("parent_tool_use_id")
            message = event.get("message") or {}
            delegation = delegations.get(parent_id) if isinstance(parent_id, str) else None
            actor = PARENT if parent_id is None else delegation.worker if delegation else "unknown"
            model = message.get("model") if kind == "assistant" else None
            if delegation is not None and isinstance(model, str) and model not in delegation.models:
                delegation.models.append(model)
            if delegation is not None and isinstance(model, str):
                _take_usage(message, model, delegation)
            for block in _blocks(message):
                _take_block(block, actor, model, parent_id, calls, delegations, tokens, texts)
    return StreamSummary(
        session, tuple(calls), tuple(delegations.values()), result, frozenset(tokens), tuple(texts)
    )


def _take_usage(message: Mapping[str, Any], model: str, delegation: Delegation) -> None:
    """Record the token counts of one model call of a worker, if the message states them."""
    identifier = message.get("id")
    usage = message.get("usage")
    if not isinstance(identifier, str) or not isinstance(usage, dict):
        return
    counts = [usage.get(member, 0) for member in _USAGE_MEMBERS]
    if all(isinstance(count, int) and not isinstance(count, bool) for count in counts):
        delegation.calls[identifier] = (model, (counts[0], counts[1], counts[2], counts[3]))


def _take_block(
    block: Mapping[str, Any],
    actor: str,
    model: str | None,
    parent_id: str | None,
    calls: list[ToolCall],
    delegations: dict[str, Delegation],
    tokens: set[str],
    texts: list[str],
) -> None:
    kind = block.get("type")
    if kind == "text" and model is not None and actor == PARENT:
        texts.append(str(block.get("text", "")))
    elif kind == "tool_use":
        tool = str(block.get("name", ""))
        arguments = block.get("input") or {}
        identifier = str(block.get("id", ""))
        detail = tool_detail(tool, arguments)
        calls.append(ToolCall(actor, model, tool, detail, identifier, parent_id))
        if tool == AGENT_TOOL and parent_id is None:
            delegations[identifier] = Delegation(
                identifier, detail, str(arguments.get("prompt", ""))
            )
        owner = delegations.get(parent_id) if parent_id is not None else None
        if owner is not None and tool == SKILL_TOOL:
            owner.skills.append(detail)
        if owner is not None and tool == "Read" and Path(detail).name == SKILL_FILE:
            owner.skill_files.append(Path(detail).parent.name)
    elif kind == "tool_result":
        text = _text_of(block.get("content"))
        tokens.update(_RUN_TOKEN.findall(text))
        finished = delegations.get(str(block.get("tool_use_id", "")))
        if finished is not None and parent_id is None:
            finished.report = text
            agent = _AGENT_ID.search(text)
            finished.agent_id = agent.group(1) if agent else None


def read_stream(path: Path) -> StreamSummary:
    with path.open(encoding="utf-8") as lines:
        return summarize(lines)

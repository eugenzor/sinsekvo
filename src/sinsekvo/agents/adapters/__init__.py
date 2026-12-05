"""The agent hosts Sinsekvo installs assets for, by name and by ``--tools`` value."""

from sinsekvo.agents.adapters.base import Adapter, RestartAdvice
from sinsekvo.agents.adapters.claude_code import CLAUDE_CODE, ClaudeCodeAdapter
from sinsekvo.agents.adapters.codex import CODEX, CodexAdapter
from sinsekvo.errors import InvalidInputError

ADAPTERS: dict[str, Adapter] = {CLAUDE_CODE: ClaudeCodeAdapter(), CODEX: CodexAdapter()}
TOOLS: dict[str, str] = {adapter.tool: name for name, adapter in ADAPTERS.items()}
DEFAULT_ADAPTERS = (CLAUDE_CODE,)
UNKNOWN_TOOL = "init.unknown_tool"


def _unknown(message: str) -> InvalidInputError:
    return InvalidInputError(
        message,
        code=UNKNOWN_TOOL,
        remediation="pass a comma-separated list of " + " and ".join(sorted(TOOLS)),
    )


def parse_tools(value: str) -> tuple[str, ...]:
    """The adapter names a ``--tools`` value selects, sorted; each tool may appear once."""
    selected: list[str] = []
    for part in value.split(","):
        tool = part.strip()
        if not tool:
            raise _unknown(f"--tools {value!r} names an empty tool")
        if tool not in TOOLS:
            raise _unknown(f"--tools names the unknown tool {tool!r}")
        if TOOLS[tool] in selected:
            raise _unknown(f"--tools names the tool {tool!r} twice")
        selected.append(TOOLS[tool])
    return tuple(sorted(selected))


__all__ = [
    "ADAPTERS",
    "CLAUDE_CODE",
    "CODEX",
    "DEFAULT_ADAPTERS",
    "TOOLS",
    "Adapter",
    "RestartAdvice",
    "parse_tools",
]

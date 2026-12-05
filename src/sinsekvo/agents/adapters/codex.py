"""The Codex adapter.

From the Codex documentation (learn.chatgpt.com/docs/build-skills and
/agent-configuration/subagents), read on 2026-12-05 without an installed
Codex: skills are read from ``.agents/skills/<name>/SKILL.md`` and invoked as
``$<name>``; one TOML file per agent in ``.codex/agents/`` with ``name``,
``description``, ``developer_instructions``, ``model`` and
``model_reasoning_effort``, loaded only in a trusted project. A file that sets
only ``model`` keeps a previously resolved effort, so both are always written.
Codex has no command wrappers.
"""

from collections.abc import Mapping, Set
from typing import ClassVar

from sinsekvo.agents.adapters.base import GENERATED_NOTICE, Adapter, RestartAdvice
from sinsekvo.agents.router import StageRoute
from sinsekvo.installer.bundle import AgentTemplate, AssetKind

CODEX = "codex"

_SHORT_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _escape(text: str, *, keep_newlines: bool) -> str:
    escaped = []
    for character in text:
        if keep_newlines and character == "\n":
            escaped.append(character)
        elif character in _SHORT_ESCAPES:
            escaped.append(_SHORT_ESCAPES[character])
        elif ord(character) < 0x20 or ord(character) == 0x7F:
            escaped.append(f"\\u{ord(character):04X}")
        else:
            escaped.append(character)
    return "".join(escaped)


def toml_string(value: str) -> str:
    """A TOML basic string holding exactly ``value``."""
    return '"' + _escape(value, keep_newlines=False) + '"'


def toml_multiline_string(value: str) -> str:
    """A TOML multi-line basic string holding exactly ``value``.

    The line break after the opening delimiter is not part of the value, and
    every quote and backslash is escaped, so no delimiter can occur inside.
    """
    return '"""\n' + _escape(value, keep_newlines=True) + '"""'


class CodexAdapter(Adapter):
    name: ClassVar[str] = CODEX
    tool: ClassVar[str] = "codex"
    directories: ClassVar[Mapping[AssetKind, str]] = {
        "skill": ".agents/skills",
        "agent": ".codex/agents",
    }
    agent_suffix: ClassVar[str] = ".toml"

    def render_agent(self, template: AgentTemplate, route: StageRoute) -> bytes:
        lines = [
            f"# {GENERATED_NOTICE}",
            f"name = {toml_string(template.name)}",
            f"description = {toml_string(template.description)}",
            f"model = {toml_string(route.model)}",
            f"model_reasoning_effort = {toml_string(route.effort)}",
            f"developer_instructions = {toml_multiline_string(template.instructions)}",
        ]
        return ("\n".join(lines) + "\n").encode("utf-8")

    def restart_advice(self, changed: Set[AssetKind]) -> RestartAdvice:
        if not changed:
            return RestartAdvice(
                self.name, "not-needed", "no Codex asset changed; no restart is needed"
            )
        if "agent" in changed:
            return RestartAdvice(
                self.name,
                "required",
                "Codex agent definitions changed: start a new Codex session; Codex loads "
                ".codex/agents/ only in a project you trust",
            )
        return RestartAdvice(
            self.name,
            "if-not-detected",
            "a running Codex session detects the changed skills; restart it if a change "
            "does not appear",
        )

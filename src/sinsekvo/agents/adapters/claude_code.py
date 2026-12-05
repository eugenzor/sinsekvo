"""The Claude Code adapter.

Checked on 2026-12-05 against code.claude.com/docs/en/sub-agents, /skills and
/slash-commands and the installed Claude Code 2.1.332: project subagents are
read from ``.claude/agents/`` with the frontmatter fields ``name``,
``description``, ``model`` and ``effort``; skills from
``.claude/skills/<name>/SKILL.md``; a command file in
``.claude/commands/sinsekvo/`` is invoked as ``/sinsekvo:<file name>``.
Running sessions pick up changed agents and skills (``/reload-skills``
otherwise); a reload of command files is not documented.
"""

import sys
from collections.abc import Mapping, Set
from typing import ClassVar

import yaml

from sinsekvo.agents.adapters.base import GENERATED_NOTICE, Adapter, RestartAdvice
from sinsekvo.agents.router import StageRoute
from sinsekvo.installer.bundle import AgentTemplate, AssetKind

CLAUDE_CODE = "claude-code"


def _yaml_member(key: str, value: str) -> str:
    """One frontmatter line, quoted by YAML's own rules so any value round-trips."""
    return yaml.safe_dump(
        {key: value},
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
        width=sys.maxsize,
    )


class ClaudeCodeAdapter(Adapter):
    name: ClassVar[str] = CLAUDE_CODE
    tool: ClassVar[str] = "claude"
    directories: ClassVar[Mapping[AssetKind, str]] = {
        "skill": ".claude/skills",
        "agent": ".claude/agents",
        "command": ".claude/commands/sinsekvo",
    }
    agent_suffix: ClassVar[str] = ".md"

    def render_agent(self, template: AgentTemplate, route: StageRoute) -> bytes:
        members = (
            ("name", template.name),
            ("description", template.description),
            ("model", route.model),
            ("effort", route.effort),
        )
        instructions = template.instructions
        if not instructions.endswith("\n"):
            instructions += "\n"
        text = (
            "---\n"
            f"# {GENERATED_NOTICE}\n"
            + "".join(_yaml_member(key, value) for key, value in members)
            + "---\n\n"
            + instructions
        )
        return text.encode("utf-8")

    def restart_advice(self, changed: Set[AssetKind]) -> RestartAdvice:
        if not changed:
            return RestartAdvice(
                self.name, "not-needed", "no Claude Code asset changed; no restart is needed"
            )
        if "command" in changed:
            return RestartAdvice(
                self.name,
                "required",
                "command wrappers changed: start a new Claude Code session to use them",
            )
        return RestartAdvice(
            self.name,
            "if-not-detected",
            "a running Claude Code session picks up the changed skills and subagent "
            "definitions; run /reload-skills or restart the session if a change does not appear",
        )

"""The assets of this release as an installation for Claude Code lists them, in order."""

from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS

WORKERS = (
    "sinsekvo-openspec-explore",
    "sinsekvo-openspec-propose",
    "sinsekvo-openspec-apply",
    "sinsekvo-verify",
    "sinsekvo-openspec-archive",
)
SKILL_VERSION = "1"
COMMAND_VERSION = "1"
AGENT_VERSION = "2"
SKILL_VERSIONS = dict.fromkeys(SKILLS, SKILL_VERSION)


def claude_code_assets() -> list[dict[str, str]]:
    """Kind, name, version and path of every asset: skills, then wrappers, then definitions."""
    return [
        *(
            {
                "kind": "skill",
                "name": skill,
                "version": SKILL_VERSION,
                "path": f".claude/skills/{skill}/SKILL.md",
            }
            for skill in SKILLS
        ),
        *(
            {
                "kind": "command",
                "name": workflow,
                "version": COMMAND_VERSION,
                "path": f".claude/commands/sinsekvo/{workflow}.md",
            }
            for workflow in WORKFLOWS
        ),
        *(
            {
                "kind": "agent",
                "name": worker,
                "version": AGENT_VERSION,
                "path": f".claude/agents/{worker}.md",
            }
            for worker in WORKERS
        ),
    ]


def claude_code_paths() -> list[str]:
    return sorted(asset["path"] for asset in claude_code_assets())

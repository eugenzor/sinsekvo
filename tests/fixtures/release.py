"""The assets of this release as an installation for Claude Code lists them, in order."""

from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS

WORKERS = (
    "sinsekvo-openspec-explore",
    "sinsekvo-openspec-propose",
    "sinsekvo-openspec-apply",
    "sinsekvo-verify",
    "sinsekvo-openspec-archive",
)
COMMAND_VERSION = "1"
AGENT_VERSION = "2"
# The apply and archive skills are at version 2 since they commit a plan's progress.
SKILL_VERSIONS = {
    skill: "2" if skill in ("sinsekvo-apply", "sinsekvo-archive") else "1" for skill in SKILLS
}


def claude_code_assets() -> list[dict[str, str]]:
    """Kind, name, version and path of every asset: skills, then wrappers, then definitions."""
    return [
        *(
            {
                "kind": "skill",
                "name": skill,
                "version": SKILL_VERSIONS[skill],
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

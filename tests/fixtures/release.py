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
# Version 2 of the apply and archive skills commit a plan's progress; the next version of every
# skill states the commit rule for the whole session, and adaptive repair and amendment. Version 4
# of the apply skill records an amended revision and says when an amended plan is committed.
# Version 5 of the apply skill passes worker identifiers, and version 3 of the status skill
# describes the stage rows.
SKILL_VERSIONS = {
    "sinsekvo-explore": "2",
    "sinsekvo-propose": "2",
    "sinsekvo-apply": "5",
    "sinsekvo-verify": "2",
    "sinsekvo-status": "3",
    "sinsekvo-archive": "3",
}
# The apply and propose workers are at version 3 since adaptive repair and amendment.
AGENT_VERSIONS = {
    worker: "3" if worker in ("sinsekvo-openspec-apply", "sinsekvo-openspec-propose") else "2"
    for worker in WORKERS
}
assert set(SKILL_VERSIONS) == set(SKILLS)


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
                "version": AGENT_VERSIONS[worker],
                "path": f".claude/agents/{worker}.md",
            }
            for worker in WORKERS
        ),
    ]


def claude_code_paths() -> list[str]:
    return sorted(asset["path"] for asset in claude_code_assets())

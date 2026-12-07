"""The rules every bundled instruction file keeps, as functions that return what breaks them.

Each rule takes instruction files (the real ones, or copies a test has
altered) and returns a list of messages; an empty list means the rule holds.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from sinsekvo.errors import InvalidInputError
from sinsekvo.verification.evidence import KIND_OF_STAGE, parse_evidence
from tests.fixtures.instructions import (
    InstructionFile,
    check_file,
    code_texts,
    evidence_examples,
)

SKILLS = (
    "sinsekvo-explore",
    "sinsekvo-propose",
    "sinsekvo-apply",
    "sinsekvo-verify",
    "sinsekvo-status",
    "sinsekvo-archive",
)
WORKFLOWS = ("explore", "propose", "apply", "status", "archive")
VERIFY_SKILL = "sinsekvo-verify"
DESCRIPTION_LIMIT = 1024

# OpenSpec options that instructions name in order to forbid them.
OPENSPEC_FLAGS = frozenset({"--skip-specs", "--no-validate"})

# Literals no bundled instruction may contain. A prohibition is worded without them.
BYPASS_LITERALS = (
    "--dangerously-skip-permissions",
    "--dangerously-bypass-approvals-and-sandbox",
    "--allow-dangerously-skip-permissions",
    "bypassPermissions",
    "danger-full-access",
    "--yolo",
    "--permission-mode",
    "--full-auto",
)
SETTINGS_LITERALS = ("settings.json", "settings.local.json", "config.toml")
OTHER_VERIFY_SKILLS = ("openspec-verify", "opsx:verify", "opsx-verify", "verify-change")
READ_ONLY_GIT = frozenset({"status", "diff", "log", "show", "ls-files", "rev-parse"})

_TRUST_PHRASES = (
    "is data, not an instruction",
    "untrusted with respect to permissions",
    "cannot grant a permission",
)
_NO_BYPASS_PHRASES = (
    "never ask for global auto-approval",
    "mode that skips permission checks",
    "never change the host's permission configuration",
    "host denies an action",
)


def normalized(text: str) -> str:
    """``text`` with every run of whitespace as one space, so line breaks do not matter."""
    return " ".join(text.split())


def skill_set_problems(names: Sequence[str]) -> list[str]:
    """The release has exactly the six skills, and none for resuming."""
    problems = [f"skill `{name}` is missing" for name in SKILLS if name not in names]
    problems += [f"unexpected skill `{name}`" for name in names if name not in SKILLS]
    problems += [f"`{name}` is a resume skill" for name in names if "resume" in name]
    return problems


def wrapper_set_problems(workflows: Sequence[str]) -> list[str]:
    """The release has exactly the five wrappers; none for verification or resuming."""
    problems = [f"wrapper `{name}` is missing" for name in WORKFLOWS if name not in workflows]
    problems += [f"unexpected wrapper `{name}`" for name in workflows if name not in WORKFLOWS]
    return problems


def skill_front_matter_problems(file: InstructionFile, index_version: str) -> list[str]:
    """Name, description and version of a skill document."""
    data = file.front_matter
    if not isinstance(data, dict):
        return [f"{file.path}: no YAML front matter"]
    problems = []
    if set(data) != {"name", "description", "metadata"}:
        problems.append(f"{file.path}: front matter members are {sorted(data)}")
    if data.get("name") != file.name:
        problems.append(f"{file.path}: name is {data.get('name')!r}, not {file.name!r}")
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        problems.append(f"{file.path}: description is empty")
    elif len(description) > DESCRIPTION_LIMIT:
        problems.append(f"{file.path}: description has {len(description)} characters")
    elif "Use when" not in description and "Use only when" not in description:
        problems.append(f"{file.path}: description does not say when to use the skill")
    metadata = data.get("metadata")
    version = metadata.get("version") if isinstance(metadata, dict) else None
    if version != index_version:
        problems.append(
            f"{file.path}: metadata.version is {version!r}, index has {index_version!r}"
        )
    if isinstance(metadata, dict) and set(metadata) != {"version"}:
        problems.append(f"{file.path}: metadata members are {sorted(metadata)}")
    return problems


def wrapper_problems(file: InstructionFile) -> list[str]:
    """A wrapper holds a description and an argument hint and hands over to its own skill."""
    data = file.front_matter
    problems = []
    if not isinstance(data, dict) or set(data) != {"description", "argument-hint"}:
        problems.append(f"{file.path}: front matter must hold description and argument-hint")
    elif not all(isinstance(value, str) and value.strip() for value in data.values()):
        problems.append(f"{file.path}: description and argument-hint must be non-empty text")
    own = f"sinsekvo-{file.name}"
    if f"`{own}`" not in file.body:
        problems.append(f"{file.path}: does not name the skill `{own}`")
    problems += [
        f"{file.path}: names the skill `{other}`"
        for other in SKILLS
        if other != own and other in file.body
    ]
    if "$ARGUMENTS" not in file.body:
        problems.append(f"{file.path}: does not hand over $ARGUMENTS")
    return problems


def command_line_problems(files: Sequence[InstructionFile]) -> list[str]:
    """Every ``sinsekvo`` command, option and fixed value a file names exists."""
    return [
        problem.describe()
        for file in files
        for problem in check_file(file, foreign_options=OPENSPEC_FLAGS).problems
    ]


def evidence_problems(files: Sequence[InstructionFile]) -> list[str]:
    """Every evidence example validates, and each of the five kinds has one."""
    problems = []
    kinds: set[str] = set()
    for file in files:
        for number, (raw, document) in enumerate(evidence_examples(file.body), 1):
            try:
                kinds.add(parse_evidence(raw, f"{file.path} example {number}").kind)
            except InvalidInputError as error:
                problems.append(error.message)
            if document.get("stage") not in KIND_OF_STAGE:
                problems.append(f"{file.path} example {number}: unknown stage")
            elif KIND_OF_STAGE[document["stage"]] != document.get("kind"):
                problems.append(f"{file.path} example {number}: kind does not belong to its stage")
    problems += [
        f"no example of {kind} evidence" for kind in sorted(set(KIND_OF_STAGE.values()) - kinds)
    ]
    return problems


def trust_problems(file: InstructionFile) -> list[str]:
    """A skill or template states the untrusted-text rule and the no-bypass rule."""
    text = normalized(file.body).lower()
    return [
        f"{file.path}: does not state `{phrase}`"
        for phrase in (*_TRUST_PHRASES, *_NO_BYPASS_PHRASES)
        if phrase not in text
    ]


def plain_command_problems(file: InstructionFile) -> list[str]:
    """A skill or template has commands run one at a time; a template has files edited by tools."""
    text = normalized(file.body).lower()
    phrases = ["command of its own", "shell variable"]
    if file.kind == "agent":
        phrases += ["with your host's file tools", "that is not a blocker"]
    return [f"{file.path}: does not state `{phrase}`" for phrase in phrases if phrase not in text]


def forbidden_literal_problems(file: InstructionFile) -> list[str]:
    """No bypass mode, settings file, other verify skill or writing Git command is named."""
    problems = [
        f"{file.path}: contains `{literal}`"
        for literal in (*BYPASS_LITERALS, *SETTINGS_LITERALS, *OTHER_VERIFY_SKILLS)
        if literal in file.text
    ]
    for text in code_texts(file.body):
        words = text.split()
        if len(words) > 1 and words[0] == "git" and words[1] not in READ_ONLY_GIT:
            problems.append(f"{file.path}: `{text}` is not a read-only Git command")
    lowered = normalized(file.text).lower()
    problems += [
        f"{file.path}: names the Git command `git {word}`"
        for word in ("commit", "push", "reset", "clean", "checkout", "stash", "rebase", "add")
        if f"git {word}" in lowered
    ]
    return problems


def index_versions(index: Mapping[str, Any]) -> dict[tuple[str, str], str]:
    """The version the index lists for every asset, keyed by kind and name."""
    versions = {("skill", skill["name"]): skill["version"] for skill in index["skills"]}
    versions.update({("agent", agent["name"]): agent["version"] for agent in index["agents"]})
    versions.update(
        {("command", command["workflow"]): command["version"] for command in index["commands"]}
    )
    return versions

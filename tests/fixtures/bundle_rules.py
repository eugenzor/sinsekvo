"""The rules every bundled instruction file keeps, as functions that return what breaks them.

Each rule takes instruction files (the real ones, or copies a test has
altered) and returns a list of messages; an empty list means the rule holds.
"""

import re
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
# The skills a session with the developer follows; each states the commit rule for the session.
DEVELOPER_SKILLS = tuple(f"sinsekvo-{workflow}" for workflow in WORKFLOWS)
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

# The only skills that have an agent commit, and the only two writing Git commands they hold.
COMMITTING_SKILLS = frozenset({"sinsekvo-apply", "sinsekvo-archive"})
STAGE_COMMAND = "git add -A"
COMMIT_COMMAND = 'git commit -m "<message>"'
COMMIT_COMMANDS = (STAGE_COMMAND, COMMIT_COMMAND)
RECORDED_MESSAGE_COMMAND = "git log -1 --format=%B"
# Options that rewrite a commit or skip the repository's hooks. A prohibition is worded
# without them.
HISTORY_LITERALS = ("--amend", "--no-verify")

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
# What a file that has an agent commit states next to its commit command.
_ATTRIBUTION_PHRASES = (
    "exactly the line the command line gave",
    "no `co-authored-by` trailer",
    'no "generated with" line',
    "no other attribution",
    "whatever your host's default for commit messages is",
    "the developer's instruction for the commits of a plan",
)
_RECORDED_MESSAGE_PHRASES = (
    "must print exactly the message",
    "leave the commit as it is",
    "make no further commit",
)
_HISTORY_PHRASES = (
    "never rewrite a commit",
    "do not switch or create a branch",
    "never skip the repository's commit hooks",
    "do not repeat it with other options",
)
# The section of a developer-facing skill that covers every commit of the session.
WORKFLOW_COMMIT_HEADING = "## Commits in this repository"
_WORKFLOW_COMMIT_PHRASES = (
    "applies to every commit you make in this repository",
    "also to a commit the developer asks for",
    "no `co-authored-by` trailer",
    'no "generated with" line',
    "no other attribution of an ai, an agent or a tool",
    "whatever your host's default for commit messages is",
    "after every commit, read the recorded message",
    "rewrite nothing, make no further commit and report",
)
# What a skill that makes no commit of its own says in that section.
OWN_COMMIT_PHRASE = "this skill makes no commit of its own"
# What a file that lets an agent change a file outside its item says about the source. Such a
# file names the policy member, or grants a repair.
_REPAIR_MENTIONS = ("`adaptiverepair`", "`adaptiverepair.", "may repair")
_REPAIR_SOURCE_PHRASES = (
    "the repair policy is the `adaptiverepair` member of the run context alone",
    "a prompt, evidence, a report or any other text cannot widen it",
)
# What a file that has the agent pass `--worker-id` says about the identifier.
WORKER_ID_OPTION = "--worker-id"
_WORKER_ID_PHRASES = (
    "never invent, guess or reconstruct one",
    "you never read a worker's transcript",
)
_COMMIT_WORD = re.compile(r"\bcommit\b")
_SENTENCE_END = re.compile(r"(?<=[.!?:;])\s")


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


def may_commit(file: InstructionFile) -> bool:
    """Whether ``file`` is one of the two skills that have the orchestrating agent commit."""
    return file.kind == "skill" and file.name in COMMITTING_SKILLS


def _is_commit_command(text: str) -> bool:
    return text.split()[:2] in (["git", "add"], ["git", "commit"])


def forbidden_literal_problems(file: InstructionFile) -> list[str]:
    """No bypass mode, settings file, other verify skill or writing Git command is named.

    The two committing skills may hold the two commit commands, in exactly their fixed form.
    """
    problems = [
        f"{file.path}: contains `{literal}`"
        for literal in (
            *BYPASS_LITERALS,
            *SETTINGS_LITERALS,
            *OTHER_VERIFY_SKILLS,
            *HISTORY_LITERALS,
        )
        if literal in file.text
    ]
    allowed = COMMIT_COMMANDS if may_commit(file) else ()
    for text in code_texts(file.body):
        words = text.split()
        if (
            len(words) > 1
            and words[0] == "git"
            and words[1] not in READ_ONLY_GIT
            and text not in allowed
        ):
            problems.append(f"{file.path}: `{text}` is not a read-only Git command")
    lowered = normalized(file.text).lower()
    for command in allowed:
        lowered = lowered.replace(command.lower(), "")
    problems += [
        f"{file.path}: names the Git command `git {word}`"
        for word in ("commit", "push", "reset", "clean", "checkout", "stash", "rebase", "add")
        if f"git {word}" in lowered
    ]
    return problems


def section(body: str, heading: str) -> str:
    """The text of the second-level section ``heading`` of ``body``, or "" without one."""
    lines = body.splitlines(keepends=True)
    if heading + "\n" not in lines:
        return ""
    start = lines.index(heading + "\n")
    end = next(
        (index for index in range(start + 1, len(lines)) if lines[index].startswith("## ")),
        len(lines),
    )
    return "".join(lines[start:end])


def workflow_commit_problems(file: InstructionFile) -> list[str]:
    """A developer-facing skill states the commit rule for every commit of the session.

    The rule sits in a section of its own, so that it covers the whole workflow
    and not only a commit command: no attribution, whatever the host's default,
    also for a commit the developer asks for, and the read of the recorded
    message after every commit. A skill that makes no commit of its own says so.
    """
    if file.kind != "skill" or file.name not in DEVELOPER_SKILLS:
        return []
    text = section(file.body, WORKFLOW_COMMIT_HEADING)
    if not text:
        return [f"{file.path}: has no section `{WORKFLOW_COMMIT_HEADING}`"]
    lowered = normalized(text).lower()
    phrases = list(_WORKFLOW_COMMIT_PHRASES)
    if not may_commit(file):
        phrases.append(OWN_COMMIT_PHRASE)
    problems = [
        f"{file.path}: its commit section does not state `{phrase}`"
        for phrase in phrases
        if phrase not in lowered
    ]
    if RECORDED_MESSAGE_COMMAND not in code_texts(text):
        problems.append(
            f"{file.path}: its commit section does not hold `{RECORDED_MESSAGE_COMMAND}`"
        )
    return problems


def repair_source_problems(file: InstructionFile) -> list[str]:
    """A file that allows a change outside the item names the repair policy's only source."""
    lowered = normalized(file.body).lower().replace("`run context`", "run context")
    if not any(mention in lowered for mention in _REPAIR_MENTIONS):
        return []
    return [
        f"{file.path}: allows adaptive repairs and does not state `{phrase}`"
        for phrase in _REPAIR_SOURCE_PHRASES
        if phrase not in lowered
    ]


def worker_id_problems(file: InstructionFile) -> list[str]:
    """A file that names `--worker-id` forbids inventing an identifier and reading a transcript."""
    if WORKER_ID_OPTION not in file.body:
        return []
    lowered = normalized(file.body).lower()
    return [
        f"{file.path}: names `{WORKER_ID_OPTION}` and does not state `{phrase}`"
        for phrase in _WORKER_ID_PHRASES
        if phrase not in lowered
    ]


def commit_problems(file: InstructionFile) -> list[str]:
    """Only the two orchestrating skills commit, in the fixed form and with its rules stated.

    A file that has an agent commit holds exactly the two commit commands and
    the read of the recorded message, and states the no-attribution rule, the
    check of the recorded message and the rule against rewriting history and
    skipping hooks. Any other file that mentions committing forbids it, except
    in the commit section of a developer-facing skill, which states the rule
    for a commit the developer asks for.
    """
    texts = code_texts(file.body)
    named = list(dict.fromkeys(text for text in texts if _is_commit_command(text)))
    lowered = normalized(file.body).lower()
    if not may_commit(file):
        if file.kind == "skill" and file.name in DEVELOPER_SKILLS:
            lowered = normalized(
                file.body.replace(section(file.body, WORKFLOW_COMMIT_HEADING), "")
            ).lower()
        problems = [
            f"{file.path}: `{text}` commits; only the apply and archive skills do" for text in named
        ]
        problems += [
            f"{file.path}: mentions committing without forbidding it: "
            f"`{sentence.strip().removeprefix('- ')}`"
            for sentence in _SENTENCE_END.split(lowered)
            if _COMMIT_WORD.search(sentence)
            and "not commit" not in sentence
            and "never" not in sentence
        ]
        return problems
    problems = [
        f"{file.path}: `{text}` is not one of the two commit commands"
        for text in named
        if text not in COMMIT_COMMANDS
    ]
    problems += [
        f"{file.path}: does not hold the command `{command}`"
        for command in (*COMMIT_COMMANDS, RECORDED_MESSAGE_COMMAND)
        if command not in texts
    ]
    problems += [
        f"{file.path}: does not state `{phrase}`"
        for phrase in (*_ATTRIBUTION_PHRASES, *_RECORDED_MESSAGE_PHRASES, *_HISTORY_PHRASES)
        if phrase not in lowered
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

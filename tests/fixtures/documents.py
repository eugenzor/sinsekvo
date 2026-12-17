"""The project documents read as Markdown structure, and the checks that tie them to the code.

Each ``*_problems`` function returns what is wrong with a document's text, so
the tests can show that every check fails on an altered copy. Structure comes
from markdown-it-py tokens: headings, tables, inline code and links.
"""

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

from sinsekvo.errors import ExitCode
from sinsekvo.resources import DEFAULT_CONFIG_TEMPLATE, read_resource_bytes
from tests.fixtures.instructions import CommandSpec, check_document, command_tree

REPOSITORY: Final = Path(__file__).parents[2]
README: Final = REPOSITORY / "README.md"
CHANGELOG: Final = REPOSITORY / "CHANGELOG.md"
COMPATIBILITY: Final = REPOSITORY / "docs" / "compatibility.md"
SPECIFICATION: Final = REPOSITORY / "docs" / "sinsekvo-specification-v0.5.md"
SMOKE_SUMMARY: Final = REPOSITORY / "docs" / "smoke" / "2026-12-07-claude-code" / "summary.md"

_MARKDOWN: Final = MarkdownIt("commonmark").enable("table")


def _walk(tokens: Sequence[Token]) -> Iterator[Token]:
    for token in tokens:
        yield token
        if token.children:
            yield from _walk(token.children)


@dataclass(frozen=True)
class Section:
    """A heading, its level and the source text below it up to the next heading of its level."""

    title: str
    level: int
    body: str


def sections(text: str, level: int = 2) -> dict[str, Section]:
    """The sections of ``level`` by title; a section ends at the next heading of its level or above.

    Headings come from tokens, so a ``#`` line inside a code block is no heading.
    """
    tokens = _MARKDOWN.parse(text)
    lines = text.splitlines(keepends=True)
    headings = [
        (int(token.tag[1]), tokens[index + 1].content, token.map)
        for index, token in enumerate(tokens)
        if token.type == "heading_open" and token.map is not None
    ]
    found: dict[str, Section] = {}
    for position, (heading_level, title, span) in enumerate(headings):
        if heading_level != level:
            continue
        following = [m[0] for lv, _, m in headings[position + 1 :] if lv <= level]
        end = following[0] if following else len(lines)
        found[title] = Section(title, level, "".join(lines[span[1] : end]))
    return found


def tables(text: str) -> list[list[list[str]]]:
    """Every table as its rows of cell source text, the header row first."""
    found: list[list[list[str]]] = []
    row: list[str] | None = None
    for token in _MARKDOWN.parse(text):
        if token.type == "table_open":
            found.append([])
        elif token.type == "tr_open":
            row = []
        elif token.type == "inline" and row is not None:
            row.append(token.content)
        elif token.type == "tr_close" and row is not None:
            found[-1].append(row)
            row = None
    return found


def inline_code(text: str) -> list[str]:
    return [t.content for t in _walk(_MARKDOWN.parse(text)) if t.type == "code_inline"]


def link_targets(text: str) -> list[str]:
    return [
        str(t.attrs["href"])
        for t in _walk(_MARKDOWN.parse(text))
        if t.type == "link_open" and "href" in t.attrs
    ]


def heading_anchor(title: str) -> str:
    """The anchor GitHub gives a heading: lowercase, punctuation dropped, spaces to hyphens."""
    kept = re.sub(r"[^\w\- ]", "", title.lower())
    return kept.replace(" ", "-")


# README


README_SECTIONS: Final = (
    "What Sinsekvo is",
    "Installation",
    "Quick start",
    "Workflows",
    "Command-line reference",
    "Exit codes",
    "Configuration reference",
    "Interruption and continuation",
    "Security model",
    "Known limitations",
)
WORKFLOW_COMMANDS: Final = tuple(
    f"/sinsekvo:{name}" for name in ("explore", "propose", "apply", "status", "archive")
)
EXIT_MEANINGS: Final[Mapping[ExitCode, str]] = {
    ExitCode.SUCCESS: "Success",
    ExitCode.UNEXPECTED: "Unexpected error",
    ExitCode.INVALID_INPUT: "Invalid arguments or plan",
    ExitCode.BLOCKED: "Blocked or failed gate",
    ExitCode.INCOMPATIBLE_ENVIRONMENT: "Incompatible environment",
    ExitCode.LOCK_CONFLICT: "Lock conflict",
    ExitCode.APPROVAL_MISMATCH: "Approval mismatch",
}
FIXED_VALUES: Final = (
    "`execution.stop_on_failure` accepts only `true`",
    "`openspec.schema`\nonly `spec-driven`",
    "`agent.delegation` only `native-subagent`",
    "`openspec.profile` is recorded but\nselects nothing",
)


def readme_section_problems(text: str) -> list[str]:
    present = sections(text)
    return [f"README has no section `{title}`" for title in README_SECTIONS if title not in present]


def installation_problems(text: str) -> list[str]:
    section = sections(text).get("Installation")
    if section is None:
        return ["README has no installation section"]
    code = section.body
    expected = (
        "npm install -g @fission-ai/openspec",
        "uv tool install sinsekvo",
        "sinsekvo init",
        "sinsekvo doctor",
        "never installs,\nupgrades or reconfigures OpenSpec",
    )
    return [
        f"the installation section does not say {part!r}" for part in expected if part not in code
    ]


def workflow_problems(text: str) -> list[str]:
    section = sections(text).get("Workflows")
    if section is None:
        return ["README has no workflows section"]
    problems = [
        f"the workflows section does not name {command}"
        for command in WORKFLOW_COMMANDS
        if command not in inline_code(section.body)
    ]
    if "Apply is the only way to start and to continue a plan" not in section.body:
        problems.append("the workflows section does not say that Apply continues a plan")
    return problems


def command_problems(
    text: str, tree: Mapping[tuple[str, ...], CommandSpec] | None = None
) -> list[str]:
    """Commands and options the command line lacks, and commands the reference omits."""
    tree = command_tree() if tree is None else tree
    findings = check_document("README.md", text, tree)
    problems = [problem.describe() for problem in findings.problems]
    reference = sections(text).get("Command-line reference")
    named = (
        set()
        if reference is None
        else check_document("README.md", reference.body, tree).command_paths
    )
    for path, spec in sorted(tree.items()):
        if path and not spec.group and " ".join(path) not in named:
            problems.append(f"the command-line reference does not name `sinsekvo {' '.join(path)}`")
    return problems


def exit_code_problems(text: str) -> list[str]:
    section = sections(text).get("Exit codes")
    rows = [] if section is None else [row for table in tables(section.body) for row in table[1:]]
    listed = {row[0]: row[1] for row in rows}
    expected = {str(int(code)): meaning for code, meaning in EXIT_MEANINGS.items()}
    if {int(code) for code in ExitCode} != set(map(int, expected)):
        return ["the command line's exit codes differ from the documented meanings"]
    if listed != expected:
        return [f"the exit code table {listed} differs from {expected}"]
    return []


def _key_paths(data: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(data, dict):
        for key, value in data.items():
            yield from _key_paths(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip("."), data


def default_key_paths() -> dict[str, str]:
    """Every key path of the bundled configuration with its default as YAML text."""
    template = yaml.safe_load(read_resource_bytes(DEFAULT_CONFIG_TEMPLATE))
    return {
        path: yaml.safe_dump(value, default_flow_style=True).strip().removesuffix("\n...")
        for path, value in _key_paths(template)
    }


def configuration_problems(text: str) -> list[str]:
    section = sections(text).get("Configuration reference")
    if section is None:
        return ["README has no configuration reference"]
    rows = {
        row[0].strip("`"): row[1].strip("`") for table in tables(section.body) for row in table[1:]
    }
    problems = []
    for path, default in default_key_paths().items():
        if path not in rows:
            problems.append(f"the configuration reference does not explain `{path}`")
        elif rows[path] != default:
            problems.append(
                f"`{path}` is documented with `{rows[path]}`, the template has `{default}`"
            )
    if "codex.models.<stage>.model" not in rows:
        problems.append("the configuration reference does not explain `codex.models`")
    problems += [
        f"the configuration reference does not say {phrase!r}"
        for phrase in FIXED_VALUES
        if phrase not in section.body
    ]
    return problems


def link_problems(text: str) -> list[str]:
    anchors = {heading_anchor(section) for level in (2, 3) for section in sections(text, level)}
    problems = []
    for target in link_targets(text):
        if target.startswith("#"):
            if target[1:] not in anchors:
                problems.append(f"the anchor {target} names no heading")
        elif not target.startswith("https://"):
            problems.append(f"the link {target} is not absolute")
    return problems


# The specification


SPECIFICATION_DIGEST: Final = "3f3a1e4581d070d31ab3113dba6001c807d019ae9a28de97ab91eab034c1da3a"
ORIGINAL_STATUS: Final = b"| Status | Proposed, not implemented |\n"
CURRENT_STATUS: Final = b"| Status | MVP implemented in Sinsekvo 0.1.0; not published |\n"


def specification_problems(content: bytes) -> list[str]:
    """The specification may differ from its reviewed bytes in its status row only."""
    if content.count(CURRENT_STATUS) != 1:
        return ["the specification's status row does not state the implemented, unpublished MVP"]
    original = content.replace(CURRENT_STATUS, ORIGINAL_STATUS)
    if hashlib.sha256(original).hexdigest() != SPECIFICATION_DIGEST:
        return ["the specification differs from its reviewed text outside the status row"]
    return []


# Compatibility matrix


def _python_classifiers(project: Mapping[str, Any]) -> list[str]:
    return [
        c.removeprefix("Programming Language :: Python :: ")
        for c in project["project"]["classifiers"]
        if c.startswith("Programming Language :: Python :: 3.")
    ]


# The operating system of each CI runner image family.
RUNNER_SYSTEMS: Final = {"ubuntu": "Linux", "macos": "macOS", "windows": "Windows"}


def smoke_facts(summary: str) -> dict[str, str]:
    """The host version, OpenSpec release and date the stored summary states."""
    facts = {}
    for line in summary.splitlines():
        for label, key in (
            ("- Agent host: ", "host"),
            ("- OpenSpec: ", "openspec"),
            ("- Date: ", "date"),
        ):
            if line.startswith(label):
                facts[key] = line.removeprefix(label).split(" ")[0]
    return facts


def compatibility_problems(
    text: str,
    *,
    supported_range: str,
    tested: Sequence[str],
    python_versions: Sequence[str],
    runners: Sequence[str],
    smoke: Mapping[str, str],
) -> list[str]:
    problems = []
    if f"`{supported_range}`" not in text:
        problems.append(f"the matrix does not state the supported range {supported_range}")
    rows = [row for table in tables(text) for row in table[1:]]
    releases = [row[0] for row in rows if re.fullmatch(r"\d+\.\d+\.\d+", row[0])]
    if releases != list(tested):
        problems.append(
            f"the matrix lists the releases {releases}, the package tests {list(tested)}"
        )
    for row in rows:
        if row[0] in tested and not row[1].strip():
            problems.append(f"the matrix does not say what tested {row[0]}")
    pythons = [row[0] for row in rows if re.fullmatch(r"3\.\d+", row[0])]
    if pythons != list(python_versions):
        problems.append(
            f"the matrix lists Python {pythons}, the package declares {list(python_versions)}"
        )
    systems = {row[0]: row[1] for row in rows if row[0] in {"Linux", "macOS", "Windows"}}
    supported = {RUNNER_SYSTEMS.get(runner.split("-")[0], runner) for runner in runners}
    expected = {name: "supported" if name in supported else "not supported" for name in systems}
    if (
        set(systems) != {"Linux", "macOS", "Windows"}
        or systems != expected
        or not supported <= set(systems)
    ):
        problems.append(f"the operating systems are {systems}, CI runs on {sorted(supported)}")
    hosts = {row[0]: row for row in rows if row[0] in {"Claude Code", "Codex"}}
    claude = hosts.get("Claude Code")
    if (
        claude is None
        or claude[1] != smoke["host"]
        or smoke["openspec"] not in claude[3]
        or (smoke["date"] not in claude[3])
    ):
        problems.append(
            f"the Claude Code row does not state {smoke['host']}, OpenSpec {smoke['openspec']} "
            f"and {smoke['date']} from the session record"
        )
    codex = hosts.get("Codex")
    if codex is None or codex[2] != "not supported" or "explicit model mappings" not in codex[3]:
        problems.append("the Codex row does not say that Codex is not supported")
    return problems


# Changelog


def changelog_problems(text: str, version: str) -> list[str]:
    entries = [title for title in sections(text) if title.startswith("[")]
    if not entries:
        return ["the changelog has no entry"]
    newest = entries[0]
    problems = []
    if not newest.startswith(f"[{version}]"):
        problems.append(f"the newest entry {newest!r} is not version {version}")
    if "Unreleased" not in newest:
        problems.append("the newest entry is not marked as unreleased")
    first = entries[-1]
    if not first.startswith("[0.1.0]"):
        problems.append(f"the oldest entry {first!r} is not the first version 0.1.0")
    body = sections(text)[first].body
    topics = (
        "Command line",
        "Plan format",
        "Execution engine",
        "Recovery",
        "Installer and adapters",
        "Bundled skills",
        "Supported environment",
    )
    problems += [
        f"the first entry does not cover {topic}" for topic in topics if f"**{topic}.**" not in body
    ]
    return problems

"""The bundled instruction files, read the way the consistency tests need them.

An instruction file is a skill document, a command wrapper or a subagent
template. Its structure comes from Markdown tokens, never from a pattern over
prose: inline code and the lines of fenced code are the only places where a
command can be named, and a fenced ``json`` block is the only place for an
example document. Every ``sinsekvo`` invocation found there is resolved
against the command tree the command line itself runs.
"""

import json
import re
import shlex
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import typer
from markdown_it import MarkdownIt
from markdown_it.token import Token

from sinsekvo.cli import app
from sinsekvo.core.frontmatter import split_front_matter
from sinsekvo.installer.bundle import AssetKind
from sinsekvo.resources import read_resource_bytes

PROGRAM = "sinsekvo"
OPENSPEC = "openspec"
HELP_OPTION = "--help"
_OPTION_PREFIX = "--"
_SHELL_OPERATORS = frozenset({"|", "||", "&&", ";", ">", ">>", "<", "2>", "2>&1", "&"})
_MARKDOWN = MarkdownIt("commonmark")
# The program as a word of its own, followed by an argument, anywhere but at the start.
_INVOCATION_INSIDE = re.compile(rf"(?<![\w/.`-]){PROGRAM}\s+\S")


@dataclass(frozen=True)
class InstructionFile:
    """One bundled instruction file: its kind, its asset name and its text."""

    kind: AssetKind
    name: str
    path: str
    text: str

    @property
    def front_matter(self) -> Any:
        parsed = split_front_matter(self.text)
        return None if parsed is None else parsed.data

    @property
    def body(self) -> str:
        parsed = split_front_matter(self.text)
        return self.text if parsed is None else parsed.body


def bundled_instructions() -> list[InstructionFile]:
    """Every Markdown file the bundle index lists: skills, command wrappers and templates."""
    index = json.loads(read_resource_bytes("index.json"))
    files: list[InstructionFile] = []
    for skill in index["skills"]:
        for file in skill["files"]:
            path = f"skills/{skill['name']}/{file}"
            files.append(_instruction("skill", skill["name"], path))
    for command in index["commands"]:
        files.append(_instruction("command", command["workflow"], command["template"]))
    for agent in index["agents"]:
        files.append(_instruction("agent", agent["name"], agent["template"]))
    return files


def _instruction(kind: AssetKind, name: str, path: str) -> InstructionFile:
    return InstructionFile(kind, name, path, read_resource_bytes(path).decode("utf-8"))


def instruction(files: Sequence[InstructionFile], kind: AssetKind, name: str) -> InstructionFile:
    (found,) = [file for file in files if file.kind == kind and file.name == name]
    return found


# Code in a document


@dataclass(frozen=True)
class Fence:
    """A fenced code block: its info string and its content without the delimiters."""

    info: str
    content: str


def _walk(tokens: Sequence[Token]) -> Iterator[Token]:
    for token in tokens:
        yield token
        if token.children:
            yield from _walk(token.children)


def _tokens(body: str) -> list[Token]:
    return list(_walk(_MARKDOWN.parse(body)))


def inline_code(body: str) -> list[str]:
    """The text of every inline code span, in document order."""
    return [token.content.strip() for token in _tokens(body) if token.type == "code_inline"]


def fences(body: str) -> list[Fence]:
    """Every code block, fenced or indented, also inside lists and quotes."""
    return [
        Fence(token.info.strip(), token.content)
        for token in _tokens(body)
        if token.type in ("fence", "code_block")
    ]


def logical_lines(content: str) -> list[str]:
    """The lines of a code block, a line ending in a backslash joined with the next."""
    joined: list[str] = []
    pending = ""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.endswith("\\"):
            pending += stripped[:-1].rstrip() + " "
            continue
        joined.append(pending + stripped)
        pending = ""
    if pending:
        joined.append(pending.rstrip())
    return [line for line in joined if line]


def code_spans(body: str) -> list[tuple[str, bool]]:
    """Everything a document writes as code, with whether it is a line of a fenced block."""
    spans = [(text, False) for text in inline_code(body)]
    for fence in fences(body):
        spans += [(line, True) for line in logical_lines(fence.content)]
    return spans


def code_texts(body: str) -> list[str]:
    """Everything a document writes as code: inline spans and the logical lines of fences."""
    return [text for text, _ in code_spans(body)]


def json_objects(body: str) -> list[tuple[bytes, dict[str, Any]]]:
    """Every fenced ``json`` block that holds one object, as its bytes and its value."""
    found = []
    for fence in fences(body):
        if fence.info != "json":
            continue
        document = json.loads(fence.content)
        if isinstance(document, dict):
            found.append((fence.content.encode("utf-8"), document))
    return found


def evidence_examples(body: str) -> list[tuple[bytes, dict[str, Any]]]:
    """The fenced ``json`` objects that present themselves as evidence documents."""
    return [
        (raw, document)
        for raw, document in json_objects(body)
        if "kind" in document and "schemaVersion" in document
    ]


# The command tree


@dataclass(frozen=True)
class OptionSpec:
    flag: bool
    choices: frozenset[str] | None
    required: bool = False


@dataclass(frozen=True)
class CommandSpec:
    """One node of the command tree: a group or a command with its parameters."""

    path: tuple[str, ...]
    group: bool
    options: Mapping[str, OptionSpec]
    arguments: int
    required_arguments: int = 0

    @property
    def required_options(self) -> list[str]:
        return sorted(name for name, option in self.options.items() if option.required)


def _choices(parameter: Any) -> frozenset[str] | None:
    """The fixed values of an option, from Typer's descriptor or Click's ``Choice`` type."""
    descriptor = getattr(parameter, "type_descriptor", None)
    values = getattr(descriptor, "choices", None)
    if values is None:
        values = getattr(getattr(parameter, "type", None), "choices", None)
    if values is None:
        return None
    return frozenset(str(getattr(value, "value", value)) for value in values)


def _spec(path: tuple[str, ...], command: Any) -> CommandSpec:
    options: dict[str, OptionSpec] = {HELP_OPTION: OptionSpec(flag=True, choices=None)}
    arguments = 0
    required_arguments = 0
    for parameter in command.params:
        declared = [*parameter.opts, *parameter.secondary_opts]
        required = bool(getattr(parameter, "required", False))
        if not any(name.startswith(_OPTION_PREFIX) for name in declared):
            arguments += 1
            required_arguments += required
            continue
        spec = OptionSpec(bool(parameter.is_flag), _choices(parameter), required)
        options.update({name: spec for name in declared if name.startswith(_OPTION_PREFIX)})
    return CommandSpec(path, hasattr(command, "commands"), options, arguments, required_arguments)


def command_tree() -> dict[tuple[str, ...], CommandSpec]:
    """Every group and command of the ``sinsekvo`` command line, keyed by its path."""
    tree: dict[tuple[str, ...], CommandSpec] = {}

    def visit(path: tuple[str, ...], command: Any) -> None:
        tree[path] = _spec(path, command)
        for name, child in getattr(command, "commands", {}).items():
            visit((*path, name), child)

    visit((), typer.main.get_command(app))
    return tree


def all_options(tree: Mapping[tuple[str, ...], CommandSpec]) -> dict[str, list[OptionSpec]]:
    """Each option name with its specification on every command that has it."""
    found: dict[str, list[OptionSpec]] = {}
    for spec in tree.values():
        for name, option in spec.options.items():
            if name != HELP_OPTION:
                found.setdefault(name, []).append(option)
    return found


# Checking a document against the tree


@dataclass(frozen=True)
class Problem:
    """Something an instruction names that the command line does not have."""

    file: str
    text: str
    message: str

    def describe(self) -> str:
        return f"{self.file}: `{self.text}`: {self.message}"


@dataclass
class Findings:
    """What one document names: its invocations, its bare options and its problems."""

    commands: list[tuple[str, ...]] = field(default_factory=list)
    options: set[str] = field(default_factory=set)
    openspec_paths: set[tuple[str, ...]] = field(default_factory=set)
    problems: list[Problem] = field(default_factory=list)

    @property
    def command_paths(self) -> set[str]:
        return {" ".join(path) for path in self.commands}


def is_placeholder(token: str) -> bool:
    """A token the reader replaces: ``<plan-id>``, a shell variable or a substitution."""
    return (token.startswith("<") and token.endswith(">")) or "$" in token


def _split(text: str) -> tuple[list[str], bool] | None:
    """The words of the first command of ``text``, and whether a shell operator follows it."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        return None
    for index, token in enumerate(tokens):
        if token in _SHELL_OPERATORS:
            return tokens[:index], True
        if token.endswith(";"):
            return [*tokens[:index], token.rstrip(";")], True
    return tokens, False


def _check_value(spec: OptionSpec, name: str, value: str) -> str | None:
    if spec.choices is None or is_placeholder(value) or value in spec.choices:
        return None
    return f"`{value}` is not a value of {name} ({', '.join(sorted(spec.choices))})"


def _check_invocation(
    tokens: Sequence[str], tree: Mapping[tuple[str, ...], CommandSpec], *, complete: bool = False
) -> tuple[tuple[str, ...], set[str], str | None]:
    """The command path and options of one invocation, and the first thing wrong with it.

    A ``complete`` invocation, as a line of a fenced block is, must also carry
    every required argument and option; an inline mention may name a command
    without them.
    """
    path: tuple[str, ...] = ()
    position = 1
    while position < len(tokens) and (*path, tokens[position]) in tree:
        path = (*path, tokens[position])
        position += 1
    spec = tree[path]
    rest = list(tokens[position:])
    used: set[str] = set()
    if spec.group and (not rest or not rest[0].startswith(_OPTION_PREFIX)):
        named = rest[0] if rest else "nothing"
        prefix = " ".join((PROGRAM, *path))
        return path, used, f"`{prefix}` has no command `{named}`"
    positionals = 0
    while rest:
        token = rest.pop(0)
        if not token.startswith(_OPTION_PREFIX):
            positionals += 1
            continue
        name, separator, attached = token.partition("=")
        option = spec.options.get(name)
        if option is None:
            command = " ".join((PROGRAM, *path))
            return path, used, f"`{command}` has no option {name}"
        used.add(name)
        if option.flag:
            continue
        if not separator and not rest:
            return path, used, f"{name} needs a value"
        problem = _check_value(option, name, attached if separator else rest.pop(0))
        if problem is not None:
            return path, used, problem
    command = " ".join((PROGRAM, *path))
    if positionals > spec.arguments:
        return path, used, f"`{command}` takes {spec.arguments} argument(s), not {positionals}"
    if complete:
        if positionals < spec.required_arguments:
            return path, used, f"`{command}` needs {spec.required_arguments} argument(s)"
        missing = [name for name in spec.required_options if name not in used]
        if missing:
            return path, used, f"`{command}` needs {', '.join(missing)}"
    return path, used, None


def _check_bare_option(
    tokens: Sequence[str],
    options: Mapping[str, Sequence[OptionSpec]],
    foreign_options: frozenset[str],
) -> str | None:
    name = tokens[0].partition("=")[0]
    if name in foreign_options:
        return None
    specs = options.get(name)
    if specs is None:
        return f"no `{PROGRAM}` command has the option {name}"
    if len(tokens) < 2:
        return None
    problems = [_check_value(spec, name, tokens[1]) for spec in specs]
    return next((problem for problem in problems if problem is not None), None)


def _openspec_path(tokens: Sequence[str]) -> tuple[str, ...]:
    path: list[str] = []
    for token in tokens[1:]:
        if token.startswith("-") or is_placeholder(token) or not token.isascii():
            break
        path.append(token)
    return tuple(path)


def check_document(
    file: str,
    body: str,
    tree: Mapping[tuple[str, ...], CommandSpec] | None = None,
    *,
    foreign_options: frozenset[str] = frozenset(),
) -> Findings:
    """Resolve everything ``body`` writes as code against the command line.

    ``foreign_options`` are options of other programs that a document may
    name on their own, such as the OpenSpec flags an instruction forbids.
    """
    tree = command_tree() if tree is None else tree
    options = all_options(tree)
    groups = {path[0] for path, spec in tree.items() if len(path) == 1 and spec.group}
    findings = Findings()
    for text, fenced in code_spans(body):
        split = _split(text)
        if split is None or not split[0]:
            continue
        tokens, chained = split
        problem: str | None = None
        if tokens[0] != PROGRAM and _INVOCATION_INSIDE.search(text):
            findings.problems.append(
                Problem(file, text, f"`{PROGRAM}` is not the first word; show the plain command")
            )
            continue
        if tokens[0] in groups and len(tokens) > 1 and not fenced:
            # A command named without the program, as in "`run next` offers a stage".
            tokens = [PROGRAM, *tokens]
        if tokens[0] == PROGRAM and len(tokens) > 1:
            path, used, problem = _check_invocation(tokens, tree, complete=fenced)
            findings.commands.append(path)
            findings.options |= used
            if problem is None and chained:
                problem = "the command is chained or piped; instructions show one plain command"
        elif tokens[0] == OPENSPEC and len(tokens) > 1:
            findings.openspec_paths.add(_openspec_path(tokens))
        elif tokens[0].startswith(_OPTION_PREFIX) and len(tokens) <= 2:
            findings.options.add(tokens[0].partition("=")[0])
            problem = _check_bare_option(tokens, options, foreign_options)
        if problem is not None:
            findings.problems.append(Problem(file, text, problem))
    return findings


def check_file(
    file: InstructionFile,
    tree: Mapping[tuple[str, ...], CommandSpec] | None = None,
    *,
    foreign_options: frozenset[str] = frozenset(),
) -> Findings:
    return check_document(file.path, file.body, tree, foreign_options=foreign_options)

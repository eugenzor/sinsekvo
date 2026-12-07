"""What the package's source never does: shells, own process starts, network clients.

The check reads every module of ``src/sinsekvo`` with :mod:`ast`, so nothing
is imported or run. Each rule reports the file and the line of the offending
node; the self-tests feed the walker synthetic sources with one violation each.
"""

import ast
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).parents[2]
PACKAGE = REPOSITORY / "src" / "sinsekvo"

PROCESS_MODULE = "core/process.py"
LOCK_MODULE = "persistence/lock.py"
# Modules that start other programs, or that exist only to do so.
PROCESS_STARTERS = frozenset({"subprocess", "pty", "commands", "multiprocessing"})
# Clients of the network, and the modules they are built on.
NETWORK_MODULES = frozenset(
    {
        "aiohttp",
        "asyncio",
        "ftplib",
        "http",
        "httpx",
        "imaplib",
        "poplib",
        "requests",
        "smtplib",
        "socketserver",
        "ssl",
        "telnetlib",
        "urllib.request",
        "urllib3",
        "webbrowser",
        "xmlrpc",
    }
)
OS_PROCESS_FUNCTIONS = frozenset(
    {"system", "popen", "fork", "forkpty", "startfile"}
    | {f"exec{suffix}" for suffix in ("l", "le", "lp", "lpe", "v", "ve", "vp", "vpe")}
    | {f"spawn{suffix}" for suffix in ("l", "le", "lp", "lpe", "v", "ve", "vp", "vpe")}
    | {"posix_spawn", "posix_spawnp"}
)
DYNAMIC_BUILTINS = frozenset({"eval", "exec", "compile", "__import__"})
# Imports by name at runtime, which would hide any module from this check.
DYNAMIC_IMPORT_FUNCTIONS = frozenset({"import_module", "__import__"})
# Attributes that ``getattr`` with a literal name must not fetch: the same
# process starts, network calls and dynamic imports, reached without a dot.
DYNAMIC_ATTRIBUTES = OS_PROCESS_FUNCTIONS | frozenset(
    {
        "Popen",
        "run",
        "call",
        "check_call",
        "check_output",
        "connect",
        "create_connection",
        "getaddrinfo",
        "import_module",
    }
)
ALLOWED_SOCKET_NAMES = frozenset({"gethostname"})
RUNTIME_DEPENDENCIES = frozenset({"markdown-it-py", "pydantic", "pyyaml", "typer"})


@dataclass(frozen=True)
class Violation:
    file: str
    line: int
    message: str

    def describe(self) -> str:
        return f"{self.file}:{self.line}: {self.message}"


def _module_matches(name: str, refused: frozenset[str]) -> str | None:
    """The refused module that ``name`` is, or is a submodule of."""
    for module in refused:
        if name == module or name.startswith(module + "."):
            return module
    return None


def _imported_modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    """Every module name the statement imports, ``from a import b`` counting as ``a.b`` too."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level or node.module is None:
        return []
    return [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]


def _is_false(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value is False


def _is_command_string(node: ast.expr) -> bool:
    """A string literal or an f-string: a command line, not an argument array."""
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str | bytes)
    )


class _Scanner(ast.NodeVisitor):
    def __init__(self, relative: str) -> None:
        self.relative = relative
        self.violations: list[Violation] = []
        self.os_aliases: set[str] = {"os"}
        self.subprocess_aliases: set[str] = set()
        self.socket_aliases: set[str] = set()
        self.importlib_aliases: set[str] = set()
        self.process_starts: list[int] = []

    def add(self, node: ast.AST, message: str) -> None:
        self.violations.append(Violation(self.relative, getattr(node, "lineno", 0), message))

    # Imports

    def _check_import(self, node: ast.Import | ast.ImportFrom) -> None:
        for name in _imported_modules(node):
            starter = _module_matches(name, PROCESS_STARTERS)
            if starter is not None and not (
                starter == "subprocess" and self.relative == PROCESS_MODULE
            ):
                self.add(node, f"imports `{name}`, which starts processes")
            network = _module_matches(name, NETWORK_MODULES)
            if network is not None:
                self.add(node, f"imports `{name}`, a network client")
            if name in {f"importlib.{function}" for function in DYNAMIC_IMPORT_FUNCTIONS} or (
                isinstance(node, ast.Import) and name == "importlib"
            ):
                self.add(node, f"imports `{name}`, which imports modules by name")
            if name == "socket" and self.relative != LOCK_MODULE:
                self.add(node, "imports `socket` outside the lock module")
        if isinstance(node, ast.ImportFrom) and node.module == "socket" and not node.level:
            for alias in node.names:
                if alias.name not in ALLOWED_SOCKET_NAMES:
                    self.add(node, f"imports `socket.{alias.name}`; only gethostname is allowed")
        if isinstance(node, ast.ImportFrom) and node.module == "os" and not node.level:
            for alias in node.names:
                if alias.name in OS_PROCESS_FUNCTIONS:
                    self.add(node, f"imports `os.{alias.name}`, which starts a process")
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name
                if alias.name == "os":
                    self.os_aliases.add(bound)
                elif alias.name == "subprocess":
                    self.subprocess_aliases.add(bound)
                elif alias.name == "socket":
                    self.socket_aliases.add(bound)
                if alias.name.split(".")[0] == "importlib":
                    self.importlib_aliases.add(bound.split(".")[0])
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess" and not node.level:
            self.subprocess_aliases.update(alias.asname or alias.name for alias in node.names)

    def visit_Import(self, node: ast.Import) -> None:
        self._check_import(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._check_import(node)

    # Uses

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name):
            owner = node.value.id
            if owner in self.os_aliases and node.attr in OS_PROCESS_FUNCTIONS:
                self.add(node, f"uses `os.{node.attr}`, which starts a process")
            if owner in self.importlib_aliases and node.attr in DYNAMIC_IMPORT_FUNCTIONS:
                self.add(node, f"uses `importlib.{node.attr}`, which imports modules by name")
            if owner in self.socket_aliases and node.attr not in ALLOWED_SOCKET_NAMES:
                self.add(node, f"uses `socket.{node.attr}`; only gethostname is allowed")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id in DYNAMIC_BUILTINS:
            self.add(node, f"calls `{node.func.id}`, which evaluates code")
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in DYNAMIC_ATTRIBUTES
        ):
            self.add(node, f"fetches `{node.args[1].value}` with getattr")
        for keyword in node.keywords:
            if keyword.arg == "shell" and not _is_false(keyword.value):
                self.add(node, "passes `shell` with a value other than False")
        if self._starts_subprocess(node):
            self.process_starts.append(node.lineno)
            if not node.args or _is_command_string(node.args[0]):
                self.add(node, "starts a process without an argument array")
            if not any(
                keyword.arg == "shell" and _is_false(keyword.value) for keyword in node.keywords
            ):
                self.add(node, "starts a process without `shell=False`")
        self.generic_visit(node)

    def _starts_subprocess(self, node: ast.Call) -> bool:
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            return func.value.id in self.subprocess_aliases
        return isinstance(func, ast.Name) and func.id in self.subprocess_aliases


def scan_source(relative: str, source: str) -> list[Violation]:
    """The violations of one module, given by its path relative to the package."""
    scanner = _Scanner(relative)
    scanner.visit(ast.parse(source, filename=relative))
    return scanner.violations


def package_modules() -> Iterator[tuple[str, str]]:
    for path in sorted(PACKAGE.rglob("*.py")):
        yield path.relative_to(PACKAGE).as_posix(), path.read_text(encoding="utf-8")


def scan_package() -> list[Violation]:
    return [
        violation
        for relative, source in package_modules()
        for violation in scan_source(relative, source)
    ]


def _requirement_name(requirement: str) -> str:
    for index, character in enumerate(requirement):
        if not (character.isalnum() or character in "-_."):
            return requirement[:index].lower().replace("_", "-")
    return requirement.lower().replace("_", "-")


def runtime_dependencies(pyproject: str) -> set[str]:
    project = tomllib.loads(pyproject)["project"]
    return {_requirement_name(requirement) for requirement in project["dependencies"]}


# The package as released


def test_package_has_no_shell_process_start_or_network_client() -> None:
    violations = scan_package()

    assert violations == [], "\n".join(violation.describe() for violation in violations)


def test_only_the_process_module_starts_programs() -> None:
    starts: dict[str, list[int]] = {}
    for relative, source in package_modules():
        scanner = _Scanner(relative)
        scanner.visit(ast.parse(source))
        if scanner.process_starts:
            starts[relative] = scanner.process_starts

    assert list(starts) == [PROCESS_MODULE]
    assert len(starts[PROCESS_MODULE]) == 1


def test_runtime_dependencies_are_the_four_known_ones() -> None:
    pyproject = (REPOSITORY / "pyproject.toml").read_text(encoding="utf-8")

    assert runtime_dependencies(pyproject) == RUNTIME_DEPENDENCIES


# Self-tests: each kind of violation is reported with its file and line


@pytest.mark.parametrize(
    ("relative", "source", "message"),
    [
        ("core/x.py", "import os\nos.system('ls')\n", "uses `os.system`"),
        ("core/x.py", "import os as o\n\no.popen('ls')\n", "uses `os.popen`"),
        ("core/x.py", "import os\nos.execvp('ls', ['ls'])\n", "uses `os.execvp`"),
        ("core/x.py", "import os\nos.posix_spawn('ls', ['ls'], {})\n", "uses `os.posix_spawn`"),
        ("core/x.py", "from os import spawnl\n", "imports `os.spawnl`"),
        ("core/x.py", "import subprocess\n", "imports `subprocess`"),
        ("core/x.py", "from subprocess import run\n", "imports `subprocess`"),
        ("core/x.py", "import pty\n", "imports `pty`"),
        ("core/x.py", "import multiprocessing\n", "imports `multiprocessing`"),
        ("core/x.py", "\nx = eval('1')\n", "calls `eval`"),
        ("core/x.py", "exec('pass')\n", "calls `exec`"),
        ("core/x.py", "m = __import__('os')\n", "calls `__import__`"),
        ("core/x.py", "import importlib\n", "imports `importlib`"),
        ("core/x.py", "from importlib import import_module\n", "imports `importlib.import_module`"),
        ("core/x.py", "import os\ngetattr(os, 'system')('ls')\n", "fetches `system` with getattr"),
        (
            "core/x.py",
            "import importlib.resources\nimportlib.import_module('subprocess')\n",
            "uses `importlib.import_module`",
        ),
        ("core/x.py", "import http.client\n", "imports `http.client`, a network client"),
        ("core/x.py", "from urllib import request\n", "imports `urllib.request`"),
        ("core/x.py", "import urllib.request\n", "imports `urllib.request`"),
        ("core/x.py", "import requests\n", "imports `requests`, a network client"),
        ("core/x.py", "import httpx\n", "imports `httpx`, a network client"),
        ("core/x.py", "import ssl\n", "imports `ssl`, a network client"),
        ("core/x.py", "import asyncio\n", "imports `asyncio`, a network client"),
        ("core/x.py", "import smtplib\n", "imports `smtplib`, a network client"),
        ("core/x.py", "from xmlrpc.client import ServerProxy\n", "imports `xmlrpc.client`"),
        ("core/x.py", "import socket\n", "imports `socket` outside the lock module"),
        (LOCK_MODULE, "import socket\nsocket.create_connection(('h', 1))\n", "socket.create_c"),
        (LOCK_MODULE, "from socket import socket\n", "imports `socket.socket`"),
        (
            PROCESS_MODULE,
            "import subprocess\nsubprocess.run(['x'], shell=True)\n",
            "passes `shell` with a value other than False",
        ),
        (
            PROCESS_MODULE,
            "import subprocess\nsubprocess.run(['x'], check=False)\n",
            "starts a process without `shell=False`",
        ),
        (
            PROCESS_MODULE,
            "import subprocess\nsubprocess.run('ls -l', shell=False)\n",
            "starts a process without an argument array",
        ),
        (
            PROCESS_MODULE,
            "import subprocess\nsubprocess.Popen(f'ls {x}', shell=False)\n",
            "starts a process without an argument array",
        ),
        ("core/x.py", "def f(run):\n    return run(['x'], shell=1)\n", "passes `shell`"),
    ],
)
def test_each_violation_is_reported_with_file_and_line(
    relative: str, source: str, message: str
) -> None:
    line = source.count("\n")

    violations = scan_source(relative, source)

    assert any(
        violation.line == line and message in violation.message for violation in violations
    ), violations
    assert all(violation.file == relative for violation in violations)
    assert any(violation.describe().startswith(f"{relative}:{line}: ") for violation in violations)


def test_allowed_forms_are_not_reported() -> None:
    process = (
        "import subprocess\n"
        "def run(argv):\n"
        "    return subprocess.run(argv, shell=False, check=False)\n"
    )
    lock = "import socket\nhost = socket.gethostname()\n"
    plain = (
        "import os\nimport urllib.parse\nfrom importlib.resources import files\n"
        "from importlib import metadata, resources\nimport importlib.resources\n"
        "pid = os.getpid()\nos.kill(pid, 0)\nencoding = getattr(object(), 'encoding', None)\n"
    )

    assert scan_source(PROCESS_MODULE, process) == []
    assert scan_source(LOCK_MODULE, lock) == []
    assert scan_source("core/x.py", plain) == []


def test_an_added_dependency_is_reported() -> None:
    pyproject = (REPOSITORY / "pyproject.toml").read_text(encoding="utf-8")
    altered = pyproject.replace('"typer>=', '"requests>=2.0",\n    "typer>=', 1)

    assert runtime_dependencies(altered) - RUNTIME_DEPENDENCIES == {"requests"}

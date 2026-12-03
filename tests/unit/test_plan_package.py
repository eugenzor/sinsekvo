"""Structural rules of the ``sinsekvo.plans`` package."""

import ast
from pathlib import Path

import sinsekvo.plans

PACKAGE = Path(sinsekvo.plans.__file__).parent


def _imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


def _modules() -> list[Path]:
    modules = sorted(PACKAGE.glob("*.py"))
    assert len(modules) >= 12
    return modules


def test_no_module_of_the_package_uses_regular_expressions() -> None:
    offenders = [path.name for path in _modules() if _imported_modules(path) & {"re", "regex"}]

    assert offenders == []


def test_only_blocks_imports_the_markdown_parser() -> None:
    importers = [path.name for path in _modules() if "markdown_it" in _imported_modules(path)]

    assert importers == ["blocks.py"]

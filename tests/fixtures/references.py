"""Resolving references to tests and files that the project documents cite as evidence.

A test reference is ``tests/<path>.py::<function>`` or
``tests/<path>.py::<Class>::<function>``. It is resolved by parsing the file
with ``ast``: nothing is imported or collected, and a parametrized test counts
once under its function name.
"""

import ast
from functools import cache
from pathlib import Path
from typing import Final

REPOSITORY: Final = Path(__file__).parents[2]


@cache
def _definitions(path: Path) -> frozenset[str]:
    """``name`` for each top-level test function and ``Class::name`` for each test method."""
    tree = ast.parse(path.read_bytes(), filename=str(path))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
            "test"
        ):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            names.update(
                f"{node.name}::{child.name}"
                for child in node.body
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
                and child.name.startswith("test")
            )
    return frozenset(names)


def is_test_reference(text: str) -> bool:
    return text.startswith("tests/") and ".py::" in text


def missing_test(reference: str, root: Path = REPOSITORY) -> str | None:
    """Why ``reference`` does not name an existing test, or ``None`` when it does."""
    file, _, name = reference.partition("::")
    path = root / file
    if not file.endswith(".py") or not path.is_file():
        return f"the test file {file} does not exist"
    if name not in _definitions(path):
        return f"{file} has no test {name}"
    return None


def missing_file(reference: str, root: Path = REPOSITORY) -> str | None:
    """Why ``reference`` does not name an existing file or directory, or ``None``."""
    if not (root / reference).exists():
        return f"{reference} does not exist"
    return None

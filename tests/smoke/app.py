"""The tiny application of the disposable repository: a library of books.

It is deliberately small and complete: one module, its tests, and nothing
about members, loans or reports, which the session's initiative adds.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Final

LIBRARY: Final = '''"""An in-memory library of books."""

from dataclasses import dataclass


class UnknownBookError(KeyError):
    """No book with the given ISBN is in the library."""


class DuplicateBookError(ValueError):
    """A book with the given ISBN is already in the library."""


@dataclass(frozen=True)
class Book:
    isbn: str
    title: str
    author: str


class Library:
    """Books by ISBN, listed in the order of their titles."""

    def __init__(self) -> None:
        self._books: dict[str, Book] = {}

    def add_book(self, isbn: str, title: str, author: str) -> Book:
        if isbn in self._books:
            raise DuplicateBookError(isbn)
        book = Book(isbn=isbn, title=title, author=author)
        self._books[isbn] = book
        return book

    def get_book(self, isbn: str) -> Book:
        try:
            return self._books[isbn]
        except KeyError:
            raise UnknownBookError(isbn) from None

    def remove_book(self, isbn: str) -> None:
        self.get_book(isbn)
        del self._books[isbn]

    def books(self) -> list[Book]:
        return sorted(self._books.values(), key=lambda book: (book.title, book.isbn))

    def find_by_author(self, author: str) -> list[Book]:
        return [book for book in self.books() if book.author == author]
'''

PACKAGE: Final = '''"""Shelf: a small library of books."""

from shelf.library import Book, DuplicateBookError, Library, UnknownBookError

__all__ = ["Book", "DuplicateBookError", "Library", "UnknownBookError"]
'''

TESTS: Final = """import pytest

from shelf import Book, DuplicateBookError, Library, UnknownBookError


@pytest.fixture
def library() -> Library:
    library = Library()
    library.add_book("978-0", "Zorba the Greek", "Nikos Kazantzakis")
    library.add_book("978-1", "Dune", "Frank Herbert")
    library.add_book("978-2", "Children of Dune", "Frank Herbert")
    return library


def test_books_are_listed_by_title(library: Library) -> None:
    assert [book.title for book in library.books()] == [
        "Children of Dune",
        "Dune",
        "Zorba the Greek",
    ]


def test_get_book(library: Library) -> None:
    assert library.get_book("978-1") == Book("978-1", "Dune", "Frank Herbert")


def test_unknown_book(library: Library) -> None:
    with pytest.raises(UnknownBookError):
        library.get_book("978-9")


def test_duplicate_book(library: Library) -> None:
    with pytest.raises(DuplicateBookError):
        library.add_book("978-1", "Dune", "Frank Herbert")


def test_remove_book(library: Library) -> None:
    library.remove_book("978-0")

    assert [book.isbn for book in library.books()] == ["978-2", "978-1"]
    with pytest.raises(UnknownBookError):
        library.remove_book("978-0")


def test_find_by_author(library: Library) -> None:
    assert [book.title for book in library.find_by_author("Frank Herbert")] == [
        "Children of Dune",
        "Dune",
    ]
    assert library.find_by_author("Nobody") == []
"""

README: Final = """# Shelf

A small in-memory library of books, used to try out tools.

- `shelf/library.py` holds the `Library` and its `Book` records.
- `tests/` holds the pytest tests. Run them with `python -m pytest -q`.

The package has no dependencies besides the standard library. It uses a flat
layout: the `shelf` package lies in the repository root.
"""

GITIGNORE: Final = """__pycache__/
*.py[cod]
.pytest_cache/
"""

FILES: Final[Mapping[str, str]] = {
    "README.md": README,
    ".gitignore": GITIGNORE,
    "shelf/__init__.py": PACKAGE,
    "shelf/library.py": LIBRARY,
    "tests/test_library.py": TESTS,
}

CHECK: Final = ("python", "-m", "pytest", "-q")
"""The check the session configures for items and for the final stage."""


def write_application(root: Path) -> list[str]:
    """Write the application below ``root``; return the paths written, sorted."""
    for relative, content in FILES.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return sorted(FILES)

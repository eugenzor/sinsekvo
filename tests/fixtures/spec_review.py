"""The specification review ``docs/spec-review.md``, read the way its check needs it.

The numbered sections of the specification come from its top-level Markdown
heading tokens, so headings inside fenced blocks (the example plan of 8.1, the
comments of shell examples) are never taken for sections. The review's tables
are read from table tokens: a section table has the header ``Section``, the
deviation table the header ``ID``. Each ``*_problems`` function returns what is
wrong, so a test can show that a check fails on an altered copy.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from markdown_it import MarkdownIt
from markdown_it.token import Token

REPOSITORY: Final = Path(__file__).parents[2]
SPECIFICATION: Final = REPOSITORY / "docs" / "sinsekvo-specification-v0.5.md"
REVIEW: Final = REPOSITORY / "docs" / "spec-review.md"
README: Final = REPOSITORY / "README.md"

STATUSES: Final = frozenset(
    {"implemented", "implemented with deviation", "informative", "not implemented by design"}
)
NOT_IMPLEMENTED: Final = "not implemented by design"
WITH_DEVIATION: Final = "implemented with deviation"
# The only sections that may stay unimplemented: the non-goals and the future extensions.
BY_DESIGN: Final = frozenset({"2.2", "18"})
SECTION_HEADER: Final = ("Section", "Title", "Status", "Implementation", "Deviations")
DEVIATION_HEADER: Final = (
    "ID",
    "Section",
    "Specification",
    "Sinsekvo",
    "Reason",
    "Decided in",
    "User-visible",
)
KNOWN_LIMITATIONS: Final = "Known limitations"
NONE: Final = "—"

_MARKDOWN: Final = MarkdownIt("commonmark").enable("table")
_NUMBERED: Final = re.compile(r"(\d+(?:\.\d+)*)\.?\s+(.+)")
_DEVIATION_ID: Final = re.compile(r"DEV-\d{2}")


@dataclass(frozen=True)
class SectionRow:
    number: str
    title: str
    status: str
    implementation: str
    deviations: tuple[str, ...]
    heading: str


@dataclass(frozen=True)
class Deviation:
    id: str
    section: str
    specification: str
    behavior: str
    reason: str
    decided_in: str
    user_visible: str


@dataclass(frozen=True)
class Review:
    rows: tuple[SectionRow, ...]
    deviations: tuple[Deviation, ...]


def specification_sections(text: str) -> list[tuple[str, str]]:
    """The number and title of every numbered top-level heading, in document order."""
    tokens = _MARKDOWN.parse(text)
    sections = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.level != 0:
            continue
        match = _NUMBERED.fullmatch(tokens[index + 1].content.strip())
        if match is not None:
            sections.append((match.group(1), match.group(2).strip()))
    return sections


def _cells(tokens: Sequence[Token], start: int) -> tuple[list[str], int]:
    """The inline contents of one table row starting at ``start``, and the index after it."""
    cells = []
    index = start + 1
    while tokens[index].type != "tr_close":
        if tokens[index].type == "inline":
            cells.append(tokens[index].content.strip())
        index += 1
    return cells, index + 1


def _tables(text: str) -> Iterator[tuple[str, list[list[str]]]]:
    """Each table with the text of the H2 it stands under; the first row is the header."""
    tokens = _MARKDOWN.parse(text)
    heading = ""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open" and token.tag == "h2":
            heading = tokens[index + 1].content.strip()
        if token.type == "table_open":
            rows: list[list[str]] = []
            while tokens[index].type != "table_close":
                if tokens[index].type == "tr_open":
                    cells, index = _cells(tokens, index)
                    rows.append(cells)
                    continue
                index += 1
            yield heading, rows
        index += 1


def _ids(cell: str) -> tuple[str, ...]:
    return () if cell == NONE else tuple(part.strip() for part in cell.split(","))


def parse_review(text: str) -> Review:
    rows: list[SectionRow] = []
    deviations: list[Deviation] = []
    for heading, table in _tables(text):
        header, *body = table
        if tuple(header) == SECTION_HEADER:
            for cells in body:
                number, title, status, implementation, ids = cells
                rows.append(SectionRow(number, title, status, implementation, _ids(ids), heading))
        elif tuple(header) == DEVIATION_HEADER:
            deviations.extend(Deviation(*cells) for cells in body)
    return Review(tuple(rows), tuple(deviations))


def review_problems(specification: str, review_text: str) -> list[str]:
    """Everything that keeps the review from covering the specification."""
    sections = specification_sections(specification)
    titles = dict(sections)
    review = parse_review(review_text)
    problems: list[str] = []
    numbers = [row.number for row in review.rows]
    for number, _ in sections:
        if number not in numbers:
            problems.append(f"section {number} has no row")
    seen: set[str] = set()
    for row in review.rows:
        label = f"row {row.number}"
        if row.number not in titles:
            problems.append(f"{label} names no section of the specification")
            continue
        if row.number in seen:
            problems.append(f"{label} appears more than once")
        seen.add(row.number)
        if row.title != titles[row.number]:
            problems.append(f"{label}: title {row.title!r} differs from {titles[row.number]!r}")
        top = row.number.split(".")[0]
        if not row.heading.startswith(f"{top}. "):
            problems.append(f"{label} stands under the heading {row.heading!r}")
        if row.status not in STATUSES:
            problems.append(f"{label}: unknown status {row.status!r}")
        if (row.status == NOT_IMPLEMENTED) != (row.number in BY_DESIGN):
            problems.append(f"{label}: {NOT_IMPLEMENTED!r} is only for sections 2.2 and 18")
        if not row.implementation:
            problems.append(f"{label} says nothing about its implementation")
        # A non-goal or a future extension that exists after all is a deviation of a row
        # that stays `not implemented by design` for the rest of its section.
        if row.number not in BY_DESIGN and (row.status == WITH_DEVIATION) != bool(row.deviations):
            problems.append(f"{label}: {WITH_DEVIATION!r} exactly when deviations are named")
    problems += _deviation_problems(review)
    return problems


def _deviation_problems(review: Review) -> list[str]:
    problems: list[str] = []
    known = [deviation.id for deviation in review.deviations]
    referenced = {(row.number, ident) for row in review.rows for ident in row.deviations}
    for row in review.rows:
        for ident in row.deviations:
            if ident not in known:
                problems.append(f"row {row.number} names the unknown deviation {ident}")
    for deviation in review.deviations:
        label = f"deviation {deviation.id}"
        if _DEVIATION_ID.fullmatch(deviation.id) is None or known.count(deviation.id) > 1:
            problems.append(f"{label}: the ID is malformed or repeated")
        fields = (
            deviation.specification,
            deviation.behavior,
            deviation.reason,
            deviation.decided_in,
        )
        if not all(fields):
            problems.append(f"{label} lacks its wording, behavior, reason or origin")
        if deviation.user_visible not in ("yes", "no"):
            problems.append(f"{label}: user-visible must be yes or no")
        if not any(ident == deviation.id for _, ident in referenced):
            problems.append(f"{label} is referenced by no row")
        elif (deviation.section, deviation.id) not in referenced:
            problems.append(f"{label} is not referenced by the row of section {deviation.section}")
    return problems


def section_text(text: str, title: str) -> str | None:
    """The source lines of the H2 section ``title``, up to the next H2, or ``None``."""
    lines = text.splitlines()
    tokens = _MARKDOWN.parse(text)
    starts = [
        (token.map[0], tokens[index + 1].content.strip())
        for index, token in enumerate(tokens)
        if token.type == "heading_open" and token.tag == "h2" and token.map is not None
    ]
    for position, (start, heading) in enumerate(starts):
        if heading == title:
            end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
            return "\n".join(lines[start:end])
    return None


def limitation_problems(review_text: str, readme: str) -> list[str]:
    """User-visible deviations that the README's known limitations do not name."""
    section = section_text(readme, KNOWN_LIMITATIONS)
    if section is None:
        return [f"README.md has no section {KNOWN_LIMITATIONS!r}"]
    return [
        f"{deviation.id} is user-visible but not among the known limitations of README.md"
        for deviation in parse_review(review_text).deviations
        if deviation.user_visible == "yes" and re.search(rf"\b{deviation.id}\b", section) is None
    ]

"""Top-level Markdown blocks of a plan document.

This is the only module that imports markdown-it-py. It reads the token
attributes ``type``, ``tag``, ``level``, ``map``, ``content``, ``info`` and
``markup`` and nothing else; no renderer and no plugin is used, so task
lists, tables and front matter are not interpreted. All lines are zero-based.
"""

from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.token import Token

_MARKDOWN = MarkdownIt("commonmark")

_OPEN_SUFFIX = "_open"
_CLOSE_SUFFIX = "_close"


@dataclass(frozen=True)
class Heading:
    """An ATX or setext heading outside any container."""

    level: int
    text: str
    line: int
    end_line: int


@dataclass(frozen=True)
class ListEntry:
    """One entry of a top-level bullet list.

    ``line`` holds the bullet marker. The entry is *simple* when it consists
    of exactly one paragraph on that one line; ``text`` is then the raw text
    of the paragraph. Otherwise ``text`` joins the raw text of everything
    inline inside the entry with newlines.
    """

    line: int
    text: str
    simple: bool


@dataclass(frozen=True)
class BulletList:
    """A bullet list outside any container. A new marker character starts a new list."""

    line: int
    end_line: int
    entries: tuple[ListEntry, ...]


@dataclass(frozen=True)
class Fence:
    """A fenced code block outside any container; the line range covers its delimiters."""

    line: int
    end_line: int
    markup: str
    info: str


@dataclass(frozen=True)
class Other:
    """Any other block: paragraph, ordered list, block quote, code, HTML, thematic break."""

    line: int
    end_line: int


Block = Heading | BulletList | Fence | Other


def _span(token: Token) -> tuple[int, int]:
    if token.map is None:
        raise ValueError(f"Markdown token {token.type!r} carries no line range")
    return token.map[0], token.map[1]


def _closing_index(tokens: list[Token], start: int) -> int:
    """Index of the token that closes the container opened at ``start``."""
    opening = tokens[start]
    closing_type = opening.type.removesuffix(_OPEN_SUFFIX) + _CLOSE_SUFFIX
    for index in range(start + 1, len(tokens)):
        token = tokens[index]
        if token.level == opening.level and token.type == closing_type:
            return index
    raise ValueError(f"Markdown token {opening.type!r} is never closed")


def _entry(tokens: list[Token], start: int, end: int) -> ListEntry:
    line, _ = _span(tokens[start])
    inner = tokens[start + 1 : end]
    if (
        len(inner) == 3
        and inner[0].type == "paragraph_open"
        and inner[1].type == "inline"
        and _span(inner[0]) == (line, line + 1)
    ):
        return ListEntry(line, inner[1].content, simple=True)
    text = "\n".join(token.content for token in inner if token.type == "inline")
    return ListEntry(line, text, simple=False)


def _bullet_list(tokens: list[Token], start: int, end: int) -> BulletList:
    line, end_line = _span(tokens[start])
    entries: list[ListEntry] = []
    index = start + 1
    while index < end:
        closing = _closing_index(tokens, index)
        entries.append(_entry(tokens, index, closing))
        index = closing + 1
    return BulletList(line, end_line, tuple(entries))


def top_level_blocks(text: str) -> tuple[Block, ...]:
    """Convert Markdown text into the blocks that stand outside every container.

    Headings and lists nested in a list item or a block quote, and all text
    inside a fence, are content of their block and never appear here.
    """
    tokens = _MARKDOWN.parse(text)
    blocks: list[Block] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        line, end_line = _span(token)
        if token.type == "fence":
            blocks.append(Fence(line, end_line, token.markup, token.info))
            index += 1
        elif token.type == "heading_open":
            closing = _closing_index(tokens, index)
            blocks.append(Heading(int(token.tag[1:]), tokens[index + 1].content, line, end_line))
            index = closing + 1
        elif token.type == "bullet_list_open":
            closing = _closing_index(tokens, index)
            blocks.append(_bullet_list(tokens, index, closing))
            index = closing + 1
        elif token.type.endswith(_OPEN_SUFFIX):
            blocks.append(Other(line, end_line))
            index = _closing_index(tokens, index) + 1
        else:
            blocks.append(Other(line, end_line))
            index += 1
    return tuple(blocks)

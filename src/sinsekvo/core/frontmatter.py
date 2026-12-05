"""YAML front matter at the start of a Markdown file."""

from dataclasses import dataclass
from typing import Any

import yaml

DELIMITER = "---"


@dataclass(frozen=True)
class FrontMatter:
    """The parsed front matter of a document and the text that follows it."""

    data: Any
    body: str


def split_front_matter(text: str) -> FrontMatter | None:
    """Split ``text`` into its front matter and body; ``None`` without valid front matter.

    The front matter starts on the first line with ``---`` and ends at the
    next line that is ``---``; its content must parse as YAML.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != DELIMITER:
        return None
    end = next(
        (index for index, line in enumerate(lines[1:], 1) if line.strip() == DELIMITER),
        None,
    )
    if end is None:
        return None
    try:
        data = yaml.safe_load("".join(lines[1:end]))
    except yaml.YAMLError:
        return None
    return FrontMatter(data=data, body="".join(lines[end + 1 :]))

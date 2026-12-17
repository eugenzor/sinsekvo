"""The plan grammar: top-level blocks to a raw outline with line numbers.

The document is first cut into containers at its headings (sections, items,
item subsections) and each container is then checked on its own, so a problem
in one item never hides a problem in another. Where the grammar is silent the
parser rejects instead of guessing. Lines in the outline and in diagnostics
are one-based.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sinsekvo.core.identifiers import validate_item_id
from sinsekvo.errors import InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.blocks import Block, BulletList, Fence, Heading, ListEntry, top_level_blocks
from sinsekvo.plans.diagnostics import DiagnosticCollector
from sinsekvo.plans.source import SourceText

GOAL = "Goal"
CRITERIA = "Acceptance criteria"
ITEMS = "Items"
PROMPT = "Prompt"
STAGES = "Stages"
PLAN_ID = "Plan ID"
SCHEMA_VERSION = "Schema version"
REVISION = "Revision"
CHANGE_ID = "Change ID"
DEPENDS_ON = "Depends on"
NO_DEPENDENCIES = "none"

_SECTIONS = (GOAL, CRITERIA, ITEMS)
# ``Stages`` is written by the command line when an item completes; see ``_stages_range``.
_SUBSECTIONS = (CRITERIA, PROMPT, STAGES)
_REQUIRED_SUBSECTIONS = (CRITERIA, PROMPT)
_METADATA_LABELS = (PLAN_ID, SCHEMA_VERSION, REVISION)
_FIELD_LABELS = (CHANGE_ID, DEPENDS_ON)

_TITLE_LEVEL = 1
_SECTION_LEVEL = 2
_ITEM_LEVEL = 3
_SUBSECTION_LEVEL = 4

_HEADING_SEPARATOR = " \N{EM DASH} "
_BLANKS = " \t"
_UNCHECKED_TEXT = "[ ] Complete"
_CHECKED_TEXT = "[x] Complete"
_UNCHECKED_LINE = b"- [ ] Complete"
_CHECKED_LINE = b"- [x] Complete"
_MARKER_COLUMN = 3
_PREAMBLE_ONLY_METADATA = f"only the metadata list may stand between the title and `## {GOAL}`"
_NOTHING_BEFORE_FIRST_ITEM = f"nothing may stand between `## {ITEMS}` and the first item heading"
_HEADER_ONLY_FIELDS = (
    "only the list with the completion line and the fields `Change ID`, `Depends on` may "
    f"stand between an item heading and `#### {CRITERIA}`"
)
_PROMPT_ONLY_FENCE = (
    f"`#### {PROMPT}` may hold only its one fenced block; if the prompt was meant to contain "
    "a line of backticks, rephrase it"
)
_FENCE_MARKUP = "```"
_FENCE_INFO = "text"
_OPENING_LINE = b"```text"
_CLOSING_LINE = b"```"


@dataclass(frozen=True)
class Located:
    """A value as written in the plan and the line it stands on."""

    value: str
    line: int


@dataclass(frozen=True)
class Dependencies:
    """A ``Depends on`` entry; ``item_ids`` is ``None`` when the value is malformed."""

    item_ids: tuple[str, ...] | None
    line: int


@dataclass(frozen=True)
class ItemOutline:
    """One item as read; members are ``None`` where the plan does not state them validly."""

    line: int
    item_id: str | None
    title: str | None
    has_completion_candidate: bool
    checked: bool | None
    marker_offset: int | None
    change_id: Located | None
    depends_on: Dependencies | None
    criteria: tuple[str, ...]
    prompt: str | None
    # The byte range of the item's ``Stages`` section, start inclusive, end exclusive.
    stages_range: tuple[int, int] | None = None
    # The offset after the line ending of the item's last non-blank line.
    end_offset: int | None = None


@dataclass(frozen=True)
class Outline:
    """A plan document as read, before the identity and dependency rules are applied."""

    title: str | None
    plan_id: Located | None
    schema_version: Located | None
    revision: Located | None
    goal: str | None
    criteria: tuple[str, ...]
    items: tuple[ItemOutline, ...]

    @property
    def lacks_completion_markers(self) -> bool:
        """Whether this is a plan written before items carried completion lines."""
        return bool(self.items) and not any(item.has_completion_candidate for item in self.items)


@dataclass(frozen=True)
class _Part:
    """A container opened by a heading: the blocks and lines up to the next such heading."""

    heading: Heading
    blocks: tuple[Block, ...]
    end_line: int

    @property
    def name(self) -> str:
        return self.heading.text.strip(_BLANKS)

    @property
    def line(self) -> int:
        return self.heading.line + 1

    @property
    def body_line(self) -> int:
        """The zero-based line on which the content below the heading begins."""
        return self.heading.end_line


@dataclass(frozen=True)
class _PartCodes:
    """The diagnostic codes of one level of named containers."""

    unknown: str
    duplicate: str
    order: str
    noun: str


_SECTION_CODES = _PartCodes(
    codes.SECTION_UNKNOWN, codes.SECTION_DUPLICATE, codes.SECTION_ORDER, "section"
)
_SUBSECTION_CODES = _PartCodes(
    codes.ITEM_SECTION_UNKNOWN,
    codes.ITEM_SECTION_DUPLICATE,
    codes.ITEM_SECTION_ORDER,
    "item section",
)


def _quoted(names: Sequence[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


def _split(
    blocks: Sequence[Block], level: int, end_line: int
) -> tuple[tuple[Block, ...], int, tuple[_Part, ...]]:
    """Cut ``blocks`` at the headings of ``level``.

    Returns the blocks before the first such heading, the line on which that
    lead ends, and the parts. ``end_line`` is where the cut container ends.
    """
    lead: list[Block] = []
    opened: list[tuple[Heading, list[Block]]] = []
    for block in blocks:
        if isinstance(block, Heading) and block.level == level:
            opened.append((block, []))
        elif opened:
            opened[-1][1].append(block)
        else:
            lead.append(block)
    if not opened:
        return tuple(lead), end_line, ()
    ends = [heading.line for heading, _ in opened[1:]] + [end_line]
    parts = tuple(
        _Part(heading, tuple(body), end) for (heading, body), end in zip(opened, ends, strict=True)
    )
    return tuple(lead), parts[0].heading.line, parts


def _labeled(entry: ListEntry) -> tuple[str, str] | None:
    """Split a ``label: value`` entry at its first colon, or ``None`` if it is not one."""
    if not entry.simple or ":" not in entry.text:
        return None
    label, _, value = entry.text.partition(":")
    return label.strip(_BLANKS), value.strip(_BLANKS)


def _is_item_id(value: str) -> bool:
    try:
        validate_item_id(value)
    except InvalidInputError:
        return False
    return True


def _dependencies(value: str) -> tuple[str, ...] | None:
    if value == NO_DEPENDENCIES:
        return ()
    parts = tuple(part.strip(_BLANKS) for part in value.split(","))
    if any(part == NO_DEPENDENCIES or not _is_item_id(part) for part in parts):
        return None
    return parts


def _criteria(blocks: Sequence[Block]) -> tuple[str, ...]:
    return tuple(
        entry.text
        for block in blocks
        if isinstance(block, BulletList)
        for entry in block.entries
        if entry.text.strip()
    )


def _is_stray_heading(block: Block) -> bool:
    """Whether ``block`` is an item or subsection heading, which a plain section cannot hold."""
    return isinstance(block, Heading) and block.level in (_ITEM_LEVEL, _SUBSECTION_LEVEL)


def _item_name(item_id: str | None, line: int) -> str:
    return f"item `{item_id}`" if item_id is not None else f"the item on line {line}"


def _is_closing_delimiter(line: bytes, markup: str) -> bool:
    stripped = line.strip(_BLANKS.encode())
    return len(stripped) >= len(markup) and stripped == markup[:1].encode() * len(stripped)


class _OutlineParser:
    """One pass over the blocks of one plan document."""

    def __init__(self, source: SourceText, collector: DiagnosticCollector) -> None:
        self._source = source
        self._collector = collector
        self._covered: list[bool] = []

    def parse(self) -> Outline:
        blocks = top_level_blocks(self._source.text)
        line_count = self._source.line_count
        self._covered = [False] * line_count
        for block in blocks:
            self._covered[block.line : block.end_line] = [True] * (block.end_line - block.line)
        title: str | None = None
        title_line = 1
        preamble_line = 0
        if blocks and isinstance(blocks[0], Heading) and blocks[0].level == _TITLE_LEVEL:
            title = blocks[0].text
            title_line = blocks[0].line + 1
            preamble_line = blocks[0].end_line
            self._report_untokenized(
                0,
                blocks[0].line,
                codes.CONTENT_UNEXPECTED,
                "nothing may stand before the plan title",
            )
            blocks = blocks[1:]
            if not title.strip():
                self._collector.error(codes.TITLE_EMPTY, "the plan title is empty", title_line)
        else:
            self._collector.error(
                codes.TITLE_MISSING,
                "the document must begin with a level-1 heading that holds the plan title",
                title_line,
            )
        preamble, preamble_end, sections = _split(
            self._without_extra_titles(blocks), _SECTION_LEVEL, line_count
        )
        self._report_untokenized(
            preamble_line, preamble_end, codes.CONTENT_UNEXPECTED, _PREAMBLE_ONLY_METADATA
        )
        metadata = self._metadata(preamble, title_line)
        known = self._arrange(sections, _SECTIONS, _SECTION_CODES)
        for part in sections:
            if part.name != ITEMS:
                self._without_stray_headings(part.blocks, (_ITEM_LEVEL, _SUBSECTION_LEVEL))
        for name in _SECTIONS:
            if name not in known:
                self._collector.error(
                    codes.SECTION_MISSING, f"the section `## {name}` is missing", title_line
                )
        goal = self._goal(known[GOAL]) if GOAL in known else None
        criteria = (
            self._section_criteria(known[CRITERIA], codes.CRITERIA_EMPTY, "the plan's")
            if CRITERIA in known
            else ()
        )
        items = self._items(known[ITEMS]) if ITEMS in known else ()
        return Outline(
            title=title,
            plan_id=metadata.get(PLAN_ID),
            schema_version=metadata.get(SCHEMA_VERSION),
            revision=metadata.get(REVISION),
            goal=goal,
            criteria=criteria,
            items=items,
        )

    def _report_untokenized(self, start: int, end: int, code: str, message: str) -> None:
        """Report text between two lines that belongs to no Markdown block.

        A link reference definition yields no token, so it would otherwise be
        invisible where the grammar permits no content. Each run of such
        lines is reported once, at its first line.
        """
        in_run = False
        for line in range(start, end):
            untokenized = not self._covered[line] and bool(
                self._source.line_bytes(line).strip(_BLANKS.encode())
            )
            if untokenized and not in_run:
                self._collector.error(
                    code, f"{message} (a link reference definition is content too)", line + 1
                )
            in_run = untokenized

    def _without_extra_titles(self, blocks: Sequence[Block]) -> tuple[Block, ...]:
        kept: list[Block] = []
        for block in blocks:
            if isinstance(block, Heading) and block.level == _TITLE_LEVEL:
                self._collector.error(
                    codes.TITLE_DUPLICATE,
                    "a plan has exactly one level-1 heading, its title on the first line",
                    block.line + 1,
                )
            else:
                kept.append(block)
        return tuple(kept)

    def _without_stray_headings(
        self, blocks: Sequence[Block], levels: tuple[int, ...]
    ) -> tuple[Block, ...]:
        """Report headings that can open nothing here and return the remaining content."""
        kept: list[Block] = []
        for block in blocks:
            if isinstance(block, Heading) and block.level in levels:
                self._collector.error(
                    codes.HEADING_UNEXPECTED,
                    f"a level-{block.level} heading is not permitted here: items start with a "
                    f"level-{_ITEM_LEVEL} heading inside `## {ITEMS}` and item sections with a "
                    f"level-{_SUBSECTION_LEVEL} heading inside an item",
                    block.line + 1,
                )
            else:
                kept.append(block)
        return tuple(kept)

    def _arrange(
        self, parts: Sequence[_Part], order: tuple[str, ...], part_codes: _PartCodes
    ) -> dict[str, _Part]:
        """Map each expected name to its first part; report unknown, repeated and misplaced ones."""
        first: dict[str, _Part] = {}
        for part in parts:
            if part.name not in order:
                self._collector.error(
                    part_codes.unknown,
                    f"unknown {part_codes.noun} `{part.name}`; expected {_quoted(order)}",
                    part.line,
                )
            elif part.name in first:
                self._collector.error(
                    part_codes.duplicate,
                    f"{part_codes.noun} `{part.name}` appears again; "
                    f"it first appears on line {first[part.name].line}",
                    part.line,
                )
            else:
                first[part.name] = part
        seen = tuple(first)
        for position, name in enumerate(seen):
            misplaced = [
                later for later in seen[position + 1 :] if order.index(later) < order.index(name)
            ]
            if misplaced:
                self._collector.error(
                    part_codes.order,
                    f"{part_codes.noun} `{name}` stands before {_quoted(misplaced)}; "
                    f"the required order is {_quoted(order)}",
                    first[name].line,
                )
        return first

    def _metadata(self, preamble: Sequence[Block], title_line: int) -> dict[str, Located]:
        content = self._without_stray_headings(preamble, (_ITEM_LEVEL, _SUBSECTION_LEVEL))
        metadata_list: BulletList | None = None
        for block in content:
            if isinstance(block, BulletList) and metadata_list is None:
                metadata_list = block
            else:
                self._collector.error(
                    codes.CONTENT_UNEXPECTED, _PREAMBLE_ONLY_METADATA, block.line + 1
                )
        found: dict[str, Located] = {}
        for entry in metadata_list.entries if metadata_list is not None else ():
            line = entry.line + 1
            labeled = _labeled(entry)
            if labeled is None or labeled[0] not in _METADATA_LABELS:
                self._collector.error(
                    codes.METADATA_UNKNOWN,
                    "a metadata entry is one line of the form `<label>: <value>` with the label "
                    f"{_quoted(_METADATA_LABELS)}",
                    line,
                )
            elif labeled[0] in found:
                self._collector.error(
                    codes.METADATA_DUPLICATE,
                    f"metadata entry `{labeled[0]}` appears again; "
                    f"it first appears on line {found[labeled[0]].line}",
                    line,
                )
            else:
                found[labeled[0]] = Located(labeled[1], line)
        for label in _METADATA_LABELS:
            if label not in found:
                self._collector.error(
                    codes.METADATA_MISSING,
                    f"the metadata entry `- {label}: <value>` is missing below the title",
                    title_line,
                )
        return found

    def _goal(self, section: _Part) -> str | None:
        """The verbatim source of the section without its leading and trailing blank lines."""
        source = self._source
        if not any(not _is_stray_heading(block) for block in section.blocks):
            self._collector.error(codes.GOAL_EMPTY, f"`## {GOAL}` has no content", section.line)
            return None
        first = section.body_line
        last = section.end_line - 1
        while first < last and source.line_is_blank(first):
            first += 1
        while last > first and source.line_is_blank(last):
            last -= 1
        goal = source.data[source.line_start(first) : source.line_end(last)].decode("utf-8")
        if not goal.strip():
            self._collector.error(
                codes.GOAL_EMPTY, f"`## {GOAL}` holds only whitespace", section.line
            )
            return None
        return goal

    def _section_criteria(self, section: _Part, code: str, owner: str) -> tuple[str, ...]:
        criteria = _criteria(section.blocks)
        if not criteria:
            self._collector.error(
                code,
                f"{owner} `{CRITERIA}` section needs at least one bullet list entry with text",
                section.line,
            )
        return criteria

    def _items(self, section: _Part) -> tuple[ItemOutline, ...]:
        lead, lead_end, parts = _split(section.blocks, _ITEM_LEVEL, section.end_line)
        for block in self._without_stray_headings(lead, (_SUBSECTION_LEVEL,)):
            self._collector.error(
                codes.CONTENT_UNEXPECTED, _NOTHING_BEFORE_FIRST_ITEM, block.line + 1
            )
        self._report_untokenized(
            section.body_line, lead_end, codes.CONTENT_UNEXPECTED, _NOTHING_BEFORE_FIRST_ITEM
        )
        if not parts:
            self._collector.error(
                codes.ITEMS_EMPTY,
                f"`## {ITEMS}` holds no item; an item starts with `### <item-id> — <title>`",
                section.line,
            )
        items = tuple(self._item(part) for part in parts)
        if items and not any(item.has_completion_candidate for item in items):
            self._collector.error(
                codes.LEGACY_NO_COMPLETION_MARKERS,
                "no item has a completion line: this is a legacy Markdown plan without "
                "completion checkboxes. Explicit migration and review are required: add "
                "`- [ ] Complete` directly below every item heading, review the plan and "
                "approve it again. Sinsekvo does not convert it",
                section.line,
            )
            return items
        for item in items:
            if not item.has_completion_candidate:
                self._collector.error(
                    codes.ITEM_COMPLETION_MISSING,
                    f"{_item_name(item.item_id, item.line)} has no completion line; add "
                    "`- [ ] Complete` directly below the item heading",
                    item.line,
                )
        return items

    def _item(self, part: _Part) -> ItemOutline:
        item_id, title = self._item_heading(part)
        header, header_end, subsections = _split(part.blocks, _SUBSECTION_LEVEL, part.end_line)
        self._report_untokenized(
            part.body_line, header_end, codes.CONTENT_UNEXPECTED, _HEADER_ONLY_FIELDS
        )
        name = _item_name(item_id, part.line)

        candidates = 0
        checked: bool | None = None
        marker_offset: int | None = None
        fields: dict[str, Located] = {}
        for block in header:
            if not isinstance(block, BulletList):
                self._collector.error(codes.CONTENT_UNEXPECTED, _HEADER_ONLY_FIELDS, block.line + 1)
                continue
            for position, entry in enumerate(block.entries):
                line = entry.line + 1
                if entry.text.startswith("["):
                    candidates += 1
                    if candidates > 1:
                        self._collector.error(
                            codes.ITEM_COMPLETION_DUPLICATE,
                            f"{name} has more than one completion line",
                            line,
                        )
                        continue
                    marker = self._completion_marker(entry)
                    if marker is None:
                        self._collector.error(
                            codes.ITEM_COMPLETION_UNSUPPORTED,
                            "unsupported completion marker; the line must be exactly "
                            "`- [ ] Complete` or `- [x] Complete`, unindented and without "
                            "trailing whitespace",
                            line,
                        )
                        continue
                    checked, marker_offset = marker
                    if block is not header[0] or position != 0:
                        self._collector.error(
                            codes.ITEM_COMPLETION_POSITION,
                            "the completion line must be the first entry directly below "
                            "the item heading",
                            line,
                        )
                    continue
                labeled = _labeled(entry)
                if labeled is None or labeled[0] not in _FIELD_LABELS:
                    self._collector.error(
                        codes.ITEM_FIELD_UNKNOWN,
                        "an item field is one line of the form `<label>: <value>` with the "
                        f"label {_quoted(_FIELD_LABELS)}",
                        line,
                    )
                elif labeled[0] in fields:
                    self._collector.error(
                        codes.ITEM_FIELD_DUPLICATE,
                        f"field `{labeled[0]}` appears again; "
                        f"it first appears on line {fields[labeled[0]].line}",
                        line,
                    )
                else:
                    fields[labeled[0]] = Located(labeled[1], line)
        for label in _FIELD_LABELS:
            if label not in fields:
                self._collector.error(
                    codes.ITEM_FIELD_MISSING,
                    f"{name} has no `- {label}: <value>` entry",
                    part.line,
                )

        known = self._arrange(subsections, _SUBSECTIONS, _SUBSECTION_CODES)
        stages_range = None
        if STAGES in known:
            stages_range = self._stages_range(known[STAGES])
            if checked is False:
                self._collector.error(
                    codes.ITEM_STAGES_UNCHECKED,
                    f"{name} holds a `#### {STAGES}` section but its box is not checked; "
                    "Sinsekvo writes that section when the item completes",
                    known[STAGES].line,
                )
        for subsection in _REQUIRED_SUBSECTIONS:
            if subsection not in known:
                self._collector.error(
                    codes.ITEM_SECTION_MISSING,
                    f"{name} has no `#### {subsection}` section",
                    part.line,
                )
        return ItemOutline(
            line=part.line,
            item_id=item_id,
            title=title,
            has_completion_candidate=candidates > 0,
            checked=checked,
            marker_offset=marker_offset,
            change_id=fields.get(CHANGE_ID),
            depends_on=self._depends_on(fields.get(DEPENDS_ON)),
            criteria=(
                self._section_criteria(known[CRITERIA], codes.ITEM_CRITERIA_EMPTY, "an item's")
                if CRITERIA in known
                else ()
            ),
            prompt=self._prompt(known[PROMPT]) if PROMPT in known else None,
            stages_range=stages_range,
            end_offset=self._end_offset(part),
        )

    def _end_offset(self, part: _Part) -> int:
        """The offset just after the line ending of the last non-blank line of ``part``."""
        source = self._source
        last = part.end_line - 1
        while last > part.heading.line and source.line_is_blank(last):
            last -= 1
        return source.line_start(last + 1)

    def _stages_range(self, section: _Part) -> tuple[int, int]:
        """The bytes of a ``Stages`` section; its content is located, never interpreted.

        The range starts at the empty line directly above the heading, when there
        is one, otherwise at the heading line, and ends after the line ending of
        the section's last non-blank line.
        """
        source = self._source
        heading = section.heading.line
        first = heading - 1 if heading > 0 and source.line_is_blank(heading - 1) else heading
        last = section.end_line - 1
        while last > heading and source.line_is_blank(last):
            last -= 1
        return source.line_start(first), source.line_start(last + 1)

    def _item_heading(self, part: _Part) -> tuple[str | None, str | None]:
        item_id, separator, title = part.heading.text.partition(_HEADING_SEPARATOR)
        if not separator or not item_id.strip() or not title.strip():
            self._collector.error(
                codes.ITEM_HEADING_FORMAT,
                "an item heading has the form `### <item-id> — <title>`: the item identifier, "
                "a space, an em dash (U+2014), a space and the title",
                part.line,
            )
            return None, None
        return item_id, title

    def _completion_marker(self, entry: ListEntry) -> tuple[bool, int] | None:
        """The checkbox state and marker byte offset, if the entry is an exact completion line.

        The token decides which line is a candidate; comparing that one source
        line with the two accepted forms guarantees the marker stands at a
        fixed column.
        """
        if not entry.simple or entry.text not in (_UNCHECKED_TEXT, _CHECKED_TEXT):
            return None
        line = self._source.line_bytes(entry.line)
        if line not in (_UNCHECKED_LINE, _CHECKED_LINE):
            return None
        return line == _CHECKED_LINE, self._source.line_start(entry.line) + _MARKER_COLUMN

    def _depends_on(self, field: Located | None) -> Dependencies | None:
        if field is None:
            return None
        item_ids = _dependencies(field.value)
        if item_ids is None:
            self._collector.error(
                codes.DEPENDENCY_FORMAT,
                f"`{DEPENDS_ON}` is `{NO_DEPENDENCIES}` or a comma-separated list of item "
                "identifiers",
                field.line,
            )
        return Dependencies(item_ids, field.line)

    def _prompt(self, section: _Part) -> str | None:
        fences: list[Fence] = []
        for block in section.blocks:
            if isinstance(block, Fence):
                fences.append(block)
            else:
                self._collector.error(
                    codes.PROMPT_EXTRA_CONTENT, _PROMPT_ONLY_FENCE, block.line + 1
                )
        self._report_untokenized(
            section.body_line, section.end_line, codes.PROMPT_EXTRA_CONTENT, _PROMPT_ONLY_FENCE
        )
        if not fences:
            self._collector.error(
                codes.PROMPT_MISSING,
                f"`#### {PROMPT}` has no fenced block; the prompt stands between a "
                "```text line and a ``` line",
                section.line,
            )
            return None
        for extra in fences[1:]:
            self._collector.error(
                codes.PROMPT_MULTIPLE,
                f"`#### {PROMPT}` holds more than one fenced block; if the prompt was meant "
                "to contain a line of backticks, rephrase it",
                extra.line + 1,
            )
        return self._prompt_text(fences[0])

    def _prompt_text(self, fence: Fence) -> str | None:
        source = self._source
        opening = fence.line + 1
        problems: list[str] = []
        if (
            fence.markup != _FENCE_MARKUP
            or fence.info != _FENCE_INFO
            or source.line_bytes(fence.line) != _OPENING_LINE
        ):
            problems.append("the opening line must be exactly ```text, unindented")
        last = fence.end_line - 1
        closed = last > fence.line and _is_closing_delimiter(source.line_bytes(last), fence.markup)
        if closed and source.line_bytes(last) != _CLOSING_LINE:
            problems.append("the closing line must be exactly ```, unindented")
        if problems:
            self._collector.error(
                codes.PROMPT_FENCE_FORMAT, "malformed prompt fence: " + "; ".join(problems), opening
            )
        if not closed:
            self._collector.error(
                codes.PROMPT_UNCLOSED,
                "the prompt fence is never closed; everything below it was read as prompt "
                "text, so any item that follows was not read",
                opening,
            )
            return None
        text = source.data[source.line_start(fence.line + 1) : source.line_start(last)].decode(
            "utf-8"
        )
        if not text.strip():
            self._collector.error(
                codes.PROMPT_EMPTY, "the prompt holds no text between its delimiter lines", opening
            )
            return None
        return None if problems else text


def parse_outline(source: SourceText, collector: DiagnosticCollector) -> Outline:
    """Read the outline of a plan document and report every violation of its grammar."""
    return _OutlineParser(source, collector).parse()

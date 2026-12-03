# plan-format Specification

## Purpose

Defines the grammar of the canonical Markdown plan document, `sinsekvo/plans/<plan-id>/plan.md`: its sections, its items, how prompts and completion markers are located in it, and which older plan formats are recognized as legacy.

## Requirements

### Requirement: Structure comes from Markdown blocks, never from fenced text
The plan structure SHALL be read from the top-level CommonMark blocks of the document. Text inside a fenced code block, and headings or lists nested inside a list item or a block quote, MUST be treated as content and MUST NOT be read as plan structure.

#### Scenario: Prompt containing headings, bullets and apparent metadata
- **WHEN** an item prompt contains the lines `## Items`, `### 009 — Fake item`, `- Change ID: sv-other-001-x`, `- Depends on: 999` and `- [ ] Complete`
- **THEN** the plan is valid, the item count is unchanged, and all of those lines are part of that item's prompt text

#### Scenario: Structural field duplicated outside the fence
- **WHEN** an item has two `- Change ID: ...` entries in its field list and the same text also appears inside its prompt
- **THEN** only the entries outside the fence are counted and the item is rejected with `plan.item.field_duplicate`

#### Scenario: Heading nested inside a list item
- **WHEN** a list item in the Goal section contains `# Another title`
- **THEN** it is content of the Goal and no duplicate title is reported

### Requirement: Text encoding and line endings
A plan document SHALL be UTF-8 text without a byte order mark and without NUL bytes. Lines MAY end with LF, CRLF or CR, also mixed within one file, and the file MAY end without a line ending.

#### Scenario: CRLF line endings
- **WHEN** a valid plan is saved with CRLF line endings
- **THEN** it validates with the same items, line numbers and item order as the LF version

#### Scenario: Invalid encoding
- **WHEN** the file is not valid UTF-8, starts with a byte order mark or contains a NUL byte
- **THEN** the plan is rejected with `plan.file.encoding` and no further diagnostics are derived from its content

### Requirement: Document outline
A plan document SHALL consist of, in this order: one level-1 title, one metadata list, and the level-2 sections `Goal`, `Acceptance criteria` and `Items`, each exactly once. No other level-1 or level-2 heading is permitted, and no content is permitted between the title, the metadata list and the `Goal` heading.

#### Scenario: Section 8.1 example
- **WHEN** the example plan of specification section 8.1 is parsed
- **THEN** it is valid with title `Organization-based permissions`, plan ID `organization-permissions`, revision 1 and the items `001` and `002` in that order

#### Scenario: Missing section
- **WHEN** the `Acceptance criteria` section is absent
- **THEN** the plan is rejected with `plan.section.missing` naming the section

#### Scenario: Duplicate section
- **WHEN** `## Goal` appears twice
- **THEN** the plan is rejected with `plan.section.duplicate` at the line of the second heading

#### Scenario: Unknown section
- **WHEN** the document contains `## Notes`
- **THEN** the plan is rejected with `plan.section.unknown` at the line of that heading

#### Scenario: Sections out of order
- **WHEN** `## Items` precedes `## Acceptance criteria`
- **THEN** the plan is rejected with `plan.section.order`

#### Scenario: Missing or repeated title
- **WHEN** the document does not begin with a level-1 heading, or contains a second one
- **THEN** the plan is rejected with `plan.title.missing` or `plan.title.duplicate` respectively

#### Scenario: Content between title and metadata
- **WHEN** a paragraph stands between the title and the metadata list
- **THEN** the plan is rejected with `plan.content.unexpected` at the line of that paragraph

#### Scenario: Link reference definition where no content is permitted
- **WHEN** a link reference definition such as `[ref]: https://example.invalid` stands before the title, between the title and the `Goal` heading, between `## Items` and the first item, or in an item's field area
- **THEN** the plan is rejected with `plan.content.unexpected` at the line of that definition, although Markdown produces no block for it

### Requirement: Metadata entries
The metadata list SHALL contain exactly the entries `Plan ID: <value>`, `Schema version: <value>` and `Revision: <value>`, each once, each a single line of text. The label is the text before the first colon and is matched exactly.

#### Scenario: Missing entry
- **WHEN** the metadata list has no `Revision` entry
- **THEN** the plan is rejected with `plan.metadata.missing` naming `Revision`

#### Scenario: Duplicate entry
- **WHEN** `Plan ID` appears twice
- **THEN** the plan is rejected with `plan.metadata.duplicate` at the line of the second entry

#### Scenario: Unknown entry
- **WHEN** the metadata list contains `Owner: someone` or an entry without a colon
- **THEN** the plan is rejected with `plan.metadata.unknown` at the line of that entry

### Requirement: Goal and acceptance criteria content
The `Goal` section SHALL contain at least one block of content. Every `Acceptance criteria` section, of the plan and of each item, SHALL contain at least one bullet list entry with text. Blank lines and ordinary Markdown prose are permitted in these sections; headings of level 1 to 4 are not.

#### Scenario: Prose and several lists
- **WHEN** an acceptance criteria section holds an introductory paragraph followed by two bullet lists
- **THEN** it is accepted and every top-level bullet entry is one criterion, in document order

#### Scenario: Empty goal
- **WHEN** the `Goal` heading is directly followed by the next heading
- **THEN** the plan is rejected with `plan.goal.empty`

#### Scenario: Whitespace-only goal
- **WHEN** the `Goal` section holds only characters that are whitespace, such as a form feed or a no-break space that Markdown reads as a paragraph
- **THEN** the plan is rejected with `plan.goal.empty`

#### Scenario: Link reference definition in prose sections
- **WHEN** a link reference definition stands in the `Goal` section or in an `Acceptance criteria` section
- **THEN** it is accepted as prose

#### Scenario: Empty plan criteria
- **WHEN** the plan-level `Acceptance criteria` section holds only a paragraph
- **THEN** the plan is rejected with `plan.criteria.empty`

#### Scenario: Empty item criteria
- **WHEN** an item's `Acceptance criteria` section holds no bullet entry with text
- **THEN** the plan is rejected with `plan.item.criteria_empty` at the line of that section heading

#### Scenario: Checkbox-like criterion
- **WHEN** an item criterion reads `- [ ] Complete`
- **THEN** it is a criterion with that text and is not a completion marker

### Requirement: Item headings
The `Items` section SHALL contain at least one item and nothing before the first item. Each item starts with a level-3 heading of the form `<item-id> — <title>`: the item identifier, a space, an em dash (U+2014), a space and a non-empty title. Item identifiers are strings; leading zeroes are significant. Items are ordered as they appear in the document.

#### Scenario: Item order
- **WHEN** a plan lists the items `010`, `002` and `a-1` in that order
- **THEN** the item summary reports them in exactly that order

#### Scenario: Wrong separator
- **WHEN** an item heading reads `### 001 - Title` with a hyphen, or `### 001`
- **THEN** the plan is rejected with `plan.item.heading_format` at the line of that heading

#### Scenario: No items
- **WHEN** the `Items` section contains no level-3 heading
- **THEN** the plan is rejected with `plan.items.empty`

#### Scenario: Item heading outside the Items section
- **WHEN** a level-3 or level-4 heading appears in the `Goal` section
- **THEN** the plan is rejected with `plan.heading.unexpected` at the line of that heading

### Requirement: Item completion line
Each item SHALL have exactly one completion line, and it SHALL be the first entry of the list that directly follows the item heading, blank lines ignored. The source line MUST be exactly `- [ ] Complete` or `- [x] Complete`. A field-list entry that starts with `[` but differs from these two forms is an unsupported marker.

#### Scenario: Newly proposed plan
- **WHEN** a plan with three items has `- [ ] Complete` directly after every item heading
- **THEN** it is valid and every item is reported as unchecked

#### Scenario: Missing completion line
- **WHEN** one item of a plan has no completion line while other items have one
- **THEN** the plan is rejected with `plan.item.completion_missing` at the line of that item's heading

#### Scenario: Duplicate completion line
- **WHEN** an item's field list contains two completion lines
- **THEN** the plan is rejected with `plan.item.completion_duplicate` at the line of the second one

#### Scenario: Unsupported marker
- **WHEN** the completion line reads `- [X] Complete`, `- [-] Complete`, `- [] Complete`, `- [x] Done`, `* [ ] Complete`, or carries extra indentation or trailing whitespace
- **THEN** the plan is rejected with `plan.item.completion_unsupported` at that line

#### Scenario: Completion line not first
- **WHEN** the completion line follows the `Change ID` entry
- **THEN** the plan is rejected with `plan.item.completion_position` at the line of the completion line

### Requirement: Item fields
Besides the completion line, an item's field list SHALL contain exactly one `Change ID: <value>` entry and exactly one `Depends on: <value>` entry, each a single line of text, and no other entry. The value of `Depends on` is either `none` or a comma-separated list of item identifiers. No other content is permitted between the item heading and the item's first level-4 heading.

#### Scenario: Dependencies with leading zeroes
- **WHEN** an item declares `Depends on: 001, 002`
- **THEN** its dependencies are the strings `001` and `002`

#### Scenario: Missing field
- **WHEN** an item has no `Depends on` entry
- **THEN** the plan is rejected with `plan.item.field_missing` naming `Depends on`

#### Scenario: Unknown field
- **WHEN** an item's field list contains `Owner: someone`
- **THEN** the plan is rejected with `plan.item.field_unknown` at the line of that entry

#### Scenario: Malformed dependency list
- **WHEN** an item declares `Depends on:` with an empty value, `Depends on: 001,,002` or `Depends on: none, 001`
- **THEN** the plan is rejected with `plan.dependency.format` at the line of that entry

#### Scenario: Extra content in the item header
- **WHEN** a paragraph stands between an item's field list and its `Acceptance criteria` heading
- **THEN** the plan is rejected with `plan.content.unexpected` at the line of that paragraph

### Requirement: Item sections
After its field list, each item SHALL contain the level-4 sections `Acceptance criteria` and `Prompt`, each exactly once and in that order, and no other level-4 heading.

#### Scenario: Missing prompt section
- **WHEN** an item has no `#### Prompt` heading
- **THEN** the plan is rejected with `plan.item.section_missing` naming `Prompt` at the line of the item heading

#### Scenario: Sections out of order
- **WHEN** `#### Prompt` precedes `#### Acceptance criteria`
- **THEN** the plan is rejected with `plan.item.section_order`

#### Scenario: Duplicate or unknown section
- **WHEN** an item contains `#### Prompt` twice, or `#### Notes`
- **THEN** the plan is rejected with `plan.item.section_duplicate` or `plan.item.section_unknown` at the line of the offending heading

### Requirement: Prompt fence
Each `Prompt` section SHALL contain exactly one fenced code block and no other content. The opening line MUST be exactly three backticks followed by `text`, the closing line exactly three backticks, both unindented, and the text between them MUST contain a character that is not whitespace.

#### Scenario: Valid prompt
- **WHEN** a `Prompt` section holds one unindented triple-backtick `text` fence with non-blank content
- **THEN** the item is accepted

#### Scenario: Wrong fence form
- **WHEN** the fence uses tildes, four backticks, an indented delimiter, no info string, the info string `markdown` or `text extra`, or is closed by a line other than exactly three backticks
- **THEN** the plan is rejected with `plan.prompt.fence_format` at the line of the opening delimiter

#### Scenario: Empty prompt
- **WHEN** the fence contains no line, or only blank lines
- **THEN** the plan is rejected with `plan.prompt.empty`

#### Scenario: Link reference definition beside the fence
- **WHEN** a link reference definition stands before or after the fence of a `Prompt` section
- **THEN** the plan is rejected with `plan.prompt.extra_content` at the line of that definition

#### Scenario: Missing fence
- **WHEN** a `Prompt` section contains only a paragraph
- **THEN** the plan is rejected with `plan.prompt.missing` and with `plan.prompt.extra_content` for the paragraph

#### Scenario: Unclosed fence
- **WHEN** a prompt fence is never closed, so that it runs to the end of the document
- **THEN** the plan is rejected with `plan.prompt.unclosed` at the line of the opening delimiter

#### Scenario: Prompt containing a closing fence line
- **WHEN** the intended prompt text contains a line of three backticks, so that the fence ends early and text follows it
- **THEN** the plan is rejected with `plan.prompt.extra_content` or `plan.prompt.multiple`, and nothing after the early closing line is treated as part of the prompt

### Requirement: Verbatim prompt extraction
The prompt of an item SHALL be the exact bytes of the lines between the two delimiter lines of its fence, including their line endings. Indentation, blank lines, trailing whitespace and Markdown syntax inside the prompt MUST be preserved, and no variable or escape sequence is interpreted.

#### Scenario: Section 8.1 prompts
- **WHEN** the example plan of specification section 8.1 is parsed
- **THEN** each extracted prompt equals, byte for byte, the lines between its delimiter lines in the file

#### Scenario: Indentation, blank lines and shell syntax
- **WHEN** a prompt contains lines indented with spaces and tabs, consecutive blank lines, trailing spaces and the text `$HOME $(whoami) {{name}}`
- **THEN** the extracted prompt contains exactly those bytes

#### Scenario: CRLF prompt
- **WHEN** the plan file uses CRLF line endings
- **THEN** every line of the extracted prompt ends with CRLF, as in the file

### Requirement: Completion marker position
For every valid item the byte offset of its completion marker in the file SHALL be recorded: the single character between the brackets of that item's completion line. Checkbox-like text anywhere else in the document, including prompts and acceptance criteria, MUST NOT be recorded as a marker.

#### Scenario: Marker offsets
- **WHEN** a valid plan with one checked and one unchecked item is parsed
- **THEN** the byte at the first recorded offset is `x`, the byte at the second is a space, and each offset lies on the completion line of its item

#### Scenario: Checkbox-like text in a prompt
- **WHEN** a prompt contains the line `- [ ] Complete`
- **THEN** exactly one marker is recorded for that item, at its completion line, and none inside the prompt

#### Scenario: Multi-byte characters before the marker
- **WHEN** the title and goal contain non-ASCII characters
- **THEN** every recorded offset still addresses the marker byte of its item in the encoded file

### Requirement: Legacy plan formats
A plan directory that contains `plan.json` SHALL be reported as a legacy JSON plan, and a Markdown plan in which no item has a completion line SHALL be reported as a legacy Markdown plan. Both are invalid and require explicit migration and review. Sinsekvo MUST NOT convert, rewrite or delete a legacy plan.

#### Scenario: Legacy JSON plan
- **WHEN** a plan directory holds `plan.json` and no `plan.md`
- **THEN** the plan is invalid with the single error `plan.legacy.json_plan`, the legacy format is reported as `json-plan`, the message says that explicit migration and review are required, and every file in the directory is unchanged

#### Scenario: Markdown plan without completion checkboxes
- **WHEN** a Markdown plan has items but none of them has a completion line
- **THEN** the plan is invalid with one `plan.legacy.no_completion_markers` error instead of one missing-marker error per item, the legacy format is reported as `markdown-without-checkboxes`, and the file is unchanged

#### Scenario: One item lacks its checkbox
- **WHEN** at least one item has a completion line and another has none
- **THEN** the plan is not reported as legacy and the incomplete item is rejected with `plan.item.completion_missing`

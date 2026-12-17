# Spec Delta

## MODIFIED Requirements

### Requirement: Item sections
After its field list, each item SHALL contain the level-4 sections `Acceptance criteria` and `Prompt`, each exactly once and in that order. An item whose completion marker is checked MAY contain one further level-4 section, `Stages`, after `Prompt`. An item SHALL contain no other level-4 heading.

#### Scenario: Missing prompt section
- **WHEN** an item has no `#### Prompt` heading
- **THEN** the plan is rejected with `plan.item.section_missing` naming `Prompt` at the line of the item heading

#### Scenario: Sections out of order
- **WHEN** `#### Prompt` precedes `#### Acceptance criteria`
- **THEN** the plan is rejected with `plan.item.section_order`

#### Scenario: Duplicate or unknown section
- **WHEN** an item contains `#### Prompt` twice, or `#### Notes`
- **THEN** the plan is rejected with `plan.item.section_duplicate` or `plan.item.section_unknown` at the line of the offending heading

#### Scenario: Stages section of a checked item
- **WHEN** a checked item contains `#### Stages` after its `#### Prompt` section
- **THEN** the plan is valid and the item's title, fields, criteria and prompt are reported as without the section

#### Scenario: Stages section before the prompt
- **WHEN** `#### Stages` precedes `#### Prompt`
- **THEN** the plan is rejected with `plan.item.section_order`

#### Scenario: Stages section twice
- **WHEN** an item contains `#### Stages` twice
- **THEN** the plan is rejected with `plan.item.section_duplicate` at the line of the second heading

## ADDED Requirements

### Requirement: A Stages section needs a checked item
A `Stages` section in an item whose completion marker is unchecked SHALL be rejected with the code `plan.item.stages_unchecked` at the line of its heading, so that a plan that is written or revised by hand carries no such section.

#### Scenario: Section in an unchecked item
- **WHEN** an unchecked item contains `#### Stages` after its prompt
- **THEN** the plan is rejected with `plan.item.stages_unchecked` at the line of that heading

#### Scenario: Box unchecked by hand
- **WHEN** the box of a completed item that holds a `Stages` section is unchecked by hand
- **THEN** `plan validate` exits with code 2 and names `plan.item.stages_unchecked`

### Requirement: The Stages section is located, not interpreted
For an item with a `Stages` section the byte range of the section SHALL be recorded: from the start of the empty line directly above its heading, when there is one, otherwise from the start of the heading line, through the line ending of the section's last non-blank line. The content of the section SHALL NOT be interpreted: no text in it is a field, a criterion, a prompt or a completion marker.

#### Scenario: Checkbox-like text in the section
- **WHEN** a `Stages` section contains the line `- [ ] Complete`
- **THEN** exactly one marker is recorded for the item, at its completion line

#### Scenario: Recorded range
- **WHEN** a plan with a `Stages` section in its second item is parsed
- **THEN** removing the recorded byte range yields a plan that is valid and reports the same items, and the range lies wholly inside the second item

#### Scenario: Fence in the section
- **WHEN** a `Stages` section contains a fenced block
- **THEN** the item's prompt is still the text of the fence of its `Prompt` section

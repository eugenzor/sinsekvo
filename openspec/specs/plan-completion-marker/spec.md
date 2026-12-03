# plan-completion-marker Specification

## Purpose

Defines how the completion checkbox of one plan item is changed: exactly one byte of a validated plan, every other byte preserved, written by atomic replacement, so that the execution engine can tick an item without ever reformatting an approved document.

## Requirements

### Requirement: One-byte marker update
Given a validated plan and one of its item identifiers, the marker update SHALL produce file content that differs from the validated content in exactly one byte, the completion marker of that item, set to `x` for checked or to a space for unchecked. The file length and every other byte, including line endings, prompt text and the other items' markers, MUST be preserved.

#### Scenario: Checking one item
- **WHEN** item `002` of a valid three-item plan with all items unchecked is checked
- **THEN** the new content has the same length, differs from the old content at exactly one byte offset, that offset is the recorded marker of item `002`, and the new byte is `x`

#### Scenario: CRLF line endings
- **WHEN** an item of a plan saved with CRLF line endings is checked
- **THEN** exactly one byte changes and every CRLF sequence is still present

#### Scenario: Mixed line endings and no final newline
- **WHEN** an item is checked in a plan that mixes LF and CRLF and does not end with a line ending
- **THEN** exactly one byte changes

#### Scenario: Checkbox-like text in the prompt
- **WHEN** an item whose prompt contains the line `- [ ] Complete` is checked
- **THEN** the prompt bytes are unchanged and only the item's completion line reads `- [x] Complete`

#### Scenario: Unchecking
- **WHEN** a checked item is set to unchecked
- **THEN** exactly one byte changes, from `x` to a space, and the result equals the content before it was checked

### Requirement: Updated content stays valid and keeps its digest
Content produced by a marker update SHALL validate as the same plan with only that item's checkbox state changed, and its approval digest and revision SHALL equal those of the original content.

#### Scenario: Revalidation after update
- **WHEN** an item is checked and the result is validated again
- **THEN** the plan is valid, the same items are reported with only that item's state changed, and the digest and revision are unchanged

### Requirement: Idempotent and strict about the item
Setting a marker to the state it already has SHALL change nothing. An item identifier that the validated plan does not contain SHALL be rejected as invalid input.

#### Scenario: Already in the requested state
- **WHEN** an already checked item is checked again
- **THEN** the content is identical and the file is not rewritten

#### Scenario: Unknown item
- **WHEN** the marker of item `999` is requested in a plan without such an item
- **THEN** the request fails as invalid input with the code `plan.item.not_found` and nothing is written

### Requirement: Atomic write that never overwrites foreign edits
Writing a marker update SHALL replace `plan.md` atomically. Before writing, the file on disk MUST still equal the validated content byte for byte; otherwise the write SHALL be refused as blocked with the code `plan.changed_on_disk` and the file left untouched.

#### Scenario: Successful write
- **WHEN** a marker update is written to an unchanged plan file
- **THEN** the file holds exactly the updated content, keeps its permission bits, and no temporary file remains beside it

#### Scenario: File edited after validation
- **WHEN** `plan.md` is modified on disk after it was validated and a marker update is then written
- **THEN** the write fails as blocked with `plan.changed_on_disk` and the file keeps the externally edited content

#### Scenario: Failure during the write
- **WHEN** the replacement fails before it completes
- **THEN** `plan.md` still holds its previous content and no temporary file remains

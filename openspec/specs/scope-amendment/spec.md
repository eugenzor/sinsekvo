# scope-amendment Specification

## Purpose

Defines how the definition of a started plan item is changed: only by a newly approved plan
revision, which the approval records, and which sends the item back through its Propose stage so
that its OpenSpec change matches the amended definition before implementation continues.

## Requirements

### Requirement: The definition of a started item is recorded
When the first attempt of an item is started, the state SHALL record the digest of the item's definition: its ID, title, change ID, dependencies, acceptance criteria and prompt. For an item that started before this was recorded, the next approval records the definition the plan then holds, and the item is not treated as amended.

#### Scenario: First attempt
- **WHEN** Explore attempt 1 of item `002` is started
- **THEN** item `002` records the digest of its definition

#### Scenario: Item started under an earlier release
- **WHEN** a started item has no recorded definition and the plan is approved again
- **THEN** the item records the definition of the approved plan, keeps its stage and attempts, and is not named as amended

### Requirement: An amended started item returns to Propose
When `plan approve` records an approval in which a started, unfinished item has another definition than the recorded one, it SHALL record the new definition and name the item as amended. If the item is at `apply`, `verify` or `archive`, it SHALL also set the item to `running` at `propose` with no blocker and no current verification, and close an open attempt as `interrupted`. Attempts and checkpoints are kept.

#### Scenario: Prompt extended while blocked at Verify
- **WHEN** item `033` is blocked at `verify`, a sentence is added to its prompt, and the plan is approved with its new digest
- **THEN** item `033` is `running` at `propose` without a blocker or a current verification, and all its earlier attempts are still recorded

#### Scenario: Item still at Explore
- **WHEN** the prompt of an item whose Explore attempt is open is changed and the plan is approved
- **THEN** the item keeps its stage and its open attempt, and records the new definition

#### Scenario: Unchanged started item
- **WHEN** a plan is approved again after only a new item was appended
- **THEN** every started item keeps its stage, status and blocker

#### Scenario: Completed item
- **WHEN** the prompt of a completed item is changed
- **THEN** the approval is refused with `approval.completed_item_changed`, as before

### Requirement: The approval records the amendment
The recorded approval and the `plan.approved` event SHALL name the amended items in `amendedItems`, in plan order, and hold the text given with `--note` in `note`, or `null`. `plan approve --json` reports both members.

#### Scenario: Amendment with a note
- **WHEN** the amended plan is approved with `--note "Fix the flaky stub of item 031 inside item 033"`
- **THEN** the approval holds `amendedItems` `["033"]` and that note, and the `plan.approved` event holds the same two values

#### Scenario: Approval without amendment
- **WHEN** a plan is approved for the first time without `--note`
- **THEN** `amendedItems` is empty and `note` is `null`

### Requirement: Propose continues the owned change of an amended item
For an item that an approval returned to Propose, `run next` SHALL offer the `propose` stage with a new attempt, starting it SHALL NOT report the existing owned change as a collision, and `run context` SHALL hold `amended` as `true` from that approval until a Propose attempt of the item passes, also when further approvals are recorded in between. For every other item `amended` is `false`, among them an item whose definition was changed before its first Propose attempt passed.

#### Scenario: Propose after an amendment
- **WHEN** item `033` was returned to Propose, has the active change it owns, and Propose is started
- **THEN** a Propose attempt opens, the context holds `amended` `true`, and no diagnostic names a change ID collision

#### Scenario: Back to Apply with the new tasks
- **WHEN** the propose worker added tasks to the change, strict validation reports it valid, and Propose is closed as passed
- **THEN** the item is `running` at `apply` in a new round, and `amended` is `false`

#### Scenario: Item that was never amended
- **WHEN** the Propose context of a newly started item is requested
- **THEN** `amended` is `false`

#### Scenario: Further approval before Propose passed
- **WHEN** item `033` was returned to Propose by revision 4, no Propose attempt has passed since, and revision 5 is approved with a change of a pending item only
- **THEN** revision 5 names no amended item, and the context of item `033` still holds `amended` `true`

#### Scenario: Propose passes under the later approval
- **WHEN** a Propose attempt of item `033` then passes under revision 5
- **THEN** `amended` is `false`

#### Scenario: Amended a second time
- **WHEN** item `033` passed Propose after its first amendment, stands at `apply`, and a further revision changes its prompt again
- **THEN** the item returns to Propose and `amended` is `true` again

#### Scenario: Item amended before its first Propose passed
- **WHEN** the prompt of an item whose Explore attempt is open is changed and the plan is approved
- **THEN** the approval names the item in `amendedItems`, and its context holds `amended` `false`, at Explore and at its first Propose attempt

# Spec Delta

## MODIFIED Requirements

### Requirement: Transition command
`sinsekvo run transition <plan-id> (<item-id> | --final) --run-id <id> --run-token <token> --expected-revision <n> --stage <stage> --outcome started|passed|failed|blocked [--evidence <file>] [--observed-model <m>] [--observed-effort <e>] [--worker-id <id>]... [--json]` SHALL check ownership, then the expected revision, then the approval, before anything else, and on success print the new state revision.

#### Scenario: Stale revision
- **WHEN** `--expected-revision` differs from the current `stateRevision`
- **THEN** the command exits with code 5 and the code `state.stale_revision`, and nothing is written

#### Scenario: Wrong token
- **WHEN** the run token does not match the lock
- **THEN** the command exits with code 5 and nothing is written

#### Scenario: Edited prompt
- **WHEN** an approved byte of the plan changed since approval
- **THEN** the command exits with code 6 and the approval is invalidated

#### Scenario: Successful transition
- **WHEN** a permitted transition passes its gate with `--json`
- **THEN** stdout holds the plan ID, target, item ID, stage, outcome, the item's new status and stage, and the new `stateRevision`

### Requirement: Item completion
After the Archive gate holds, Sinsekvo SHALL write the completion intent, record the item as `completed` at stage `done` with its archive path, verification evidence, definition digest and time, append `item.completed`, then re-validate the plan against the approval under the lock and, in one replacement of `plan.md`, set that item's marker to `x` and insert its `Stages` section. When the section cannot be written, only the marker is set.

#### Scenario: One byte changes
- **WHEN** item `002` of a three-item plan approved under digest version 1 completes
- **THEN** `plan.md` differs from its previous content in exactly the marker byte of item `002`, items `001` and `003` keep their markers, and `plan validate` reports the same digest and revision as before

#### Scenario: Plan edited concurrently
- **WHEN** `plan.md` is changed between re-validation and the write
- **THEN** the command exits with code 3 and the code `plan.changed_on_disk`, the file keeps the foreign content, and the item remains completed in the state with its box unchecked

#### Scenario: Not before the archive
- **WHEN** Archive is reported passed without an archive
- **THEN** no marker changes

#### Scenario: Marker and section together
- **WHEN** item `002` of a three-item plan approved under digest version 2 completes
- **THEN** `plan.md` is replaced once, the marker of item `002` is `x`, the item ends with its `Stages` section, every other byte is preserved, and `plan validate` reports the same digest and revision as before

#### Scenario: Section holds the archive stage
- **WHEN** an item completes
- **THEN** its `Stages` section has a row for `archive` whose duration ends at the time the item was completed

## ADDED Requirements

### Requirement: Worker identifiers of a transition
`--worker-id` SHALL name a worker whose usage is recorded with the attempt that the transition closes, and MAY be given several times. The option SHALL NOT change the exit code, the recorded outcome or the output members of the command, and no transcript SHALL be opened before ownership, the expected revision and the approval are checked.

#### Scenario: Worker identifiers given
- **WHEN** a stage is closed with `--worker-id a1b2c3 --worker-id d4e5f6`
- **THEN** the exit code and the output members are those of the same command without the options

#### Scenario: Usage is not read before the checks
- **WHEN** a transition with `--worker-id` is refused for a wrong token, a stale revision or a changed plan
- **THEN** no transcript is opened

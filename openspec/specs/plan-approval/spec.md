# plan-approval Specification

## Purpose

Defines how a reviewed plan revision is approved, how approvals are kept as history, which edits invalidate an approval, and which parts of a plan can no longer change once execution has reached them.

## Requirements

### Requirement: Plan approve command
`sinsekvo plan approve <plan-id> --digest <sha256> [--note <text>] [--json]` SHALL validate the plan, compute its approval digest and, under the repository lock, record the approval when the given digest equals the computed one. `--digest` accepts `sha256:<64 hex digits>` or the 64 digits alone, in lowercase. `--note` gives one line of text, at most 500 characters, that is recorded with the approval.

#### Scenario: Matching digest
- **WHEN** a valid plan is approved with the digest that `plan validate` reports
- **THEN** the command exits with code 0, `state.json` records `approval` with `planRevision`, `digest`, `algorithm` `sha256`, `digestVersion` 1, `approvedAt`, `note` and `amendedItems`, the status is `approved`, and a `plan.approved` event is appended

#### Scenario: Structured output
- **WHEN** the command succeeds with `--json`
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `changed`, `approval`, `status` and `stateRevision`

#### Scenario: Wrong digest
- **WHEN** the given digest differs from the computed digest
- **THEN** the command exits with code 6 and the code `approval.digest_mismatch`, and no runtime file is created or changed

#### Scenario: Invalid plan
- **WHEN** the plan has validation errors
- **THEN** the command exits with code 2, lists the diagnostics on stderr and writes nothing

#### Scenario: Malformed digest argument
- **WHEN** `--digest` is missing, is not 64 lowercase hexadecimal digits or has another prefix
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Note recorded
- **WHEN** a revised plan is approved with `--note "Widen item 033 to repair the stub of item 031"`
- **THEN** the recorded approval and the `plan.approved` event hold that text as `note`

#### Scenario: Unusable note
- **WHEN** `--note` is blank, holds a line break or is longer than 500 characters
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Note with an unchanged approval
- **WHEN** the digest that is already approved is approved again with `--note`
- **THEN** the command reports `changed` false, and `state.json` and `events.jsonl` are byte-identical afterwards

### Requirement: Approval history
Every recorded approval SHALL be appended to `approvals` in `state.json`; entries are never changed or removed. Approving the digest that is already the current approval SHALL change nothing.

#### Scenario: Second approval of a revised plan
- **WHEN** the plan is edited and approved with its new digest
- **THEN** `approval` holds the new digest and `approvals` holds both entries in order

#### Scenario: Repeated approval
- **WHEN** the current approval is approved again with the same digest
- **THEN** the command reports `changed` false, and `state.json` and `events.jsonl` are byte-identical afterwards

### Requirement: Approval binds to the digest
An approval SHALL remain valid exactly as long as the plan's current digest equals the approved digest. Changing item completion markers never invalidates it; every other edit of `plan.md` or `proposal.md` does.

#### Scenario: Checkbox change
- **WHEN** only an item's completion marker changes after approval
- **THEN** `run start` and `run transition` do not refuse with code 6

#### Scenario: Edited prompt
- **WHEN** a prompt, a title or any other approved byte changes after approval, including a checkbox-like line inside a prompt
- **THEN** the approval no longer matches

### Requirement: Invalidation returns the plan to proposed
When `run start` or `run transition` finds that the current digest differs from the approval, it SHALL record an `approval.invalidated` event, set the status to `proposed`, clear `approval` while keeping `approvals`, end the active run and release the lock, and exit with code 6. Item progress and attempts are preserved.

#### Scenario: Prompt edited during a run
- **WHEN** a pending item's prompt is edited during a run and the next transition is submitted
- **THEN** the transition exits with code 6, the status is `proposed`, `approval` is null, no lock exists, and every item keeps its status, stage and attempts

#### Scenario: Execution waits for re-approval
- **WHEN** the plan was returned to `proposed` and `run start` is invoked
- **THEN** it exits with code 6 until `plan approve` records the new digest, after which `run start` continues from the preserved progress

### Requirement: Completed items are immutable
`plan approve` SHALL refuse a plan in which an item that is completed in the runtime state is missing or differs in its ID, title, change ID, dependencies, acceptance criteria or prompt, with exit code 2 and the code `approval.completed_item_changed`. Corrective work is added as new items.

#### Scenario: Edited prompt of a completed item
- **WHEN** the prompt of completed item `001` is changed and the plan is approved with its new digest
- **THEN** the command exits with code 2 naming item `001`, and the state is unchanged

#### Scenario: Removed completed item
- **WHEN** completed item `001` is deleted from the plan
- **THEN** approval is refused with code 2

#### Scenario: Corrective item appended
- **WHEN** a new item is appended after the completed items and the plan is approved
- **THEN** the approval is recorded and the new item is pending with an unchecked box

### Requirement: Started items keep their change
`plan approve` SHALL refuse a plan in which an item that has any recorded attempt is missing or declares a different change ID, with exit code 2 and the code `approval.started_item_changed`.

#### Scenario: Change ID of a started item edited
- **WHEN** item `002` has a Propose attempt and its change ID is edited
- **THEN** approval is refused with code 2

### Requirement: New items follow started work
`plan approve` SHALL refuse a plan in which an item without a runtime record comes before an item that has a recorded attempt or is completed, with exit code 2 and the code `approval.item_before_started`, so that started work remains the only item in progress.

#### Scenario: Item inserted before a running item
- **WHEN** item `002` has an Apply attempt and a new item `009` is inserted between `001` and `002`
- **THEN** approval is refused with code 2 and the state is unchanged

### Requirement: Plan revision does not decrease
`plan approve` SHALL refuse a plan whose declared revision is lower than the revision of the most recent recorded approval, with exit code 2 and the code `approval.revision_regressed`.

#### Scenario: Lowered revision
- **WHEN** revision 2 was approved and the plan now declares revision 1
- **THEN** approval is refused with code 2

### Requirement: Item records follow the approved plan
On approval, every item of the plan without a runtime record SHALL be added as `pending` at stage `explore`, and every runtime record of an item that is no longer in the plan and has no attempts SHALL be removed.

#### Scenario: Items added and removed
- **WHEN** a plan whose item `003` was never started is revised to drop `003` and add `004`, and is approved
- **THEN** the state has no record for `003` and a pending record for `004`

### Requirement: Completed plans are final
`plan approve` SHALL refuse a plan whose status is `completed` with exit code 3 and the code `plan.completed`, and a plan whose status is `archived` with exit code 3 and the code `plan.archived`.

#### Scenario: Approving a completed plan
- **WHEN** a completed plan is approved again
- **THEN** the command exits with code 3 and nothing is written

#### Scenario: Approving an archived plan
- **WHEN** a plan directory with the ID of an archived plan is created and approved
- **THEN** the command exits with code 3 and the code `plan.archived`, and nothing is written

### Requirement: Approval never starts over existing runtime records
When `state.json` of a plan is missing while the plan's runtime directory holds an event log, evidence or intent records, `sinsekvo plan approve` MUST NOT create a new state. It SHALL exit with code 3 and the code `state.missing`, name `sinsekvo run recover <plan-id>` as the resolution, and write nothing.

#### Scenario: State file lost after work began
- **WHEN** an approved plan has an event log with later revisions, its `state.json` is deleted, and `plan approve` is run with the plan's current digest
- **THEN** the command exits with code 3 and the code `state.missing`, no `state.json` is created, no event is appended and the runtime directory is byte for byte unchanged

#### Scenario: Approval after recovery
- **WHEN** `sinsekvo run recover` has rebuilt the state from the evidence and `plan approve` is run with the same digest
- **THEN** the command exits with code 0 and reports that the approval is unchanged, and the state revision continues from the rebuilt state

#### Scenario: Plan without any runtime record
- **WHEN** a plan that was never approved has no runtime directory, or an empty one, and `plan approve` is run with its digest
- **THEN** the approval is recorded as the first approval at state revision 1

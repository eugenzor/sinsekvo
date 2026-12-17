# execution-state Specification

## Purpose

Defines the machine-local runtime store of one plan: its versioned state document, the append-only event log, the evidence directory and the intent records, so that every execution step is persisted and later reconciliation can trust what it reads.

## Requirements

### Requirement: Runtime directory of a plan
The runtime store of plan `<plan-id>` SHALL be `sinsekvo/.runtime/<plan-id>/`, holding `state.json`, `events.jsonl`, an `evidence/` directory and an `intents/` directory. It SHALL be created by the first approval of the plan; a plan that was never approved has no runtime store.

#### Scenario: First approval creates the store
- **WHEN** a valid plan is approved for the first time
- **THEN** `sinsekvo/.runtime/<plan-id>/` holds `state.json`, `events.jsonl` with one event, and empty `evidence/` and `intents/` directories

#### Scenario: Validation creates nothing
- **WHEN** a plan that was never approved is validated
- **THEN** no directory for it exists under `sinsekvo/.runtime/`

### Requirement: Versioned state document
`state.json` SHALL be one JSON object with `schemaVersion` 2, `planId`, `stateRevision`, `lastTransition`, `status`, `createdAt`, `updatedAt`, `completedAt`, `approval`, `approvals`, `baseline`, `run`, `runs`, `items`, `final` and `archive`. `status` is one of `proposed`, `approved`, `running`, `paused`, `blocked`, `completed` and `archived`. A document that does not satisfy this schema, or the schema of version 1 when it declares that version, MUST be rejected and left unchanged.

#### Scenario: Unsupported schema version
- **WHEN** `state.json` declares `schemaVersion` 3 and any command reads it
- **THEN** the command exits with code 2 and the code `state.unsupported_schema_version`, and the file is byte-identical afterwards

#### Scenario: Malformed state
- **WHEN** `state.json` is not JSON, lacks a member, has an unknown member, or names another plan in `planId`
- **THEN** the command exits with code 2 and the code `state.invalid`, naming the offending member, and the file is byte-identical afterwards

#### Scenario: Timestamps
- **WHEN** `state.json` is written
- **THEN** every timestamp in it has the form `YYYY-MM-DDTHH:MM:SSZ` and `completedAt` is null until final acceptance

#### Scenario: Archived plan
- **WHEN** a plan is archived
- **THEN** `status` is `archived`, `archive` holds the repository-relative archive path and the archival time, and `completedAt` is unchanged

#### Scenario: First approval
- **WHEN** a plan is approved for the first time
- **THEN** `state.json` declares `schemaVersion` 2

### Requirement: Item status and stage are separate records
Each item in `state.json` SHALL record its `status` (`pending`, `running`, `blocked`, `completed`) separately from its `stage` (`explore`, `propose`, `apply`, `verify`, `archive`, `done`), together with its change ID, whether the plan owns that change, its stage attempts, its passed checkpoints per stage, its current verification evidence and its blocker.

#### Scenario: Item in progress
- **WHEN** the Apply stage of item `002` has been started once
- **THEN** item `002` has status `running`, stage `apply`, and one Apply attempt whose result is `open`

#### Scenario: Blocked item keeps its stage
- **WHEN** an item is blocked during Verify
- **THEN** its status is `blocked`, its stage is still `verify`, and its blocker names the stage, a code and a message

### Requirement: Monotonic state revision and transition ID
Every persisted change of `state.json` SHALL increase `stateRevision` by exactly one and SHALL record a new unique transition ID in `lastTransition`. The file SHALL be replaced atomically. Commands that do not change progress MUST NOT rewrite it.

#### Scenario: Consecutive transitions
- **WHEN** two state-changing commands succeed one after the other starting from revision 4
- **THEN** the revisions are 5 and then 6 and the two transition IDs differ

#### Scenario: Read-only commands
- **WHEN** `run next`, `run context`, `run heartbeat` or `plan validate` is run
- **THEN** `state.json` is byte-identical afterwards

### Requirement: Append-only event log
Each persisted change of `state.json` SHALL append exactly one line to `events.jsonl` after the state is written: a JSON object with `schemaVersion`, a unique `eventId`, `type`, `planId`, the new `stateRevision`, the `transitionId`, `at`, `runId`, `itemId` and `data`. Existing lines MUST never be changed or removed.

#### Scenario: One event per transition
- **WHEN** a plan has been approved, started and has completed two stage transitions
- **THEN** `events.jsonl` has four lines whose `stateRevision` values are 1, 2, 3 and 4, matching the transitions in order

#### Scenario: Earlier events are preserved
- **WHEN** a further transition is persisted
- **THEN** every earlier line of `events.jsonl` is byte-identical and one line is appended

### Requirement: Last transition is recoverable from state
`lastTransition` in `state.json` SHALL hold the transition ID, type, time, run ID, item ID and data of the last persisted transition, so that the event of the current revision can be regenerated from the state alone.

#### Scenario: Event matches the state
- **WHEN** any transition has been persisted
- **THEN** the last event's `transitionId`, `type`, `at`, `runId`, `itemId`, `data` and `stateRevision` equal the corresponding members of `lastTransition` and `stateRevision` in `state.json`

### Requirement: Intent before mutating upstream work
Before a stage whose worker mutates the repository or OpenSpec begins (Propose, Apply, Archive), and before item completion and final acceptance write files, Sinsekvo SHALL write an intent record under `intents/` with the plan digest, item ID, change ID, operation, attempt, time and pre-operation evidence. Intent records MUST never be overwritten.

#### Scenario: Archive intent
- **WHEN** the Archive stage of an item is started
- **THEN** an intent record with operation `archive-change` exists before the state records the open attempt, and its pre-operation evidence lists the active changes, the existing archives of the change ID and the verified fingerprint

#### Scenario: Propose intent
- **WHEN** the Propose stage is started for a change that does not exist yet
- **THEN** an intent record with operation `create-change` records that the change did not exist

#### Scenario: Explore and Verify write no intent
- **WHEN** the Explore or Verify stage is started
- **THEN** no intent record is written for it

### Requirement: Missing last event is regenerated
Every command that changes a plan's state SHALL first compare the last line of `events.jsonl` with `stateRevision` and `lastTransition`. When exactly the event of the current revision is missing, it appends that event, built from `lastTransition`, before it does anything else. Any other disagreement stops the command with exit code 3 and the code `events.inconsistent`. Read-only commands never write the log.

#### Scenario: Killed between state write and event append
- **WHEN** a process ends after `state.json` was replaced at revision 7 and before the event was appended, and the next transition is submitted
- **THEN** the log gains the event of revision 7 with the transition ID, type, time, run ID, item ID and data of `lastTransition`, then the event of revision 8, and every earlier line is byte-identical

#### Scenario: State stays readable
- **WHEN** the process ended in that window
- **THEN** `state.json` validates and `run next` and `status` report revision 7

#### Scenario: Log ahead of the state
- **WHEN** the last event has a higher revision than the state, or the same revision with another transition ID
- **THEN** a state-changing command exits with code 3 and the code `events.inconsistent` and writes nothing

#### Scenario: Read-only command
- **WHEN** `status`, `list`, `run next` or `run reconcile` reads a plan whose last event is missing
- **THEN** `events.jsonl` is byte-identical afterwards

### Requirement: Interrupted intent record is adopted
When a command is about to write an intent record and a record with that name already exists, it SHALL adopt the existing record if its operation, plan ID, plan digest, item ID, change ID, stage, attempt and pre-operation evidence equal those it would write, and continue without changing the file. A record that differs MUST stop the command with exit code 3 and the code `intent.exists`, as before.

#### Scenario: Killed between intent and state
- **WHEN** the process ends after the Propose intent of attempt 1 was written and before the attempt was recorded, and the same transition is submitted again
- **THEN** the transition succeeds, the attempt references the existing record, and the record is byte-identical

#### Scenario: Different pre-operation evidence
- **WHEN** the existing record lists other archives than the repository now holds
- **THEN** the command exits with code 3 and the code `intent.exists` and the record is byte-identical

### Requirement: A version 1 state is read and upgraded by the next write
A `state.json` with `schemaVersion` 1 SHALL be read by every command, with the members that version 2 added taking their initial values: an Apply round that starts at attempt 1, no recorded definition unless the item is completed, no repaired file, no approval note and no amended item. Read-only commands leave the file unchanged. The first command that changes the state writes it as version 2.

#### Scenario: Status of a plan in progress
- **WHEN** `status` reads a version 1 state of a plan with completed and running items
- **THEN** it reports the same progress, stages and attempts as before the upgrade, and `state.json` is byte-identical afterwards

#### Scenario: First transition after the upgrade
- **WHEN** `run start` continues a plan whose state is version 1
- **THEN** the state is written with `schemaVersion` 2, every item keeps its status, stage, attempts, checkpoints and verification, and `stateRevision` increased by one

#### Scenario: Version 2 member in a version 1 state
- **WHEN** a state that declares `schemaVersion` 1 holds a member that only version 2 defines
- **THEN** the command exits with code 2 and the code `state.invalid`

### Requirement: Records of rounds, definitions, repairs and amendments
In a version 2 state each item SHALL record `applyRoundStart`, the number of the first Apply attempt of its current round, and `definitionDigest` from its first attempt on. Each attempt SHALL record `adaptiveRepair`, the list of files it repaired outside the item, empty for every stage but Apply. Each approval SHALL record `note`, a text or `null`, and `amendedItems`, a list of item IDs.

#### Scenario: Round after a failed verification
- **WHEN** Verify fails after two Apply attempts and the item returns to `apply`
- **THEN** the item's `applyRoundStart` is 3

#### Scenario: Attempt without a repair
- **WHEN** any attempt is opened
- **THEN** its `adaptiveRepair` is an empty list

#### Scenario: Return recorded as an event
- **WHEN** an item is returned from `verify` to `apply` because its change has open tasks
- **THEN** `events.jsonl` gains one event of the type `stage.returned` whose data names the stages `verify` and `apply` and the reason

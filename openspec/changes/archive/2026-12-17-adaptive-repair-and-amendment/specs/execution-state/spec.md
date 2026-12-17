# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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

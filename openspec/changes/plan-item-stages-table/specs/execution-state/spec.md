# Spec Delta

## MODIFIED Requirements

### Requirement: Versioned state document
`state.json` SHALL be one JSON object with `schemaVersion` 3, `planId`, `stateRevision`, `lastTransition`, `status`, `createdAt`, `updatedAt`, `completedAt`, `approval`, `approvals`, `baseline`, `run`, `runs`, `items`, `final` and `archive`. `status` is one of `proposed`, `approved`, `running`, `paused`, `blocked`, `completed` and `archived`. A document that does not satisfy this schema, or the schema of version 1 or 2 when it declares that version, MUST be rejected and left unchanged.

#### Scenario: Unsupported schema version
- **WHEN** `state.json` declares `schemaVersion` 4 and any command reads it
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
- **THEN** `state.json` declares `schemaVersion` 3

### Requirement: A version 1 state is read and upgraded by the next write
A `state.json` with `schemaVersion` 1 SHALL be read by every command, with the members that versions 2 and 3 added taking their initial values: an Apply round that starts at attempt 1, no recorded definition unless the item is completed, no repaired file, no approval note, no amended item and no usage. Read-only commands leave the file unchanged. The first command that changes the state writes it as version 3.

#### Scenario: Status of a plan in progress
- **WHEN** `status` reads a version 1 state of a plan with completed and running items
- **THEN** it reports the same progress, stages and attempts as before the upgrade, and `state.json` is byte-identical afterwards

#### Scenario: First transition after the upgrade
- **WHEN** `run start` continues a plan whose state is version 1
- **THEN** the state is written with `schemaVersion` 3, every item keeps its status, stage, attempts, checkpoints and verification, and `stateRevision` increased by one

#### Scenario: Version 2 member in a version 1 state
- **WHEN** a state that declares `schemaVersion` 1 holds a member that only version 2 defines
- **THEN** the command exits with code 2 and the code `state.invalid`

## ADDED Requirements

### Requirement: A version 2 state is read and upgraded by the next write
A `state.json` with `schemaVersion` 2 SHALL be read by every command, with the `usage` of every attempt taken as `null`. Read-only commands leave the file unchanged. The first command that changes the state writes it as version 3, with `usage` `null` on every attempt that existed before.

#### Scenario: Status of a version 2 state
- **WHEN** `status` reads a version 2 state
- **THEN** it reports the same progress, stages and attempts as before, with empty tokens and price for every stage, and `state.json` is byte-identical afterwards

#### Scenario: First transition after the upgrade
- **WHEN** a transition is recorded for a plan whose state is version 2
- **THEN** the state is written with `schemaVersion` 3, every earlier attempt holds `"usage": null`, and `stateRevision` increased by one

#### Scenario: Version 3 member in a version 2 state
- **WHEN** a state that declares `schemaVersion` 2 holds `usage` on an attempt
- **THEN** the command exits with code 2 and the code `state.invalid`

### Requirement: Attempts record their usage
In a version 3 state every attempt of every item and of the final stage SHALL record `usage`: `null`, or an object with `source`, `workerIds`, `calls`, `models` and `costMicroUsd`. `models` lists, in the order of first use, each model with `inputTokens`, `outputTokens`, `cacheWriteTokens` and `cacheReadTokens`, all non-negative integers. `costMicroUsd` is a non-negative integer or `null`.

#### Scenario: Attempt opened
- **WHEN** any attempt is opened
- **THEN** its `usage` is `null`

#### Scenario: Recorded usage
- **WHEN** an attempt is closed with the usage of one Claude Code worker that made four calls on one model
- **THEN** its `usage` has `source` `claude-code-transcript`, one worker identifier, `calls` 4 and one entry in `models` with the four counts

#### Scenario: Reconstructed state
- **WHEN** a state is reconstructed from evidence
- **THEN** every attempt in it has `usage` `null`

#### Scenario: Usage is not event data
- **WHEN** an attempt with a usage is closed
- **THEN** the event of that transition has the members it had before this capability, and a lost last event is regenerated from the state as before

# Spec Delta

## MODIFIED Requirements

### Requirement: Versioned state document
`state.json` SHALL be one JSON object with `schemaVersion` 1, `planId`, `stateRevision`, `lastTransition`, `status`, `createdAt`, `updatedAt`, `completedAt`, `approval`, `approvals`, `baseline`, `run`, `runs`, `items`, `final` and `archive`. `status` is one of `proposed`, `approved`, `running`, `paused`, `blocked`, `completed` and `archived`. A document that does not satisfy this schema MUST be rejected and left unchanged.

#### Scenario: Unsupported schema version
- **WHEN** `state.json` declares `schemaVersion` 2 and any command reads it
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

## ADDED Requirements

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

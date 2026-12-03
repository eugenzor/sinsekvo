# plan-metadata Specification

## Purpose

Defines `metadata.json`, the durable record kept beside a plan's documents of when the plan was created, when its exploration and proposal revisions were persisted and when it was finally accepted, and the `sinsekvo plan record` command through which agent skills maintain it.

## Requirements

### Requirement: Versioned metadata document
`sinsekvo/plans/<plan-id>/metadata.json` SHALL be one JSON object with exactly these members: `schemaVersion` (the integer 1), `planId`, `createdAt`, `updatedAt`, `exploration` (null, or an object with `digest` and `recordedAt`), `proposalRevisions` (an array of objects with `revision`, `digest`, `digestVersion` and `recordedAt`) and `completion` (null, or an object with `completedAt`, `digest`, `digestVersion` and `report`). Timestamps are UTC in the form `YYYY-MM-DDTHH:MM:SSZ`.

#### Scenario: First record
- **WHEN** activity is recorded for a plan that has no `metadata.json`
- **THEN** the file is created with `schemaVersion` 1, the plan's identifier, equal `createdAt` and `updatedAt` timestamps in the stated form, and `completion` null

#### Scenario: Unsupported schema version
- **WHEN** an existing `metadata.json` declares `schemaVersion` 2
- **THEN** it is rejected as invalid input with the code `metadata.unsupported_schema_version` and is not modified

#### Scenario: Malformed metadata
- **WHEN** an existing `metadata.json` is not JSON, has an unknown or missing member, a timestamp without timezone, a `planId` that differs from its directory name, or an `updatedAt` earlier than `createdAt`
- **THEN** it is rejected as invalid input with the code `metadata.invalid`, naming the offending member, and is not modified

### Requirement: Creation time is immutable and activity time only advances
`createdAt` SHALL be set when the metadata is first written and MUST never change afterwards. `updatedAt` SHALL be set to the time of each recorded change and MUST never move backwards. An operation that records nothing new MUST NOT change any timestamp or rewrite the file.

#### Scenario: Later activity
- **WHEN** a second, different activity is recorded after the first
- **THEN** `createdAt` is unchanged and `updatedAt` is not earlier than before

#### Scenario: Repeated identical record
- **WHEN** the same activity is recorded twice with unchanged documents
- **THEN** the second call reports that nothing changed and the file is byte-identical

#### Scenario: Clock moved backwards
- **WHEN** a change is recorded at a time earlier than the stored `updatedAt`
- **THEN** `updatedAt` keeps its stored value

### Requirement: Exploration activity
Recording exploration activity SHALL require `exploration.md` to exist in the plan directory and SHALL store the SHA-256 of its bytes and the time of recording. It does not require `plan.md`.

#### Scenario: Exploration-only draft
- **WHEN** a plan directory holds only `exploration.md` and exploration activity is recorded
- **THEN** `metadata.json` is created with an `exploration` entry and an empty `proposalRevisions` array

#### Scenario: Exploration revised
- **WHEN** `exploration.md` is edited and exploration activity is recorded again
- **THEN** the `exploration` entry holds the new digest and time, and `updatedAt` advances

#### Scenario: No exploration document
- **WHEN** exploration activity is recorded and `exploration.md` does not exist
- **THEN** the command fails as invalid input with the code `plan.exploration_missing` and writes nothing

### Requirement: Proposal revision activity
Recording proposal activity SHALL require the plan to validate, and SHALL append an entry holding the plan revision, the approval digest, the digest version and the time of recording whenever the revision or digest differs from the last entry. Entries are never changed or removed. A plan revision lower than the last recorded one SHALL be rejected.

#### Scenario: First proposal
- **WHEN** proposal activity is recorded for a valid plan with revision 1
- **THEN** `proposalRevisions` holds one entry with revision 1 and the digest that `plan validate` reports

#### Scenario: Revised proposal
- **WHEN** the plan is edited, its revision raised to 2, and proposal activity is recorded again
- **THEN** a second entry with revision 2 and the new digest is appended and the first entry is unchanged

#### Scenario: Content changed under the same revision
- **WHEN** the plan content changes while its revision stays 1 and proposal activity is recorded again
- **THEN** a second entry with revision 1 and the new digest is appended

#### Scenario: Checkbox-only change
- **WHEN** only item completion markers changed since the last record
- **THEN** nothing is appended and the file is not rewritten

#### Scenario: Invalid plan
- **WHEN** proposal activity is recorded for a plan with validation errors
- **THEN** the command fails as invalid input with the code `plan.invalid`, lists the diagnostics on stderr and writes nothing

#### Scenario: Revision lowered
- **WHEN** the last recorded revision is 3 and the plan now declares revision 2
- **THEN** the command fails as invalid input with the code `metadata.revision_regressed` and writes nothing

### Requirement: Completion record
The `completion` member SHALL be written at most once, with the completion time, the accepted approval digest, its digest version and the plan-relative path of the final report. Once it is set, the metadata is final: no later activity can be recorded and no member changes.

#### Scenario: Recording completion
- **WHEN** completion is recorded for metadata without a completion record
- **THEN** `completion` holds the given digest, digest version and report path, `completedAt` and `updatedAt` equal the time of recording, and `createdAt` and all earlier entries are unchanged

#### Scenario: Completion recorded twice
- **WHEN** completion is recorded for metadata that already has a completion record
- **THEN** the operation fails as blocked with the code `metadata.completed` and nothing changes

#### Scenario: Activity after completion
- **WHEN** exploration or proposal activity is recorded for a plan whose metadata has a completion record
- **THEN** the command fails as blocked with exit code 3 and the code `metadata.completed`, and the file is byte-identical

#### Scenario: Report path outside the plan directory
- **WHEN** completion is recorded with the report path `../report.md` or an absolute path
- **THEN** the operation fails as invalid input and nothing is written

### Requirement: Metadata is not an approval input
`metadata.json` SHALL NOT be part of the approval digest and SHALL NOT affect plan validity.

#### Scenario: Digest unaffected
- **WHEN** activity is recorded for a valid plan
- **THEN** the digest reported by `plan validate` is the same before and after

### Requirement: Plan record command
`sinsekvo plan record <plan-id> --activity exploration|proposal [--json]` SHALL record the named activity for `sinsekvo/plans/<plan-id>/` and report whether anything changed. It is the only command that creates or updates `metadata.json` in this capability, it changes no other file, it replaces the file atomically, and it runs under the repository lock, so it requires an initialized repository.

#### Scenario: Structured output
- **WHEN** the command succeeds with `--json`
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `activity`, `changed`, `path` and the resulting `metadata` document

#### Scenario: Text output
- **WHEN** the command succeeds without `--json`
- **THEN** it prints one line that states the activity, the plan and whether it was recorded or already up to date

#### Scenario: Only metadata changes
- **WHEN** the command records an activity
- **THEN** `metadata.json` is the only file in the repository that was created or changed

#### Scenario: Unknown activity or plan
- **WHEN** `--activity` is omitted or has another value, the plan identifier is unsafe, or the plan directory does not exist
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Metadata linked outside the plan directory
- **WHEN** `metadata.json` is a symbolic link to a file outside the plan directory
- **THEN** the command exits with code 2 with the code `plan.companion.escapes` and the link target is neither read nor written

#### Scenario: Lock held by a run
- **WHEN** an execution run holds the repository lock
- **THEN** the command exits with code 5 and `metadata.json` is unchanged

#### Scenario: Repository not initialized
- **WHEN** the repository has no `sinsekvo/.runtime/` directory
- **THEN** the command exits with code 4 and the code `project.not_initialized`, and creates nothing

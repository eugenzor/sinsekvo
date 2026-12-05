# initiative-archive Specification

## Purpose

Defines how a finished initiative is closed: the `archive` command that moves a plan with confirmed final acceptance to `sinsekvo/archive/`, the archived status that keeps Apply from reopening it, recovery of an interrupted move, and the automatic archive policy.

## Requirements

### Requirement: Archive command
`sinsekvo archive <plan-id> [--json]` SHALL move the directory `sinsekvo/plans/<plan-id>/` to `sinsekvo/archive/YYYY-MM-DD-<plan-id>/`, where the date is the local date of archival, and report the plan ID, the status `archived`, the archive path, the archival time and whether anything changed.

#### Scenario: Completed plan archived
- **WHEN** `archive demo --json` is run on 5 December 2026 for a plan with confirmed final acceptance
- **THEN** it exits with code 0, `sinsekvo/plans/demo/` no longer exists, `sinsekvo/archive/2026-12-05-demo/` exists, and stdout holds `planId`, `status` `archived`, `archivePath`, `archivedAt` and `changed` true

#### Scenario: Unknown plan
- **WHEN** no plan with that ID exists in `sinsekvo/plans/` or `sinsekvo/archive/`
- **THEN** the command exits with code 2 and the code `plan.not_found`

### Requirement: Only confirmed final acceptance is archived
`archive` SHALL refuse with exit code 3 and the code `archive.not_completed`, moving nothing, unless the plan's completion is confirmed by reconciliation. Findings that recovery can repair are repaired first under the same lock; any finding that remains is named in the refusal.

#### Scenario: Incomplete plan
- **WHEN** one item of the plan is not completed
- **THEN** the command exits with code 3 and the plan directory is unchanged

#### Scenario: Blocked final verification
- **WHEN** every item is archived and checked and the final verification failed
- **THEN** the command exits with code 3 and the plan directory is unchanged

#### Scenario: Never approved plan
- **WHEN** the plan was never approved
- **THEN** the command exits with code 3

#### Scenario: Completed plan with a removed checkmark
- **WHEN** a completed plan had one box unchecked by hand
- **THEN** the box is restored under the lock and the plan is archived with every box checked

#### Scenario: Completed plan with a contradicted item
- **WHEN** the OpenSpec archive of one completed item was deleted
- **THEN** the command exits with code 3 naming `item.completion_contradicted` and nothing is moved

### Requirement: Archive preserves the plan and leaves OpenSpec untouched
The archived directory SHALL hold every file of the plan directory byte for byte, including `plan.md` with its checkmarks, `proposal.md`, `exploration.md`, `metadata.json` and `report.md`. `archive` MUST NOT change any file under the OpenSpec root, and it keeps the plan's runtime directory.

#### Scenario: Content preserved
- **WHEN** a completed plan is archived
- **THEN** every file of the former plan directory exists under the archive path with identical bytes, every item box is still checked, and the tree under `openspec/` is byte-identical to before

#### Scenario: Runtime evidence kept
- **WHEN** a plan is archived
- **THEN** `sinsekvo/.runtime/<plan-id>/` still holds its state, events, evidence and intents

### Requirement: Archive runs under the lock
`archive` SHALL hold a `command` lock from its checks to the end of the move and remove it before it exits. While any other lock exists it exits with code 5 and moves nothing.

#### Scenario: Run still active
- **WHEN** a run holds the lock and `archive` is invoked
- **THEN** it exits with code 5 and the plan directory is unchanged

#### Scenario: Lock released
- **WHEN** `archive` succeeds or is refused after taking the lock
- **THEN** no lock file exists afterwards

### Requirement: Collision detection
`archive` SHALL refuse with exit code 3 and the code `archive.collision`, moving and recording nothing, when its destination already exists or another directory in `sinsekvo/archive/` already carries the plan ID, unless that directory is the destination of this plan's own interrupted move.

#### Scenario: Destination exists
- **WHEN** `sinsekvo/archive/2026-12-05-demo/` already exists and plan `demo` is archived on that day
- **THEN** the command exits with code 3, both directories are unchanged, and the plan's status is still `completed`

#### Scenario: Same plan ID archived earlier
- **WHEN** `sinsekvo/archive/2026-11-01-demo/` exists
- **THEN** the command exits with code 3 naming that directory

### Requirement: Archived status
Before it moves the directory, `archive` SHALL record the status `archived` with the archive path and time in `state.json` and append the event `plan.archived`. An archived plan is terminal: `run start` reports it without starting a run, `plan approve` and `run transition` refuse it, and nothing reopens it.

#### Scenario: Apply on an archived plan
- **WHEN** `run start` is invoked for an archived plan
- **THEN** it exits with code 0, reports the status `archived` with the archive path and no run ID, and no file or timestamp changes

#### Scenario: Plan ID reused
- **WHEN** a new directory `sinsekvo/plans/demo/` is created after plan `demo` was archived
- **THEN** `plan approve demo` exits with code 3 and the code `plan.archived`

#### Scenario: Repeated archive
- **WHEN** `archive` is invoked again for an archived plan
- **THEN** it exits with code 0, reports the existing archive path with `changed` false, and changes nothing

### Requirement: Recovery from an interrupted move
`archive` SHALL write an intent record naming the source and the destination before it changes the state. When the process ends at any later point, a repeated `archive`, `run recover` or `run start` SHALL finish the move to the recorded destination, also on a later day, and the result equals an uninterrupted archive.

#### Scenario: Killed before the move
- **WHEN** the process ends after the state recorded `archived` and before the directory was moved, and `archive` is invoked again
- **THEN** the directory is moved to the destination the intent names and the command reports `changed` true

#### Scenario: Killed after the intent
- **WHEN** the process ends after the intent record was written and before the state changed
- **THEN** a repeated `archive` adopts the record and completes

#### Scenario: Both directories exist after an interruption
- **WHEN** the intent's destination and the plan directory both exist
- **THEN** the command exits with code 3 and the code `archive.collision` and changes nothing

### Requirement: Archive without runtime state
On a machine without runtime state for the plan, `archive` SHALL archive a plan whose completion is confirmed by its completion record, its checked boxes and its OpenSpec archives, and refuse every other plan with `archive.not_completed`.

#### Scenario: New clone of a completed plan
- **WHEN** a completed plan is archived in a clone that has no `sinsekvo/.runtime/<plan-id>/`
- **THEN** the directory is moved and no runtime directory is created for the plan

### Requirement: Automatic archive policy
When `execution.archive_plan_automatically` is true, final acceptance SHALL archive the plan in the same command, after the completion record is written, under the run's lock. When it is false, a plan is archived only by `sinsekvo archive`. A completed plan that the enabled policy has not archived yet is reported as `archive.policy_pending` and archived by the next recovery.

#### Scenario: Policy enabled
- **WHEN** the final stage passes with the policy enabled
- **THEN** the plan directory is in `sinsekvo/archive/`, the status is `archived`, `run next` reports the plan as completed with its archive path, and `run release` still ends the run

#### Scenario: Policy disabled
- **WHEN** the final stage passes with the default configuration
- **THEN** the plan directory stays in `sinsekvo/plans/` and `list` shows it as complete

#### Scenario: Killed between acceptance and automatic archive
- **WHEN** the process ends after the completion record was written and before the archive, and `run start` is invoked again
- **THEN** the plan is archived and `run start` reports the status `archived`

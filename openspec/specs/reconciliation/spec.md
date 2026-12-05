# reconciliation Specification

## Purpose

Defines how Sinsekvo compares what a plan's records claim with what the repository holds, how every difference is classified with a stable code and a required action, and the read-only `run reconcile` command that reports the result.

## Requirements

### Requirement: Read-only comparison of records and repository
Reconciliation SHALL compare the canonical plan, its approval, `state.json`, the event log, intent records, evidence files, the completion checkboxes, `metadata.json`, the repository lock and the OpenSpec changes and archives on disk. It MUST NOT write a file, take a lock or start the OpenSpec executable.

#### Scenario: Nothing is written
- **WHEN** a plan with drift is reconciled
- **THEN** every file of the repository, including the runtime directory, is byte-identical afterwards and no lock file exists that did not exist before

#### Scenario: OpenSpec executable absent
- **WHEN** the OpenSpec executable is not on the search path and a plan is reconciled
- **THEN** the findings are reported from the directories on disk

### Requirement: Findings carry a code and a required action
Every difference SHALL be reported as a finding with a stable `code`, the `itemId` it concerns or null, a `message`, and exactly one `action`: `repair` (applied by `run recover` and `run start` under the lock), `confirm` (needs an explicit option, which the finding names), `review` (the plan must be reviewed and approved) or `resolve` (a human must change the repository). A code is never reused for another meaning.

#### Scenario: Consistent plan
- **WHEN** a plan whose records and repository agree is reconciled
- **THEN** the list of findings is empty

#### Scenario: Action per finding
- **WHEN** a completed item is unchecked and another item has an active and an archived copy of its change
- **THEN** the first finding has the action `repair` and the second the action `resolve`

### Requirement: Work in progress is not drift
An item that is not completed SHALL be classified from its persisted stage and the OpenSpec tree without a finding when they agree: `pending` when no change exists and the item is at Explore or at Propose before its change was created, and `in_progress` when the plan-owned change is active. Its change ID, stage and attempts are kept.

#### Scenario: Proposal not started
- **WHEN** an item is at Explore and no OpenSpec change with its change ID exists
- **THEN** the item is classified `pending` and no finding concerns it

#### Scenario: Plan-owned active change
- **WHEN** an item is at Apply with an open attempt and its owned change is active with some tasks checked
- **THEN** the item is classified `in_progress` with the same change ID, stage and attempt, and no finding concerns it

#### Scenario: Change not created before the interruption
- **WHEN** an item's Propose attempt is open and its change does not exist
- **THEN** the item is classified `pending` and no finding concerns it

### Requirement: Archive matching verifies the change, its artifacts and the spec updates
An archive directory SHALL count for an item only when it is the single directory named `YYYY-MM-DD-<change-id>`, the plan owns the change, the active change is absent, the directory did not exist when the Archive attempt recorded its intent, its content equals the content the item's passed verification judged, and the base specifications reflect its delta. Otherwise it is not a match.

#### Scenario: Archive before the checkpoint
- **WHEN** an item's Archive attempt is open, its change was archived by OpenSpec and the process ended before the transition
- **THEN** the finding `item.archived_unrecorded` with the action `repair` names the archive path

#### Scenario: Directory with a similar name
- **WHEN** the only archive directory is `2026-12-05-sv-demo-001-step-old` or `sv-demo-001-step` without a date
- **THEN** it is not a match for change `sv-demo-001-step`

#### Scenario: Archived content differs from the verified change
- **WHEN** a file of the single archive directory differs from the change the verification judged
- **THEN** the finding is `item.archive_unverified` with the action `resolve` and names the difference

#### Scenario: Spec updates not confirmed
- **WHEN** the base specification lacks a requirement that the archived delta adds
- **THEN** the finding is `item.archive_unverified` and names the capability and requirement

#### Scenario: Archive without a recorded intent or verification
- **WHEN** an item at Apply or Verify, or at Archive without an open attempt, has no active change and one archive of its change ID
- **THEN** the finding is `item.archive_unverified`

### Requirement: Active and archived copies block
When a change ID has an active change and at least one archive directory, reconciliation SHALL report `item.active_and_archived` with the action `resolve`, whether or not the item is completed.

#### Scenario: Both copies exist
- **WHEN** an item's change is active and `openspec/changes/archive/` holds a directory for the same change ID
- **THEN** the finding `item.active_and_archived` names both paths

### Requirement: Missing expected change blocks
When an item passed Propose, or is at Apply, Verify or Archive, and neither an active change nor an archive of its change ID exists, reconciliation SHALL report `item.change_missing` with the action `resolve`.

#### Scenario: Change deleted after creation
- **WHEN** an item is at Verify and its change directory was removed
- **THEN** the finding `item.change_missing` names the change ID

### Requirement: Duplicate archive matches block
When more than one archive directory carries an item's change ID, reconciliation SHALL report `item.archive_ambiguous` with the action `resolve` and MUST NOT treat any of them as the item's archive.

#### Scenario: Two archives of one change
- **WHEN** `2026-12-04-sv-demo-001-step` and `2026-12-05-sv-demo-001-step` both exist
- **THEN** the finding `item.archive_ambiguous` names both directories and the item is not counted as completed

### Requirement: Changed approved content needs review
When the plan's current digest differs from its recorded approval, reconciliation SHALL report `approval.digest_mismatch` with the action `review`; a state without a current approval yields `approval.missing`. A plan that does not validate yields `plan.invalid` with the action `resolve`. Checkbox states do not change the digest.

#### Scenario: Prompt edited after approval
- **WHEN** a byte of an approved prompt changed
- **THEN** the finding `approval.digest_mismatch` names the approved and the current digest

#### Scenario: Checkbox-only edit
- **WHEN** only a completion marker changed
- **THEN** no approval finding is reported

#### Scenario: Accepted plan edited after completion
- **WHEN** the plan of a completed plan is edited
- **THEN** the finding `approval.digest_mismatch` has the action `resolve`, the state stays `completed`, and no command invalidates or reopens it

### Requirement: Unchecked completed item
When the state records an item as completed, its archive and verification evidence are consistent and its box is unchecked, reconciliation SHALL report `plan.checkbox_missing` with the action `repair`.

#### Scenario: Process ended before the checkbox write
- **WHEN** the state records item `001` as completed, its archive is valid and its box is unchecked
- **THEN** the finding `plan.checkbox_missing` for item `001` has the action `repair`

### Requirement: Checked item without completion evidence
When an item's box is checked and the state does not record it as completed, reconciliation SHALL report `plan.checkbox_without_completion` with the action `resolve`, unless the item is reported as `item.archived_unrecorded`. The item is never classified as completed because of its box.

#### Scenario: Manually checked unfinished item
- **WHEN** pending item `002` is checked by hand
- **THEN** the finding `plan.checkbox_without_completion` names item `002`, and the item is still classified `pending`

### Requirement: Missing runtime state
When `state.json` is absent while the plan shows traces of execution (files in its runtime directory, a checked box or a completion record), reconciliation SHALL report `state.missing`: with the action `repair` when the state can be rebuilt from evidence, otherwise with the action `resolve` and the reasons. A state that cannot be read yields `state.invalid` with the action `resolve`. A plan without any trace is `proposed` and has no such finding.

#### Scenario: State file removed, evidence complete
- **WHEN** `state.json` is deleted while the event log, the intent records and the evidence of a plan with one completed item remain
- **THEN** the finding `state.missing` has the action `repair`

#### Scenario: Checked boxes without any runtime record
- **WHEN** a plan has checked boxes and no runtime directory
- **THEN** the finding `state.missing` has the action `resolve`, and no item is counted as completed

#### Scenario: Never approved
- **WHEN** a valid plan with unchecked boxes has no runtime directory
- **THEN** no `state.missing` finding is reported

### Requirement: Stale verification returns to Verify
When an item waits at Archive without an open attempt and its passed verification no longer matches (its evidence file changed or the fingerprint of the inputs differs), reconciliation SHALL report `verification.stale` with the action `repair`. The repair returns the item to Verify; an archive is never performed or accepted on stale evidence.

#### Scenario: Source edited after verification
- **WHEN** a source file changes after an item's Verify passed and before its Archive starts
- **THEN** the finding `verification.stale` names the changed part

### Requirement: Contradicted completion blocks
When the state records an item as completed and its archive path is missing, is not the single archive of its change ID, differs from the verified content, or its verification evidence file is missing or changed, reconciliation SHALL report `item.completion_contradicted` with the action `resolve`. The item is not counted as completed and is never offered for implementation again.

#### Scenario: Archive of a completed item removed
- **WHEN** the archive directory of completed item `001` is deleted
- **THEN** the finding `item.completion_contradicted` names item `001` and the missing path

### Requirement: Event log findings
Reconciliation SHALL report `events.missing` with the action `repair` when the log lacks exactly the event of the current state revision, and `events.inconsistent` with the action `resolve` for any other disagreement between the last event and the state.

#### Scenario: Event of the last transition missing
- **WHEN** the state is at revision 7 and the last line of the event log has revision 6
- **THEN** the finding `events.missing` has the action `repair`

#### Scenario: Event log ahead of the state
- **WHEN** the last event has a higher revision than the state
- **THEN** the finding `events.inconsistent` has the action `resolve`

### Requirement: Run, lock and provenance findings
Reconciliation SHALL report `run.interrupted` (`repair`) when the state records an active run that no lock with a live or ambiguous owner holds, `lock.abandoned` (`repair`) and `lock.ownership_ambiguous` (`confirm`) for a repository lock whose owner is inactive or ambiguous, and `provenance.changed` (`confirm`) when the current routing snapshot differs from the previous run's.

#### Scenario: Interrupted run
- **WHEN** the state records an active run and no lock file exists
- **THEN** the finding `run.interrupted` names the run ID

#### Scenario: Lock of a dead owner
- **WHEN** the lock's owner process no longer exists
- **THEN** the findings are `lock.abandoned` and `run.interrupted`, both with the action `repair`

#### Scenario: Lock without an owner process
- **WHEN** the active run's lock names no owner process
- **THEN** the finding `lock.ownership_ambiguous` has the action `confirm` and names the lock ID and the option `--take-over-lock`

#### Scenario: Routing changed since the previous run
- **WHEN** a paused plan's verification model was changed in `sinsekvo/config.yaml`
- **THEN** the finding `provenance.changed` names the stage, both models and the digest to pass to `--acknowledge-provenance`

### Requirement: Completion record findings
For a plan whose state is `completed`, reconciliation SHALL report `metadata.completion_missing` (`repair`) when `metadata.json` has no completion record, `metadata.completion_mismatch` (`resolve`) when the record's time or digest differs from the state, and `metadata.invalid` (`resolve`) when the file cannot be read as metadata.

#### Scenario: Completion record missing
- **WHEN** the state is `completed` and `metadata.json` has no completion record
- **THEN** the finding `metadata.completion_missing` has the action `repair`

#### Scenario: Completion record contradicts the state
- **WHEN** the record's `completedAt` differs from the state's
- **THEN** the finding `metadata.completion_mismatch` has the action `resolve`

### Requirement: Verified completion
An item SHALL count as verified completed only when the state records it as completed, its archive is consistent and its box is checked. A plan's completion SHALL be `confirmed` only when every item is verified completed and final acceptance is recorded in the state and in a matching completion record, or, without any runtime record, when a completion record matches the plan's digest, every box is checked and every item has exactly one archive and no active change.

#### Scenario: Unverified checkmark is not counted
- **WHEN** two of four items are completed with evidence and a third is only checked by hand
- **THEN** the verified count is 2 of 4

#### Scenario: All boxes checked, final verification failed
- **WHEN** every item is verified completed and the final stage is blocked
- **THEN** the plan's completion is not `confirmed`

#### Scenario: New clone of a completed plan
- **WHEN** a plan has no runtime directory, its `metadata.json` holds a completion record with the plan's current digest, every box is checked and every change is archived exactly once
- **THEN** the plan's completion is `confirmed` with the recorded completion time

### Requirement: Run reconcile command
`sinsekvo run reconcile <plan-id> [--json]` SHALL print the reconciliation of the plan: its derived status, the persisted status and state revision, the approval comparison, each item with its persisted status and stage, its observed checkbox, active change and archives and its classification, the findings, and the verified count. It exits with code 0 whenever it can report, with or without findings, and with code 2 when no plan with that ID exists.

#### Scenario: Structured report
- **WHEN** `run reconcile demo --json` is run for a plan with a missing checkmark
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `status`, `persistedStatus`, `stateRevision`, `approval`, `items`, `findings` and `summary`, the finding `plan.checkbox_missing` carries `action` `repair`, and the exit code is 0

#### Scenario: Text report
- **WHEN** the command is run without `--json` for a plan with findings
- **THEN** it prints one line per finding with its code, action, item and message

#### Scenario: Read-only during a run
- **WHEN** the command is run while a run of the plan holds the lock
- **THEN** it exits with code 0 and no file changed

#### Scenario: Unknown plan
- **WHEN** neither `sinsekvo/plans/<plan-id>/` nor an archive of that plan exists
- **THEN** the command exits with code 2 and the code `plan.not_found`

# run-recovery Specification

## Purpose

Defines the repairs Sinsekvo applies on its own after an interrupted execution, the `run recover` command that applies them under the lock, the evidence a repair needs, and the guarantee that work continues correctly after a crash in any window.

## Requirements

### Requirement: Run recover command
`sinsekvo run recover <plan-id> [--run-id <id> --run-token <token>] [--take-over-lock <lock-id>] [--json]` SHALL reconcile the plan, apply every finding whose action is `repair`, and report the repairs it applied and the findings that remain. It exits with code 0 when no finding with the action `resolve` remains and with code 3 otherwise, printing the same report in both cases.

#### Scenario: Structured report
- **WHEN** `run recover demo --json` repairs a missing checkmark
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `status`, `stateRevision`, `repairs` holding one entry with the code `plan.checkbox_missing` and its item ID, an empty `findings` array and `blocked` false, and the exit code is 0

#### Scenario: Nothing to repair
- **WHEN** the command is run for a consistent plan
- **THEN** it exits with code 0, `repairs` is empty, and every file except the lock, which is absent again, is byte-identical

#### Scenario: Repeated recovery
- **WHEN** the command is run twice after one crash
- **THEN** the second run reports no repair and changes no file

#### Scenario: Unknown plan
- **WHEN** no plan with that ID exists
- **THEN** the command exits with code 2

### Requirement: Recovery runs under the lock
Without run credentials, `run recover` SHALL hold a `command` lock while it works and remove it before it exits. With `--run-id` and `--run-token` (or `SINSEKVO_RUN_TOKEN`) of the active run it SHALL work under that run's lock and leave the run active. Any other lock holder stops it with exit code 5 before anything is written.

#### Scenario: Another run holds the lock
- **WHEN** a live run holds the lock and `run recover` is invoked without that run's credentials
- **THEN** it exits with code 5 and writes nothing

#### Scenario: Recovery by the active run
- **WHEN** completed item `001` is unchecked by hand during a run and the run's owner invokes `run recover` with its run ID and token
- **THEN** the box of item `001` is checked again, the run is still active with the same lock, and `run next` offers the next stage

#### Scenario: Wrong token
- **WHEN** the run ID is presented with a wrong token
- **THEN** the command exits with code 5 and the code `lock.not_owner` and writes nothing

### Requirement: Blocking findings are never repaired
`run recover` and `run start` MUST NOT change anything for a finding with the action `resolve`, and MUST stop with exit code 3 after applying the safe repairs. This covers a checked item without completion evidence, active and archived copies of one change, a missing expected change, unknown or duplicate archive matches, a contradicted completion and an inconsistent event log.

#### Scenario: Checkmark without evidence
- **WHEN** pending item `002` is checked by hand and `run recover` is run
- **THEN** it exits with code 3 naming `plan.checkbox_without_completion`, the box is left checked, the item stays `pending` in the state, and no stage of it is skipped later

#### Scenario: Active and archived copies
- **WHEN** an item's change exists both active and archived
- **THEN** the command exits with code 3 naming `item.active_and_archived` and neither directory is changed

#### Scenario: Missing expected change
- **WHEN** an item at Apply has neither an active change nor an archive
- **THEN** the command exits with code 3 naming `item.change_missing` and no change is created

#### Scenario: Duplicate archive matches
- **WHEN** two archive directories carry an item's change ID
- **THEN** the command exits with code 3 naming `item.archive_ambiguous` and the item is not completed

#### Scenario: Safe repairs next to a blocking finding
- **WHEN** item `001` lacks its checkmark and item `002` has active and archived copies
- **THEN** the box of item `001` is checked, the report lists that repair and the finding for item `002`, and the exit code is 3

### Requirement: Bookkeeping after an archive is finished without repeating work
When an item's Archive attempt is open and its archive matches (`item.archived_unrecorded`), recovery SHALL record the completion exactly as a passed Archive transition does: completion intent, state, `item.completed` event, then the checkbox. It MUST NOT run or request Apply, Verify or Archive for that item again.

#### Scenario: Interrupted after archive, before the state update
- **WHEN** the session ends after OpenSpec archived the change of item `001` and before the Archive transition, and `run start` is invoked again
- **THEN** item `001` is `completed` with the archive path and the earlier verification evidence, its box is checked, exactly one archive of its change exists, and `run next` offers item `002`

#### Scenario: Verification evidence no longer matches
- **WHEN** the same interruption is followed by an edit of the archived change
- **THEN** recovery leaves the item at Archive and exits with code 3 naming `item.archive_unverified`

### Requirement: Bookkeeping after final acceptance is finished without repeating verification
When the final attempt is open and the final completion intent exists for the approved digest (`plan.acceptance_unrecorded`), recovery SHALL complete the plan from the recorded evidence if the evidence file and `report.md` still have the recorded digests and the final gate still holds: state, `plan.completed` event, then the completion record. Otherwise the final stage stays open.

#### Scenario: Killed after the final intent, before the state update
- **WHEN** the process ends after the final completion intent was written and before the state changed, and `run start` is invoked again
- **THEN** the plan is `completed` with the recorded final evidence, `metadata.json` holds the completion record with the same `completedAt`, and the final stage has exactly one attempt

#### Scenario: Report changed after the interruption
- **WHEN** `report.md` was edited after the same interruption
- **THEN** recovery does not complete the plan and `run next` offers the final stage with its attempt still open

### Requirement: Missing and removed checkmarks are restored
For `plan.checkbox_missing`, recovery SHALL re-validate the plan against its approval and set only that item's marker to `x`, changing one byte. It MUST NOT change the state revision, any timestamp, or any attempt of the item.

#### Scenario: Process killed after the checkpoint, before the checkbox write
- **WHEN** the process ends after `item.completed` was persisted and before the marker was written, and `run start` is invoked again
- **THEN** the box is checked, `plan.md` differs from before in exactly that byte, the item has no new attempt and its change is archived once

#### Scenario: Manually unchecked completed item
- **WHEN** the box of completed item `001` is unchecked by hand and `run recover` is run
- **THEN** the box is checked again, `state.json` is byte-identical, and item `001` is never offered by `run next`

### Requirement: Interrupted run is ended
When the state records an active run that no live lock holds and recovery holds the lock, it SHALL end that run with the event `run.interrupted` and the end reason `interrupted`, set a `running` plan to `paused`, and keep every item, attempt and checkpoint.

#### Scenario: Session died mid-item
- **WHEN** the owner process of a run that is at Apply of item `002` is gone and `run recover` is run
- **THEN** the run is recorded as ended with the reason `interrupted`, the status is `paused`, item `002` is still `running` at `apply` with its open attempt, and no lock exists

### Requirement: Missing state is rebuilt only from evidence
When `state.json` is absent, recovery SHALL rebuild it only if the event log proves an approval of the plan's current digest and every item is either completed with a completion intent, a single matching archive and unchanged passed verification evidence, or untouched, or started with a recorded intent for its plan-owned change. Otherwise it MUST write nothing and exit with code 3.

#### Scenario: Rebuild after the state file is lost
- **WHEN** `state.json` of a plan with completed item `001` and item `002` at Apply is deleted and `run recover` is run
- **THEN** a new `state.json` records the approval from the event log, item `001` as completed with its archive path and verification evidence, item `002` as owning its change with its earlier attempts recorded as `interrupted`, the event `state.reconstructed` is appended, and a later `run start` offers item `002` at Explore with a new attempt number without repeating item `001`

#### Scenario: Approval cannot be proven
- **WHEN** the event log is missing too, or its last approval names another digest
- **THEN** the command exits with code 3 naming `state.missing` and no state is written

#### Scenario: Archive without completion evidence
- **WHEN** the state is missing and an item's change is archived without a completion intent
- **THEN** the command exits with code 3 and no state is written

### Requirement: Rebuilt attempts are interrupted
A rebuilt state SHALL NOT invent attempt outcomes. Each attempt of an unfinished item that a `stage.started` event shows SHALL be restored with the result `interrupted`, so that attempt numbers and intent record names stay unique and no attempt budget is consumed.

#### Scenario: Started item after a rebuild
- **WHEN** item `002` had Explore, Propose and Apply attempt 1 started before `state.json` was lost and the state is rebuilt
- **THEN** item `002` holds those three attempts with the result `interrupted`, and the next Explore attempt is number 2

### Requirement: Stale verification and missing completion record
For `verification.stale` recovery SHALL return the item to Verify and clear its verification, as the Archive entry gate does. For `metadata.completion_missing` it SHALL write the completion record with the state's completion time, the approved digest and the report path `report.md`, creating `metadata.json` when it is absent.

#### Scenario: Stale verification
- **WHEN** a source file changed after Verify passed and `run recover` is run
- **THEN** the item is `running` at `verify` without a verification record and no Archive attempt exists

#### Scenario: Process killed before the completion record
- **WHEN** the process ends after `plan.completed` was persisted and before `metadata.json` was written, and `run start` is invoked again
- **THEN** the completion record holds the state's `completedAt`, and the state's `completedAt` and `updatedAt` are unchanged

### Requirement: Changed approved content stops recovery
When recovery finds that the plan's digest differs from its approval, it SHALL invalidate the approval like every other command, exit with code 6, and apply no repair that depends on the plan.

#### Scenario: Prompt edited before recovery
- **WHEN** an approved prompt was edited and `run recover` is run for a plan with a missing checkmark
- **THEN** the command exits with code 6, the status is `proposed`, and the box is not changed

### Requirement: Continuation after a crash in any window
After a process ends before or after any upstream operation of a stage worker, or between any two of the writes of a command (lock, intent record, state, event, checkbox, completion record, archive move), the next `run start` SHALL reach a consistent state and continue from the last verified checkpoint. No change is created twice, no change is archived twice, no completed item is implemented again, and the event log holds exactly one event per state revision.

#### Scenario: Interrupted before an upstream operation
- **WHEN** the session ends after a Propose, Apply or Archive attempt was started and before its worker changed anything, and Apply is invoked again
- **THEN** `run next` offers the same stage with its attempt still open, and the plan completes with each change created and archived once

#### Scenario: Interrupted after an upstream operation
- **WHEN** the session ends after the worker created the change, implemented it or archived it, and before the closing transition
- **THEN** the next `run start` reuses the change, completes an archived item by recovery, and the plan completes with each change created and archived once

#### Scenario: Killed between state write and event append
- **WHEN** a transition's process ends after `state.json` was replaced and before its event was appended
- **THEN** `state.json` still validates, the next mutating command appends the missing event first, and the log then has one event per revision

#### Scenario: Killed between intent and state
- **WHEN** a transition's process ends after its intent record was written and before the state changed
- **THEN** repeating the transition adopts the record and succeeds

#### Scenario: Owned uncommitted changes
- **WHEN** Apply is invoked again after an interruption while the worktree holds the uncommitted changes of the item in progress
- **THEN** `run start` does not refuse the worktree, the same change continues, and no completed item is repeated

# run-session Specification

## Purpose

Defines how an execution run of an approved plan is started or continued, kept alive, paused and released, including preflight, the dirty-worktree baseline and the routing snapshot that every stage attempt is measured against.

## Requirements

### Requirement: Run start command
`sinsekvo run start <plan-id> [--approve-baseline] [--json]` SHALL start a run of an approved plan, or continue it when progress exists: it acquires the repository lock as a run lock, sets the status to `running`, records the run in `run` and `runs`, appends a `run.started` event, and prints the run ID, run token, state revision, status, configuration digest, routing, baseline and whether progress was resumed.

#### Scenario: First start
- **WHEN** `run start --json` is invoked for an approved plan on a clean worktree
- **THEN** it exits with code 0, stdout holds `runId`, `runToken`, `stateRevision`, `status` `running`, `configDigest`, `routing`, `baseline` and `resumed` false, and the lock names the new run

#### Scenario: Competing runner
- **WHEN** the lock is held by another run
- **THEN** `run start` exits with code 5 and changes nothing

### Requirement: Preflight through the doctor registry
`run start` SHALL run every registered doctor check for execution before it acquires the lock. Any finding of severity `error` MUST stop it with exit code 4, list the findings on stderr and leave the repository unchanged.

#### Scenario: Unsupported OpenSpec
- **WHEN** the OpenSpec executable reports an unsupported version
- **THEN** `run start` exits with code 4, names the finding, and no lock or runtime file is created or changed

#### Scenario: Missing workflow skill
- **WHEN** a required OpenSpec workflow skill is not installed
- **THEN** `run start` exits with code 4

### Requirement: Approval is required to run
`run start` SHALL refuse with exit code 6 a plan that has no approval (`approval.missing`) or whose current digest differs from its approval (`approval.digest_mismatch`), recording the invalidation in the second case. A plan that was never approved has no runtime state and nothing is created for it.

#### Scenario: Never approved
- **WHEN** `run start` is invoked for a valid plan that was never approved
- **THEN** it exits with code 6 and no runtime file or lock exists afterwards

#### Scenario: Invalid plan
- **WHEN** the approved plan no longer validates
- **THEN** `run start` exits with code 2, lists the diagnostics and releases the lock

### Requirement: Dirty-worktree rule at initial start
On the first start of a plan, Sinsekvo SHALL list uncommitted changes outside the plan's own directory and `sinsekvo/.runtime/`, including untracked files that Git does not ignore. When there are any, it MUST refuse with exit code 3 and the code `worktree.dirty`, naming the paths, unless `--approve-baseline` is given or `execution.allow_dirty_worktree` is true; then it records them as the baseline.

#### Scenario: Dirty worktree is blocked
- **WHEN** a tracked file is modified, the plan was never started, and `run start` is invoked without `--approve-baseline`
- **THEN** it exits with code 3, lists the modified path, writes nothing and leaves no lock

#### Scenario: Explicit baseline approval
- **WHEN** the same start is repeated with `--approve-baseline`
- **THEN** it exits with code 0 and `baseline` records `clean` false, the approval source `flag`, the time and every listed path with its Git status

#### Scenario: Configured permission
- **WHEN** `execution.allow_dirty_worktree` is true and the worktree is dirty
- **THEN** the start proceeds and the baseline records the approval source `config`

#### Scenario: Clean worktree
- **WHEN** the worktree has no changes outside the plan directory
- **THEN** the baseline records `clean` true

#### Scenario: Continuation with owned changes
- **WHEN** a plan that has a recorded baseline is started again while the worktree holds uncommitted changes
- **THEN** the dirty-worktree rule is not applied

### Requirement: Routing snapshot
`run start` SHALL persist in the run record the configuration digest and, for every stage, the resolved worker, model and effort. Stage dispatch and provenance use this snapshot. Starting a stage after the configuration digest changed during the run MUST be refused with exit code 3 and the code `config.changed_during_run`.

#### Scenario: Snapshot recorded
- **WHEN** a run starts with the default configuration
- **THEN** the run record maps explore and propose to fable/high, apply and archive to opus/medium and verify to fable/high, with the configuration digest that `doctor` reports

#### Scenario: Configuration edited mid-run
- **WHEN** `sinsekvo/config.yaml` is changed after `run start` and a stage is then started
- **THEN** the transition exits with code 3 and the state is unchanged

### Requirement: Start never resets progress
`run start` MUST NOT reset or remove item records, completed items, attempts, checkpoints, approvals, the baseline or earlier run records. When progress exists, the output reports `resumed` true.

#### Scenario: Continue after pause
- **WHEN** a run is paused during item `002` and `run start` is invoked again
- **THEN** a new run ID is issued, item `001` is still completed, item `002` keeps its stage and attempts, `runs` holds both runs, and `resumed` is true

### Requirement: Terminal and blocked plans
`run start` on a completed plan SHALL report the existing completion with exit code 0 without acquiring the lock or writing anything. On a blocked plan it SHALL resume the blocked item or final stage only when the attempt budget for its stage is not exhausted; otherwise it exits with code 3 and the code `run.blocked` and keeps nothing locked.

#### Scenario: Completed plan
- **WHEN** `run start` is invoked for a completed plan
- **THEN** it exits with code 0, reports `completedAt`, and every runtime file is byte-identical

#### Scenario: Blocked with budget left
- **WHEN** an item was blocked by a `blocked` outcome on its first Apply attempt with two attempts allowed
- **THEN** `run start` sets the item to `running` at stage `apply` and the plan to `running`

#### Scenario: Blocker that needs a decision
- **WHEN** the target was blocked with `provenance.mismatch`, or by an Archive gate failure after the archive took place, under the current approval
- **THEN** `run start` exits with code 3 and the code `run.blocked`, and resumes the target only after a revised plan is approved

#### Scenario: Blocked with budget exhausted
- **WHEN** the blocked stage has used all allowed attempts under the current approval
- **THEN** `run start` exits with code 3, names the blocker, and no lock exists afterwards

### Requirement: Interrupted run without lock
`run start` SHALL refuse with exit code 3 and the code `run.interrupted` when the state records an active run but no lock exists, because ownership is ambiguous.

#### Scenario: Lock removed by hand
- **WHEN** the lock file of an active run was deleted and `run start` is invoked
- **THEN** it exits with code 3 and changes nothing

### Requirement: Heartbeat
`sinsekvo run heartbeat <plan-id> --run-id <id> --run-token <token> [--json]` SHALL update `heartbeatAt` in the lock of the presented run and change nothing else.

#### Scenario: Heartbeat of the owner
- **WHEN** the active run sends a heartbeat
- **THEN** the lock's `heartbeatAt` is the current time, and `state.json` and `events.jsonl` are byte-identical

### Requirement: Pause and release
`sinsekvo run pause` and `sinsekvo run release`, with the plan ID, run ID and run token, SHALL end the presented run, record `run.paused` or `run.released`, set a `running` plan to `paused`, keep a `blocked`, `completed` or `proposed` status, and remove the lock. Ending a run never completes or checks an item.

#### Scenario: Pause mid-item
- **WHEN** a run is paused while item `001` is at stage `apply`
- **THEN** the status is `paused`, item `001` is still running at `apply` and unchecked in `plan.md`, and no lock exists

#### Scenario: Release after a blocker
- **WHEN** a run whose plan is blocked is released
- **THEN** the status stays `blocked` and no lock exists

#### Scenario: Continue after release
- **WHEN** `run start` is invoked after a release
- **THEN** a new run starts from the persisted progress

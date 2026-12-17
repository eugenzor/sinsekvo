# run-session Specification

## Purpose

Defines how an execution run of an approved plan is started or continued, kept alive, paused and released, including preflight, the dirty-worktree baseline and the routing snapshot that every stage attempt is measured against.

## Requirements

### Requirement: Run start command
`sinsekvo run start <plan-id> [--approve-baseline] [--owner-pid <pid>] [--take-over-lock <lock-id>] [--acknowledge-provenance <digest>] [--json]` SHALL start a run of an approved plan, or continue it when progress exists: it acquires the run lock, reconciles the plan, sets the status to `running`, records the run in `run` and `runs`, appends `run.started`, and prints the run ID and token, the state revision, the routing snapshot and what it recovered.

#### Scenario: First start
- **WHEN** `run start --json` is invoked for an approved plan on a clean worktree
- **THEN** it exits with code 0, stdout holds `runId`, `runToken`, `stateRevision`, `status` `running`, `configDigest`, `provenanceDigest`, `routing`, `baseline`, `resumed` false and an empty `repairs` array, and the lock names the new run

#### Scenario: Competing runner
- **WHEN** the lock is held by another run whose owner is live
- **THEN** `run start` exits with code 5 and changes nothing

#### Scenario: Continuation reports its recovery
- **WHEN** `run start --json` continues a plan whose former run was interrupted and whose last completed item lacked its checkmark
- **THEN** stdout holds `resumed` true, `interruptedRun` with the former run ID, and `repairs` with the entry `plan.checkbox_missing`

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
`run start` SHALL persist in the run record the configuration digest, the digest of the managed asset manifest `sinsekvo/.installation.json`, the managed skill versions as `skillVersions` and, for every stage, the resolved worker, model and effort. Stage dispatch and provenance use this snapshot. Starting a stage after the configuration digest changed during the run MUST be refused with exit code 3 and the code `config.changed_during_run`.

#### Scenario: Snapshot recorded
- **WHEN** a run starts with the default configuration
- **THEN** the run record maps explore and propose to fable/high, apply to opus/medium, archive to sonnet/medium and verify to fable/high, with the configuration digest that `doctor` reports

#### Scenario: Configuration edited mid-run
- **WHEN** `sinsekvo/config.yaml` is changed after `run start` and a stage is then started
- **THEN** the transition exits with code 3 and the state is unchanged

#### Scenario: Asset manifest present
- **WHEN** a run starts in an initialized repository
- **THEN** the run record holds the SHA-256 of the manifest's bytes as `assetsDigest`

#### Scenario: Skill versions recorded
- **WHEN** the manifest records the skills `sinsekvo-apply` with version `2` and `sinsekvo-verify` with version `1` for the provider's adapter
- **THEN** the run record holds `skillVersions` with exactly those two names and versions, and `run start --json` reports the same member

#### Scenario: Bundle without skills
- **WHEN** the manifest records no skill
- **THEN** `skillVersions` is an empty object

### Requirement: Start never resets progress
`run start` MUST NOT reset or remove item records, completed items, attempts, checkpoints, approvals, the baseline or earlier run records. When progress exists, the output reports `resumed` true.

#### Scenario: Continue after pause
- **WHEN** a run is paused during item `002` and `run start` is invoked again
- **THEN** a new run ID is issued, item `001` is still completed, item `002` keeps its stage and attempts, `runs` holds both runs, and `resumed` is true

### Requirement: Terminal and blocked plans
`run start` on a completed or archived plan SHALL report the existing terminal result with exit code 0 from the plan's records alone, before preflight, without starting a run or changing any timestamp; it takes a lock only to finish bookkeeping that a crash left pending. On a blocked plan it SHALL resume the blocked item or final stage only when the attempt budget for its stage is not exhausted; otherwise it exits with code 3 and the code `run.blocked` and keeps nothing locked.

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

#### Scenario: Archived plan
- **WHEN** `run start` is invoked for a plan that was archived
- **THEN** it exits with code 0, reports the status `archived` with the archive path and no run ID, and no file changes

#### Scenario: Repeated start of a completed plan
- **WHEN** `run start` is invoked twice for a completed plan
- **THEN** both results are equal, no stage is run, and `completedAt` and `updatedAt` of the state and of `metadata.json` are unchanged

#### Scenario: All items completed, final acceptance pending
- **WHEN** `run start` is invoked after the last item was archived and before the final stage passed
- **THEN** a run starts, `run next` offers only the final stage, and no item has a new attempt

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

### Requirement: Owner process of a run
`run start --owner-pid <pid>` (or the environment variable `SINSEKVO_OWNER_PID`) SHALL record the long-lived process that drives the run, such as the agent session, as the lock's owner process. The process must exist when the run starts; otherwise the command exits with code 2 and writes nothing. Without the option the run has no owner process and its liveness is never guessed.

#### Scenario: Owner recorded
- **WHEN** `run start --owner-pid` names a running process
- **THEN** the lock records that process ID as `owner.pid`

#### Scenario: Owner process does not exist
- **WHEN** `--owner-pid` names a process ID that does not exist
- **THEN** the command exits with code 2 and no lock or state change is left

### Requirement: Reconciliation before work is selected
After it holds the lock and before it records the run, `run start` SHALL reconcile the plan, apply every repair, and stop with exit code 3, releasing the lock, when a finding with the action `resolve` remains; the error names the first such finding's code and lists them all on stderr. A run is never started over unreconciled state.

#### Scenario: Missing checkmark repaired at start
- **WHEN** the process ended after an item was recorded as completed and before its box was checked, and `run start` is invoked
- **THEN** the box is checked before the run is recorded and `run next` offers the next item

#### Scenario: Blocking finding at start
- **WHEN** an unfinished item was checked by hand and `run start` is invoked
- **THEN** it exits with code 3 and the code `plan.checkbox_without_completion`, no run is recorded and no lock exists afterwards

#### Scenario: Contradicted completion at start
- **WHEN** the archive of a completed item was removed and `run start` is invoked
- **THEN** it exits with code 3 and the code `item.completion_contradicted`, and the item is not offered for implementation

#### Scenario: Consistent plan
- **WHEN** records and repository agree
- **THEN** `run start` writes exactly one transition, `run.started`

### Requirement: Interrupted run is continued
When `run start` holds the lock and the state still records an earlier run as active, it SHALL end that run with the event `run.interrupted` and the end reason `interrupted`, and then continue the plan with a new run ID. Items, attempts, checkpoints and the approval are kept; an open attempt stays open and is offered again.

#### Scenario: Lock removed by hand
- **WHEN** the lock file of an active run was deleted and `run start` is invoked
- **THEN** it exits with code 0, the former run is recorded as ended with the reason `interrupted`, `runs` holds both runs, and the item in progress keeps its stage and open attempt

#### Scenario: Interrupted mid-Apply
- **WHEN** the owner process is gone while item `002` is at Apply with an open attempt, and `run start` is invoked
- **THEN** `run next` offers item `002`, stage `apply`, the same attempt number, already open, and item `001` is still completed

### Requirement: Changed provenance needs acknowledgement
When a plan with an earlier run is started and the configuration digest, the routing of any stage, the asset manifest digest or the version of any managed skill differs from that run's snapshot, `run start` SHALL refuse with exit code 3 and the code `provenance.changed`, naming each difference and the current provenance digest. `--acknowledge-provenance <digest>` with exactly that digest lets the run start. Earlier run records and attempts MUST NOT be changed.

#### Scenario: Model changed between runs
- **WHEN** the Apply model is changed in `sinsekvo/config.yaml` and the definitions are regenerated with `sinsekvo update` after a run was paused, and `run start` is invoked
- **THEN** it exits with code 3 and the code `provenance.changed`, names the stage with the old and new model and the digest to acknowledge, and no run is recorded and no lock remains

#### Scenario: Acknowledged change
- **WHEN** the start is repeated with `--acknowledge-provenance` and the named digest
- **THEN** a run starts whose record holds the new routing and the acknowledged previous digest, and the earlier run record and every earlier attempt's provenance are byte-identical in the state

#### Scenario: Acknowledgement of another digest
- **WHEN** `--acknowledge-provenance` names a digest that is not the current provenance digest
- **THEN** the command exits with code 3 and the code `provenance.changed`

#### Scenario: Unchanged configuration
- **WHEN** nothing changed since the previous run
- **THEN** the run starts without the option

#### Scenario: Skill version changed between runs
- **WHEN** a run was paused, the package was upgraded to a bundle with a newer `sinsekvo-apply` skill, `sinsekvo update` was run, and `run start` is invoked
- **THEN** it exits with code 3 and the code `provenance.changed` and names the skill with its old and new version; with the acknowledgement the new run record holds the new version and the earlier run record still holds the old one

### Requirement: Acknowledged change closes an open attempt
When a run starts under acknowledged changed provenance, an attempt that the earlier run left open SHALL be closed with the result `interrupted`, keeping its provenance, and the stage is offered as a new attempt under the new routing.

#### Scenario: Open attempt under old routing
- **WHEN** item `002` has an open Apply attempt 1 requested with `opus` and the run starts under an acknowledged change to `sonnet`
- **THEN** attempt 1 has the result `interrupted` with requested model `opus`, and `run next` offers Apply attempt 2, not open, with model `sonnet`

### Requirement: A run needs a synchronized installation
Because preflight runs the doctor registry, `run start` MUST refuse to start or continue a run, with exit code 4 and before it acquires the lock, while the managed assets are not synchronized, a detected host override conflicts with the configured routing, or a selected Codex adapter lacks its mappings. It names each finding and `sinsekvo update` where that resolves it.

#### Scenario: Stale definitions block a start
- **WHEN** the Apply model is changed in `config.yaml` after `init` and `run start` is invoked for an approved plan
- **THEN** it exits with code 4, names the stale definition and `sinsekvo update`, and no lock or runtime file is created or changed

#### Scenario: Start after update
- **WHEN** `sinsekvo update` has then regenerated the definitions and `run start` is invoked again
- **THEN** the run starts and its routing snapshot holds the new model

#### Scenario: Stale definitions block a continuation
- **WHEN** a run was paused, the effort of a stage is changed in `config.yaml`, and `run start` is invoked
- **THEN** it exits with code 4 naming the stale definition; after `sinsekvo update` it reports `provenance.changed`, and with the acknowledgement the run continues

#### Scenario: Missing definition
- **WHEN** a managed definition was deleted and `run start` is invoked
- **THEN** it exits with code 4 naming the missing definition

#### Scenario: Conflicting override
- **WHEN** `CLAUDE_CODE_EFFORT_LEVEL` is set to a value that differs from a configured stage effort and `run start` is invoked
- **THEN** it exits with code 4 naming the override, and no run is recorded

#### Scenario: Completed plan is still reported
- **WHEN** the installation is not synchronized and `run start` is invoked for a completed plan
- **THEN** it reports the terminal result with exit code 0, as before preflight

### Requirement: A failed verification resumes at Apply
When `run start` resumes an item that is blocked at `verify` and whose last Verify attempt was closed as `failed` by the verifier's verdict, it SHALL set the item to `running` at `apply` in a new round with no current verification, so that the findings are repaired before Verify runs again. An item whose last Verify attempt was closed as `blocked` or failed its gate resumes at `verify`.

#### Scenario: Re-approved plan after exhausted repairs
- **WHEN** an item was blocked at `verify` with `attempts.exhausted` after a failed verdict, a revised plan that leaves the item's definition unchanged is approved, and `run start` is invoked
- **THEN** `run next` offers the `apply` stage of that item, and its context names the failed verification evidence

#### Scenario: Blocked verdict
- **WHEN** the verifier closed Verify as `blocked` because a required check was unavailable, and `run start` is invoked with budget left
- **THEN** the item is `running` at `verify`

#### Scenario: Start reports the return
- **WHEN** `run start --json` resumes an item at `apply` in this way
- **THEN** the `run.started` event and the output name the item among the targets returned to Apply, and exactly one transition was written

### Requirement: A raised attempt limit applies to a blocked item
`run start` SHALL measure every budget against the `execution.max_attempts_per_stage` of the current configuration, so that a raised limit lets an item continue that was blocked with `attempts.exhausted` under a lower one. The changed configuration is acknowledged like any other provenance change.

#### Scenario: Limit raised from 2 to 4
- **WHEN** an item was blocked at `verify` with `attempts.exhausted` under a limit of 2, the limit is set to 4, and `run start` is invoked with the provenance acknowledgement
- **THEN** the run starts and the item is resumed

#### Scenario: Limit unchanged
- **WHEN** nothing changed since the block
- **THEN** `run start` exits with code 3 and the code `run.blocked`

### Requirement: The refusal of a blocked plan names the cause and the remedies
When `run start` refuses with `run.blocked`, the message SHALL name each target it cannot resume with its stage, blocker code and message. For a target whose budget is exhausted the remediation SHALL name both remedies: approving a revised plan, or raising `execution.max_attempts_per_stage` in `sinsekvo/config.yaml`. For a blocker that needs a decision it names only the approval of a revised plan.

#### Scenario: Budget exhausted
- **WHEN** `run start` refuses because the Verify budget of item `033` is exhausted
- **THEN** stderr names item `033`, the stage `verify` and the attempts used and allowed, and the remediation names the plan revision and `execution.max_attempts_per_stage`

#### Scenario: Provenance mismatch
- **WHEN** `run start` refuses because an item is blocked with `provenance.mismatch` under the current approval
- **THEN** the remediation does not name the attempt limit

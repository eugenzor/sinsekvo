# Spec Delta

## MODIFIED Requirements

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

### Requirement: Routing snapshot
`run start` SHALL persist in the run record the configuration digest, the digest of the managed asset manifest `sinsekvo/.installation.json` when that file exists, and, for every stage, the resolved worker, model and effort. Stage dispatch and provenance use this snapshot. Starting a stage after the configuration digest changed during the run MUST be refused with exit code 3 and the code `config.changed_during_run`.

#### Scenario: Snapshot recorded
- **WHEN** a run starts with the default configuration
- **THEN** the run record maps explore and propose to fable/high, apply and archive to opus/medium and verify to fable/high, with the configuration digest that `doctor` reports

#### Scenario: Configuration edited mid-run
- **WHEN** `sinsekvo/config.yaml` is changed after `run start` and a stage is then started
- **THEN** the transition exits with code 3 and the state is unchanged

#### Scenario: Asset manifest present
- **WHEN** `sinsekvo/.installation.json` exists at `run start`
- **THEN** the run record holds the SHA-256 of its bytes as `assetsDigest`, and null when the file does not exist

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

## ADDED Requirements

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
When a plan with an earlier run is started and the configuration digest, the routing of any stage or the asset manifest digest differs from that run's snapshot, `run start` SHALL refuse with exit code 3 and the code `provenance.changed`, naming each difference and the current provenance digest. `--acknowledge-provenance <digest>` with exactly that digest lets the run start. Earlier run records and attempts MUST NOT be changed.

#### Scenario: Model changed between runs
- **WHEN** the Apply model is changed in `sinsekvo/config.yaml` after a run was paused and `run start` is invoked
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

### Requirement: Acknowledged change closes an open attempt
When a run starts under acknowledged changed provenance, an attempt that the earlier run left open SHALL be closed with the result `interrupted`, keeping its provenance, and the stage is offered as a new attempt under the new routing.

#### Scenario: Open attempt under old routing
- **WHEN** item `002` has an open Apply attempt 1 requested with `opus` and the run starts under an acknowledged change to `sonnet`
- **THEN** attempt 1 has the result `interrupted` with requested model `opus`, and `run next` offers Apply attempt 2, not open, with model `sonnet`

## REMOVED Requirements

### Requirement: Interrupted run without lock
**Reason**: Refusing with `run.interrupted` left an interrupted plan without a continuation path. Reconciliation now ends the recorded run and continues, as specification section 6.3.1 requires.
**Migration**: Invoke `sinsekvo run start <plan-id>` again; see the requirement "Interrupted run is continued". A lock that still exists follows the ownership rules of the `repository-lock` capability.

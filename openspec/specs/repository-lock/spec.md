# repository-lock Specification

## Purpose

Defines the repository-scoped exclusive lock that serializes every Sinsekvo mutation, the run token that proves ownership of a run, and the heartbeat and ownership metadata that later recovery relies on.

## Requirements

### Requirement: Repository-scoped exclusive lock
Sinsekvo SHALL hold at most one lock per repository, the file `sinsekvo/.runtime/repository.lock`, created atomically so that two concurrent acquisitions can never both succeed and a reader never sees partial content. While it exists and is not taken over, every other acquisition for any plan of the repository fails with exit code 5 and, according to the liveness of its owner, the code `lock.held`, `lock.ownership_ambiguous` or `lock.abandoned`.

#### Scenario: Second runner for the same plan
- **WHEN** a run of plan `demo` whose owner process is alive holds the lock and `sinsekvo run start demo` is invoked again
- **THEN** the second invocation exits with code 5 and the code `lock.held`, names the holding run, its plan and its acquisition time, and the lock and `state.json` are byte-identical afterwards

#### Scenario: Runner for another plan
- **WHEN** a run of plan `demo` holds the lock and `sinsekvo run start other` is invoked
- **THEN** it exits with code 5 and nothing is written

#### Scenario: Concurrent acquisition
- **WHEN** several processes try to acquire the lock at the same time
- **THEN** exactly one succeeds and every other exits with code 5

#### Scenario: Abandoned lock met by a command that does not recover
- **WHEN** `plan approve` meets a lock whose owner is conclusively inactive
- **THEN** it exits with code 5 and the code `lock.abandoned`, advises `sinsekvo run recover`, and the lock is byte-identical afterwards

### Requirement: Ownership and heartbeat metadata
The lock file SHALL be a JSON object with `schemaVersion`, a unique `lockId`, `kind` (`run` or `command`), `planId`, the owning `command`, `runId` and the SHA-256 digest of the run token for a run lock, `createdByPid` (the process that created the lock), the owner's host name, user name and `pid` (the command's own process for a `command` lock, the process named with `--owner-pid` or null for a run lock), `acquiredAt` and `heartbeatAt`. The run token itself MUST NOT be stored.

#### Scenario: Run lock content
- **WHEN** `run start` acquires the lock
- **THEN** the lock records kind `run`, the plan, the run ID, a `sha256:` token digest, host, user and equal `acquiredAt` and `heartbeatAt`, and does not contain the token

#### Scenario: Owner process of a run
- **WHEN** `run start --owner-pid 4242` acquires the lock
- **THEN** the lock records `owner.pid` 4242 and the process ID of the `run start` command as `createdByPid`

#### Scenario: Command lock
- **WHEN** `plan approve` acquires the lock
- **THEN** `owner.pid` and `createdByPid` both hold the process ID of that command

### Requirement: Run token
`run start` SHALL issue a run ID and a random run token. Every command that changes a run's progress (`run transition`, `run heartbeat`, `run pause`, `run release`) SHALL require both, through `--run-id` and `--run-token` or the `SINSEKVO_RUN_TOKEN` environment variable, and MUST fail with exit code 5 and the code `lock.not_owner` without any change when they do not match the lock.

#### Scenario: Wrong token
- **WHEN** a transition presents the active run ID with a different token
- **THEN** it exits with code 5 and `state.json`, `events.jsonl` and the lock are byte-identical afterwards

#### Scenario: Wrong run ID
- **WHEN** a transition presents a run ID that is not the lock holder's
- **THEN** it exits with code 5 and nothing is written

#### Scenario: No lock
- **WHEN** a transition is attempted while no lock exists
- **THEN** it exits with code 5 and nothing is written

#### Scenario: Token from the environment
- **WHEN** `SINSEKVO_RUN_TOKEN` holds the correct token and `--run-token` is omitted
- **THEN** the command is accepted

### Requirement: Common lock protocol for every mutating command
`init`, `update`, `plan approve`, `plan record`, `run start`, `run transition`, `run heartbeat`, `run pause`, `run release`, `run recover` and `archive` SHALL use the same lock protocol. A command that is not part of a run acquires a `command` lock and removes it before it exits, whatever its outcome. No command removes a lock it does not hold, except through the takeover of an inactive or explicitly confirmed lock. `update --check` changes nothing and takes no lock.

#### Scenario: Approval during a run
- **WHEN** a run holds the lock and `plan approve` is invoked for any plan
- **THEN** it exits with code 5 and writes nothing

#### Scenario: Recording during a run
- **WHEN** a run holds the lock and `plan record` is invoked
- **THEN** it exits with code 5 and `metadata.json` is unchanged

#### Scenario: Command lock is released
- **WHEN** `plan approve` succeeds or fails after acquiring the lock
- **THEN** no lock file exists afterwards

#### Scenario: Recovery and archive during a run
- **WHEN** a live run holds the lock and `run recover` without that run's credentials or `archive` is invoked
- **THEN** each exits with code 5 and writes nothing

#### Scenario: Update and init during a run
- **WHEN** a live run holds the lock and `update`, or `init` with a newer bundle, is invoked
- **THEN** each exits with code 5 and no managed file, manifest or runtime file is changed

#### Scenario: Update lock is released
- **WHEN** `update` succeeds, reports a conflict or fails after acquiring the lock
- **THEN** no lock file exists afterwards

### Requirement: No takeover by elapsed time
Sinsekvo MUST NOT remove, replace or ignore an existing lock because of its age or the age of its heartbeat.

#### Scenario: Stale heartbeat
- **WHEN** the lock's `heartbeatAt` lies a day in the past and `run start` is invoked
- **THEN** it exits with code 5 and the lock is byte-identical afterwards

### Requirement: Serialized state changes
Read, check and write of a plan's state SHALL be serialized between concurrent Sinsekvo processes, so that two commands can never both succeed from the same state revision.

#### Scenario: Concurrent transitions of one run
- **WHEN** two transitions of the active run are submitted concurrently with the same expected revision
- **THEN** exactly one succeeds and the other exits with code 5 and the code `state.stale_revision`

### Requirement: Initialized runtime directory
A command that needs the lock SHALL require `sinsekvo/.runtime/` to exist and MUST NOT create it, except `init`, which creates the directory before it acquires the lock. Without it every other command exits with code 4 and the code `project.not_initialized`, advising `sinsekvo init`, and writes nothing.

#### Scenario: Repository without Sinsekvo initialization
- **WHEN** `plan approve` or `plan record` is invoked in a repository without `sinsekvo/.runtime/`
- **THEN** it exits with code 4 and no file or directory is created

#### Scenario: First initialization
- **WHEN** `sinsekvo init` is run in a repository without `sinsekvo/.runtime/`
- **THEN** it creates the directory, holds the lock while it installs the assets, and no lock file exists afterwards

### Requirement: Ownership classification
Sinsekvo SHALL classify the owner of an existing lock as `live`, `inactive` or `ambiguous` from recorded facts only. A lock on another host, an unreadable lock and a lock without a usable process reference are `ambiguous`. A process that no longer exists on this host makes its lock `inactive`; one that exists makes it `live`. Elapsed time is never an input.

#### Scenario: Command lock of a dead process
- **WHEN** a `command` lock names a process on this host that no longer exists
- **THEN** the owner is `inactive`

#### Scenario: Run whose owner process is gone
- **WHEN** the state records the lock's run as active and the lock's owner process no longer exists
- **THEN** the owner is `inactive`

#### Scenario: Run whose owner process is alive
- **WHEN** the lock's owner process exists
- **THEN** the owner is `live`

#### Scenario: Run without an owner process
- **WHEN** the state records the lock's run as active and the lock names no owner process
- **THEN** the owner is `ambiguous`, however old the heartbeat is

#### Scenario: Run that the state records as ended
- **WHEN** the state records the lock's run with an end time
- **THEN** the owner is `inactive`

#### Scenario: Run that never started
- **WHEN** the state does not record the lock's run at all and the process that created the lock no longer exists
- **THEN** the owner is `inactive`, whether or not the named owner process is alive

#### Scenario: Lock from another host
- **WHEN** the lock's host name differs from this host
- **THEN** the owner is `ambiguous`

### Requirement: Abandoned lock recovery
`run start` and `run recover` SHALL take over a lock whose owner is `inactive`: they replace it with their own lock and then continue as if they had acquired a free lock. They MUST NOT take over a lock whose owner is `live`, and no other command takes over a lock.

#### Scenario: Apply after the session died
- **WHEN** the owner process of the active run is gone and `run start` is invoked
- **THEN** it exits with code 0, the lock names the new run, the former run is recorded as ended with the reason `interrupted`, and the output reports the lock it took over

#### Scenario: Live owner
- **WHEN** the owner process of the active run is alive and `run start` or `run recover` is invoked by another caller
- **THEN** it exits with code 5 and the code `lock.held`, and the lock and the state are byte-identical afterwards

#### Scenario: Old lock of a live owner
- **WHEN** the lock's `acquiredAt` and `heartbeatAt` lie a week in the past and its owner process is alive
- **THEN** the lock is not taken over

### Requirement: Explicit takeover of an ambiguous lock
A lock whose owner is `ambiguous` SHALL stop `run start` and `run recover` with exit code 5 and the code `lock.ownership_ambiguous`, naming the holder and its lock ID. Only `--take-over-lock <lock-id>` with exactly that ID lets the command take the lock over. The option MUST be refused for a `live` owner and for any other lock ID. A lock that cannot be read has no ID and can only be removed by hand.

#### Scenario: Ambiguous owner blocks
- **WHEN** the active run's lock names no owner process and `run start` is invoked
- **THEN** it exits with code 5 and the code `lock.ownership_ambiguous`, the message names the lock ID and the option, and nothing is written

#### Scenario: Explicit resolution
- **WHEN** the same command is repeated with `--take-over-lock` and that lock ID
- **THEN** the lock is taken over, the former run is ended as `interrupted`, and the command continues

#### Scenario: Wrong lock ID
- **WHEN** `--take-over-lock` names another ID than the existing lock's
- **THEN** the command exits with code 5 and the lock is byte-identical afterwards

#### Scenario: Same session after its run start was killed
- **WHEN** `run start --owner-pid <pid>` died after recording its run, so its token was never printed, and the same owner process invokes `run start` again
- **THEN** the owner is `ambiguous` to that caller, the command exits with code 5 and the code `lock.ownership_ambiguous`, and `--take-over-lock` with the lock's ID lets it continue

#### Scenario: Takeover of a live lock refused
- **WHEN** `--take-over-lock` names the ID of a lock whose owner process is alive
- **THEN** the command exits with code 5 and the code `lock.held`

### Requirement: Atomic ownership check
A takeover SHALL re-read the lock and repeat the ownership classification inside one critical section that every command changing or removing the lock file enters, and replace the lock only when it still carries the lock ID that was judged. Of several concurrent takeovers exactly one succeeds. A heartbeat or release by the former owner MUST NOT remove or overwrite the new lock.

#### Scenario: Concurrent takeovers
- **WHEN** several processes try to take over the same inactive lock at the same time
- **THEN** exactly one holds the lock afterwards and every other exits with code 5

#### Scenario: Former owner releases late
- **WHEN** the former owner's `run release` arrives after its lock was taken over
- **THEN** it exits with code 5 and the code `lock.not_owner`, and the new lock is byte-identical afterwards

#### Scenario: Transition of the former run in flight
- **WHEN** a transition of the former run passed its ownership check and is still writing when another command takes the lock over
- **THEN** the new holder changes the state only under the plan's state mutex, after that transition finished, and the event log keeps one event per revision

#### Scenario: Lock changed before the takeover
- **WHEN** the lock is replaced by another acquisition between the classification and the takeover
- **THEN** the takeover is refused with exit code 5 and the new lock is untouched

### Requirement: Lock of a command that concerns no single plan
A `command` lock acquired by `init` or `update` SHALL record `planId` as null, the command's name and the command's own process. Conflict messages for such a lock name the command instead of a plan.

#### Scenario: Update lock content
- **WHEN** `update` acquires the lock
- **THEN** the lock records kind `command`, the command `update`, `planId` null, and the process ID of that command as `owner.pid` and `createdByPid`

#### Scenario: Conflict with an update
- **WHEN** `plan approve` is invoked while a live `update` holds the lock
- **THEN** it exits with code 5 and the message names `sinsekvo update` as the holder

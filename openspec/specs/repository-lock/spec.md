# repository-lock Specification

## Purpose

Defines the repository-scoped exclusive lock that serializes every Sinsekvo mutation, the run token that proves ownership of a run, and the heartbeat and ownership metadata that later recovery relies on.

## Requirements

### Requirement: Repository-scoped exclusive lock
Sinsekvo SHALL hold at most one lock per repository, the file `sinsekvo/.runtime/repository.lock`, created atomically so that two concurrent acquisitions can never both succeed and a reader never sees partial content. While it exists, every other acquisition for any plan of the repository fails with exit code 5 and the code `lock.held`.

#### Scenario: Second runner for the same plan
- **WHEN** a run of plan `demo` holds the lock and `sinsekvo run start demo` is invoked again
- **THEN** the second invocation exits with code 5, names the holding run, its plan and its acquisition time, and the lock and `state.json` are byte-identical afterwards

#### Scenario: Runner for another plan
- **WHEN** a run of plan `demo` holds the lock and `sinsekvo run start other` is invoked
- **THEN** it exits with code 5 and nothing is written

#### Scenario: Concurrent acquisition
- **WHEN** several processes try to acquire the lock at the same time
- **THEN** exactly one succeeds and every other exits with code 5

### Requirement: Ownership and heartbeat metadata
The lock file SHALL be a JSON object with `schemaVersion`, a unique `lockId`, `kind` (`run` or `command`), `planId`, the owning `command`, `runId` and the SHA-256 digest of the run token for a run lock, the owner's host name and user name, `acquiredAt` and `heartbeatAt`. The run token itself MUST NOT be stored.

#### Scenario: Run lock content
- **WHEN** `run start` acquires the lock
- **THEN** the lock records kind `run`, the plan, the run ID, a `sha256:` token digest, host, user and equal `acquiredAt` and `heartbeatAt`, and does not contain the token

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
`plan approve`, `plan record`, `run start`, `run transition`, `run heartbeat`, `run pause` and `run release` SHALL use the same lock protocol. A command that is not part of a run acquires a `command` lock and removes it before it exits, whatever its outcome. No command removes a lock it does not hold.

#### Scenario: Approval during a run
- **WHEN** a run holds the lock and `plan approve` is invoked for any plan
- **THEN** it exits with code 5 and writes nothing

#### Scenario: Recording during a run
- **WHEN** a run holds the lock and `plan record` is invoked
- **THEN** it exits with code 5 and `metadata.json` is unchanged

#### Scenario: Command lock is released
- **WHEN** `plan approve` succeeds or fails after acquiring the lock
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
A command that needs the lock SHALL require `sinsekvo/.runtime/` to exist and MUST NOT create it. Without it the command exits with code 4 and the code `project.not_initialized`, advising `sinsekvo init`, and writes nothing.

#### Scenario: Repository without Sinsekvo initialization
- **WHEN** `plan approve` or `plan record` is invoked in a repository without `sinsekvo/.runtime/`
- **THEN** it exits with code 4 and no file or directory is created

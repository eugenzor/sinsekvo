# Spec Delta

## ADDED Requirements

### Requirement: Lock of a command that concerns no single plan
A `command` lock acquired by `init` or `update` SHALL record `planId` as null, the command's name and the command's own process. Conflict messages for such a lock name the command instead of a plan.

#### Scenario: Update lock content
- **WHEN** `update` acquires the lock
- **THEN** the lock records kind `command`, the command `update`, `planId` null, and the process ID of that command as `owner.pid` and `createdByPid`

#### Scenario: Conflict with an update
- **WHEN** `plan approve` is invoked while a live `update` holds the lock
- **THEN** it exits with code 5 and the message names `sinsekvo update` as the holder

## MODIFIED Requirements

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

### Requirement: Initialized runtime directory
A command that needs the lock SHALL require `sinsekvo/.runtime/` to exist and MUST NOT create it, except `init`, which creates the directory before it acquires the lock. Without it every other command exits with code 4 and the code `project.not_initialized`, advising `sinsekvo init`, and writes nothing.

#### Scenario: Repository without Sinsekvo initialization
- **WHEN** `plan approve` or `plan record` is invoked in a repository without `sinsekvo/.runtime/`
- **THEN** it exits with code 4 and no file or directory is created

#### Scenario: First initialization
- **WHEN** `sinsekvo init` is run in a repository without `sinsekvo/.runtime/`
- **THEN** it creates the directory, holds the lock while it installs the assets, and no lock file exists afterwards

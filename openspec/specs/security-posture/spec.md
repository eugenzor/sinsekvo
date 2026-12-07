# security-posture Specification

## Purpose

States what Sinsekvo as a whole never does, as section 14 of the specification requires: it runs no shell, makes no network request, stores no secret and no output of the programs it runs, and accepts no unsafe identifier or path at any command. Each rule is kept by an automated check.

## Requirements

### Requirement: No shell anywhere in the package
The package MUST NOT start a program through a shell or a command string. One module starts external programs, from argument arrays only; no other module of the package may start a process.

#### Scenario: Shell execution is introduced
- **WHEN** a module of the package gains a call that runs a command string, a process call with shell interpretation enabled, or its own process start outside the one module for external programs
- **THEN** an automated check fails and names the file and the line

#### Scenario: Package as released
- **WHEN** the check runs over the package's source
- **THEN** it finds process starts only in the module for external programs, each with an argument array and shell interpretation disabled

### Requirement: No network access at runtime
Sinsekvo MUST NOT open a network connection or resolve a host name over the network in any command, and the package MUST NOT import a network client. It sends no telemetry and reads no provider credential.

#### Scenario: Every command runs without a network attempt
- **WHEN** every command of the command line (`init`, `update`, `update --check`, `doctor`, `list`, `status`, `archive`, the three `plan` commands and the nine `run` commands) is run through a complete initiative while connection attempts and name lookups are intercepted
- **THEN** no attempt is recorded

#### Scenario: A command is added without being exercised
- **WHEN** the command line gains a command that the network check does not run
- **THEN** the check fails and names the command

#### Scenario: Network client import is introduced
- **WHEN** a module of the package imports an HTTP, socket-connection, mail or file-transfer client, or the project declares a dependency that is one
- **THEN** an automated check fails and names the import

#### Scenario: The guard detects an attempt
- **WHEN** a process under the same interception opens a connection
- **THEN** the attempt is recorded, which shows that an empty record is meaningful

### Requirement: Stored records hold no secret and no program output
The files Sinsekvo writes (`state.json`, `events.jsonl`, intent records, the lock, `metadata.json`, the manifest) and its standard output MUST NOT contain the run token after `run start` printed it once, a value of the process environment, or the standard output or standard error of Git or OpenSpec. Text that an agent wrote into an evidence file or `report.md` is the agent's, is governed by the bundled skills, and is referenced by path and digest.

#### Scenario: Run token is not persisted
- **WHEN** a plan is run to completion and archived, including a blocked stage and a recovery
- **THEN** no file under `sinsekvo/` and no output of a later command contains the run token

#### Scenario: Environment secret is not persisted
- **WHEN** the same run is made with a secret value in an environment variable
- **THEN** no file under `sinsekvo/` and no command output contains that value

#### Scenario: Noisy upstream program
- **WHEN** OpenSpec prints a marker text on standard error during every call and a marker beside its JSON on a failing call
- **THEN** no file under `sinsekvo/` contains the marker

#### Scenario: Stored real-session record
- **WHEN** the stored record of the real session is checked
- **THEN** its report and timelines contain no run token, home directory, user name or host name

### Requirement: Every command validates what it is given
Every command MUST validate each identifier and path it receives before it touches the file system: plan IDs and item IDs as safe slugs, and evidence paths as files inside the plan's evidence directory with links resolved. Run IDs, lock IDs and digests are parsed in their fixed form or compared with recorded values; they MUST NOT become part of a path or of a program's arguments. A command that is added later is covered by the same check.

#### Scenario: Evidence path outside the evidence directory
- **WHEN** `run transition` is given `--evidence` with an absolute path, a path with `..`, or a link that leads out of the plan's evidence directory
- **THEN** the command exits with code 2 and no state, event or intent is written

#### Scenario: Malformed run ID, lock ID or digest
- **WHEN** a command is given a run ID, a `--take-over-lock` value, an `--acknowledge-provenance` value or a `--digest` value that contains a path separator or shell metacharacters
- **THEN** the command refuses it without creating, reading or deleting a file named after the value, and never passes it to a program

#### Scenario: New command with a plan ID
- **WHEN** the command line gains a command with a plan ID or item ID argument that the validation check does not list
- **THEN** the check fails and names the command

### Requirement: Dependencies without known vulnerabilities
The locked dependencies, runtime and development, SHALL have no known vulnerability that is unresolved: an audit of the lock file against a public advisory database reports none, or each reported advisory is listed in `docs/release.md` with the reason it does not apply.

#### Scenario: Clean audit
- **WHEN** the dependency audit runs on the committed lock file
- **THEN** it reports no known vulnerability and exits with code 0

#### Scenario: Advisory appears
- **WHEN** an advisory is published for a locked package version
- **THEN** the audit job fails until the package is upgraded in the lock or the advisory is recorded as not applicable with its reason

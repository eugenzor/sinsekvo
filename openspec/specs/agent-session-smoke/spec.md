# agent-session-smoke Specification

## Purpose

Defines the real end-to-end agent session that proves the bundled skills against a real agent host and the real OpenSpec: its repeatable procedure, the permissions it runs under, what it checks, and the sanitized record it leaves in the repository.

## Requirements

### Requirement: Repeatable procedure in a disposable repository
The repository SHALL document a procedure, executable as one harness, that builds a disposable Git repository with a tiny application and its tests, installs Sinsekvo from the built wheel, initializes the real OpenSpec and Sinsekvo in it, and drives Claude Code headless through explore, propose, apply, status and archive of one three-item initiative. The harness SHALL never run inside this repository's worktree.

#### Scenario: Fresh run
- **WHEN** the documented command is run on a machine with OpenSpec and an authenticated Claude Code
- **THEN** it creates the disposable repository outside the source tree and runs the phases in order, stopping at the first failed check

#### Scenario: Wheel, not source
- **WHEN** the session runs
- **THEN** the `sinsekvo` on its search path is the one installed from the wheel built for the session, and the installed skills are the wheel's

#### Scenario: Prerequisite missing
- **WHEN** Claude Code or OpenSpec is not installed, or Claude Code is not authenticated
- **THEN** the harness stops before any phase and names the missing prerequisite

### Requirement: Narrow permissions
Each phase SHALL run with an explicit allow-list of the tools and command prefixes it needs and with every other action denied without a prompt. The harness MUST NOT use a permission-bypass mode, and MUST NOT change the settings of this repository or of the user's global agent configuration.

#### Scenario: Allow-list is part of the record
- **WHEN** a session has been recorded
- **THEN** the record lists, per phase, the permission mode and the allow-list it ran under and every denied action

#### Scenario: Settings are untouched
- **WHEN** a session has run
- **THEN** the agent settings files of this repository and of the user's home directory are byte for byte what they were before

### Requirement: Explore and propose are checked
After the explore and propose phases the harness SHALL check that `sinsekvo plan validate` reports a valid plan with three unchecked items, that no file outside the plan directory changed and that OpenSpec lists no active change.

#### Scenario: Three-item plan without side effects
- **WHEN** explore and propose have run
- **THEN** the plan is valid with three unchecked items, the application is unchanged and no OpenSpec change exists

### Requirement: Apply is interrupted once and continued
The harness SHALL end the first apply session abruptly after the first item completed and before the plan completed, then run apply again in a new session. It SHALL check that the second session continued without a developer's input, that the completed item got no new attempt and no second archive, and that every item and the final verification completed.

#### Scenario: Continuation from the checkpoint
- **WHEN** the first apply session is killed while the second item is in progress and apply is invoked again
- **THEN** the new run records the interrupted run as ended, the first item's attempts and archive are unchanged, and the plan completes

### Requirement: Execution order and ownership are checked
The harness SHALL check from the plan's event log and the OpenSpec directories that the items completed in document order, that each item's change was archived before the next item's change was created, that at no observed time more than one change of the plan was active, and that the second item's change refers to what the first item's archive added.

#### Scenario: One owned change at a time
- **WHEN** the plan has completed
- **THEN** each item has exactly one archive, and the creation of every change follows the archive of the previous item's change

### Requirement: Discovery, routing and provenance are checked
The harness SHALL check that the session listed the six skills, the five command wrappers and the five workers; that every stage was delegated to the worker of its stage; that each recorded attempt names the requested model and effort of its stage with an observed model that matches or `unknown`; and, from the host's own stream, which model each worker actually ran on.

#### Scenario: Default routing
- **WHEN** a session with the default configuration has completed
- **THEN** the record shows explore, propose and verify requested as `fable` and `high`, apply as `opus` and `medium` and archive as `sonnet` and `medium`, the model the host reported for each worker, and efforts as `unknown` where the host does not expose them

#### Scenario: Native verification only
- **WHEN** the session has completed
- **THEN** every verification ran in `sinsekvo-verify` through the `sinsekvo-verify` skill, no OpenSpec verify skill was installed or loaded, and every archived item has passed verification evidence recorded before its archive

### Requirement: Status and archive are checked
The harness SHALL run the status workflow on the interrupted and on the completed plan and the archive workflow on the completed plan, and check that status changed nothing and that the plan moved to `sinsekvo/archive/` with its report while the OpenSpec archives stayed unchanged.

#### Scenario: Finished initiative is archived
- **WHEN** the archive phase has run
- **THEN** `sinsekvo list` reports no plan and the archived directory holds `plan.md` with three checked items, `proposal.md` and `report.md`

### Requirement: Sanitized record
A record of the session SHALL be stored under `docs/smoke/`: the commands of each phase, their outcomes, the checks and their results, the recorded provenance, the final report and the defects the session exposed. The record MUST NOT contain a run token, an account identifier, a session identifier of the host, an absolute path of the machine or unfiltered tool output.

#### Scenario: Record content
- **WHEN** the record of a completed session is read
- **THEN** it holds the phase commands with their exit status, the provenance of every attempt and the initiative's final report

#### Scenario: Secrets and machine paths are removed
- **WHEN** the harness writes a record from a transcript that contains a run token and the home directory
- **THEN** the record contains neither

### Requirement: Only a real session counts
The record SHALL come from a real agent session. Results of a simulated agent MUST NOT be stored as a session record or cited for the end-to-end criteria, and a session that could not run SHALL be reported as blocked with the procedure to run it.

#### Scenario: Record names its host
- **WHEN** the record is read
- **THEN** it states the agent host and version, the OpenSpec version and the date of the session

### Requirement: Codex support statement
Until Codex has passed the equivalent session, the documentation SHALL state that Codex is not yet supported. The equivalent session is run only when the `codex` executable is installed and `codex.models` maps every stage.

#### Scenario: Codex not installed
- **WHEN** the `codex` executable is not installed where the session runs
- **THEN** no Codex session is recorded and the documentation states that Codex is not yet supported

### Requirement: The session's commits are checked
The harness SHALL check from the Git history of the disposable repository that each apply session committed every item it completed and the final result, that the archive phase committed the archived plan, that every such commit has exactly the one-line message the command line announces for it, and that the worktree was clean after the plan completed and after it was archived. The record SHALL list the commits with their messages.

#### Scenario: Commits of a completed session
- **WHEN** a session with the default configuration has completed and archived its three-item plan
- **THEN** the history after the setup commit holds five commits in order: one per item, `Final report (lending)` and `Archive plan lending`, and no message has a second line

#### Scenario: Interrupted session
- **WHEN** the first apply session is killed while the second item is in progress
- **THEN** the first item's commit exists and the second item's partial work is uncommitted

#### Scenario: Attribution trailer
- **WHEN** a commit of the session carries a `Co-Authored-By` trailer or any second line
- **THEN** the check fails and names the commit

### Requirement: A stored record is checked against the routing it recorded
The check of the stored records SHALL compare every attempt of a record with the routing its own run recorded, so that a record stays valid when a bundled default changes afterwards. The most recent Claude Code record SHALL additionally show the bundled default routing and the session's commits.

#### Scenario: Record older than a changed default
- **WHEN** the stored record of 2026-12-07, whose runs recorded archive as `opus`/`medium`, is checked after the archive default became `sonnet`
- **THEN** it passes, because each attempt matches the routing of its run

#### Scenario: Current record
- **WHEN** the most recent stored record is checked
- **THEN** its attempts match the bundled default routing and its summary lists the session's commits

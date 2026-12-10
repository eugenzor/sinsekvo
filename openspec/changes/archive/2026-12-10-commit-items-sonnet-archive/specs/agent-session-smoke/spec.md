# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Discovery, routing and provenance are checked
The harness SHALL check that the session listed the six skills, the five command wrappers and the five workers; that every stage was delegated to the worker of its stage; that each recorded attempt names the requested model and effort of its stage with an observed model that matches or `unknown`; and, from the host's own stream, which model each worker actually ran on.

#### Scenario: Default routing
- **WHEN** a session with the default configuration has completed
- **THEN** the record shows explore, propose and verify requested as `fable` and `high`, apply as `opus` and `medium` and archive as `sonnet` and `medium`, the model the host reported for each worker, and efforts as `unknown` where the host does not expose them

#### Scenario: Native verification only
- **WHEN** the session has completed
- **THEN** every verification ran in `sinsekvo-verify` through the `sinsekvo-verify` skill, no OpenSpec verify skill was installed or loaded, and every archived item has passed verification evidence recorded before its archive

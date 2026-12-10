# archive-workflow Specification

## Purpose

Defines how the bundled `sinsekvo-archive` skill closes a finished initiative by running the command line's archive operation, and what it does when the initiative is not finished.

## Requirements

### Requirement: A finished initiative is archived through the command line
The `sinsekvo-archive` skill SHALL have the agent check the plan with `sinsekvo status <plan-id> --json` and, when the plan is completed, run `sinsekvo archive <plan-id>` and report the archive path. The agent MUST NOT move, copy or delete the plan directory itself.

#### Scenario: Completed plan
- **WHEN** archive is invoked for a completed plan in a real session
- **THEN** the plan directory, with its plan, proposal and report, is at `sinsekvo/archive/YYYY-MM-DD-<plan-id>/` and `sinsekvo list` no longer shows the plan

#### Scenario: OpenSpec archives are untouched
- **WHEN** a plan has been archived
- **THEN** every archive under `openspec/changes/archive/` is what it was before

### Requirement: An unfinished initiative is not archived
When the plan is not completed, or the command line refuses, the skill SHALL have the agent report the reason and the next action and change nothing. It MUST NOT complete items, run stages or force the archive.

#### Scenario: Incomplete plan
- **WHEN** archive is invoked for a plan with an unfinished item
- **THEN** the agent reports that the plan is not completed and names apply as the way to continue, and the plan directory stays where it is

#### Scenario: Already archived
- **WHEN** archive is invoked for a plan that was archived before
- **THEN** the agent reports the existing archive path and changes nothing

### Requirement: The archived plan is committed
When `sinsekvo archive` names a commit and the worktree held no uncommitted change before the command ran, the `sinsekvo-archive` skill SHALL have the agent stage the worktree and commit it with exactly the given message. When the worktree held other changes, the agent SHALL make no commit and say so, so that work that is not the plan's is never committed with it.

#### Scenario: Clean worktree
- **WHEN** archive is invoked for a completed plan in a clean worktree with automatic commits
- **THEN** one new commit with the message `Archive plan <plan-id>` holds the move of the plan directory, and `git status --porcelain` prints nothing

#### Scenario: Other uncommitted work
- **WHEN** the worktree holds uncommitted changes before the plan is archived
- **THEN** the plan is archived, no commit is made, and the agent reports that the move is left uncommitted

#### Scenario: No commit named
- **WHEN** the answer of `sinsekvo archive` holds `commit` as `null`
- **THEN** the agent makes no commit

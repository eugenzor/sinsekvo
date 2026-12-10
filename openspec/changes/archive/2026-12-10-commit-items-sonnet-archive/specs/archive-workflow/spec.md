# Spec Delta

## ADDED Requirements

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

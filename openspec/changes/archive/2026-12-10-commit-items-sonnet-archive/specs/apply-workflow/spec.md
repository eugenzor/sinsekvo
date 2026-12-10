# Spec Delta

## ADDED Requirements

### Requirement: Completed work is committed
When the answer of `run transition` names a commit, the `sinsekvo-apply` skill SHALL have the orchestrating agent stage the whole worktree and commit it with exactly the given message, before the next stage starts or the run ends. It SHALL have the agent commit at no other moment, and tell the developer after `run start` whether the run commits.

#### Scenario: One commit per item
- **WHEN** a three-item plan is applied to completion with automatic commits
- **THEN** the branch has four new commits, one after each item's archive and one after the final verification, each with the message the command line gave

#### Scenario: The item's commit holds its whole result
- **WHEN** item `001` has been committed
- **THEN** the commit contains the item's source changes, the archived change, the merged specifications and the checked box in `plan.md`, and `git status --porcelain` prints nothing

#### Scenario: Unfinished work stays uncommitted
- **WHEN** a stage fails, blocks or is interrupted before its item completed
- **THEN** nothing is committed and the item's partial work stays in the worktree

#### Scenario: Run without commits
- **WHEN** `run start` reports `autoCommit` as `false`
- **THEN** the agent says so before the first stage and makes no commit during the run

### Requirement: A commit that cannot be made ends the run
When the host denies staging or committing, or the commit command fails, the skill SHALL have the agent end the run and report the denied or failed command, the message the commit should have had, and that allowing the two commands or setting `execution.auto_commit` to `false` resolves it. The agent MUST NOT retry with other options, skip commit hooks or reach the commit in another way.

#### Scenario: Commit denied
- **WHEN** the host denies the commit after item `001` completed
- **THEN** no further stage starts, the run is released, and the report names the denied command and the message

#### Scenario: Commit hook fails
- **WHEN** a commit hook of the repository rejects the commit
- **THEN** the agent does not repeat the commit with an option that skips hooks, ends the run and reports the hook's failure

## MODIFIED Requirements

### Requirement: Observed settings are reported honestly
The skill SHALL have the agent pass the model a worker reported from its host context as `--observed-model`, and SHALL have it pass no observed value the worker did not report, so that the value is recorded as unknown. The agent MUST NOT report the requested value as observed.

#### Scenario: Recorded provenance of a real session
- **WHEN** a plan has been applied with the default configuration
- **THEN** every attempt records its worker, the requested model and effort of its stage (`fable` and `high` for explore, propose and verify, `opus` and `medium` for apply, `sonnet` and `medium` for archive) and an observed model that matches the request or the literal `unknown`

#### Scenario: Effort is not exposed
- **WHEN** the host does not tell a worker its effort
- **THEN** the observed effort of the attempt is recorded as `unknown`

# Spec Delta

## ADDED Requirements

### Requirement: Files of Sinsekvo's own that wait for an item's commit are announced
When `run start` names no commit although the plan's documents or the configuration are uncommitted, the `sinsekvo-apply` skill SHALL have the agent commit nothing at the start and tell the developer that those files are committed with the next completed item.

#### Scenario: Amended plan beside the item's work
- **WHEN** `run start` answers `commit` `null` after an amendment, because the work of the amended item is uncommitted
- **THEN** the agent makes no commit before the first attempt and tells the developer that the amended plan is committed with that item

#### Scenario: Raised limit beside the item's work
- **WHEN** the developer raised an attempt limit in `sinsekvo/config.yaml` for a blocked item and `run start` answers `commit` `null`
- **THEN** the agent makes no commit before the first attempt and tells the developer that the configuration is committed with that item

## MODIFIED Requirements

### Requirement: Completed work is committed
When the answer of `run transition` or of `run start` names a commit, the `sinsekvo-apply` skill SHALL have the orchestrating agent stage the whole worktree and commit it with exactly the given message, before the next stage starts or the run ends. It SHALL have the agent make no other commit on its own, and tell the developer after `run start` whether the run commits.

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

#### Scenario: Commit named by the start
- **WHEN** the answer of `run start` holds a `commit` that is not `null`
- **THEN** the agent commits with that message before it opens the first attempt of the run

#### Scenario: First start of a plan that was never committed
- **WHEN** the developer applies a plan whose directory Git does not track yet, in a clean worktree
- **THEN** the first commit of the run is `Plan <plan-id> revision 1`, made before the first attempt is opened, and it holds `plan.md` and `proposal.md`

### Requirement: An approved amendment is written exactly as approved
After the developer approved an amendment, the skill SHALL have the agent add exactly the approved text at the end of the item's prompt, raise the plan's `Revision` by one, validate the plan, record the revision with `sinsekvo plan record` and the activity `proposal`, and approve the reported digest with `sinsekvo plan approve` and a `--note` that states the reason. It then starts the run again. Nothing else in `plan.md` changes, and a completed item is never amended.

#### Scenario: Amendment of a blocked item
- **WHEN** the developer approved the proposed text for item `033`
- **THEN** `plan.md` differs from before only in that item's prompt and in the revision, the new digest is approved with a note, and the next `run next` offers the `propose` stage of item `033`

#### Scenario: Validation fails
- **WHEN** `sinsekvo plan validate` reports an error after the edit
- **THEN** the agent does not approve, reports the diagnostics, and starts no run

#### Scenario: Limit of repairs reached
- **WHEN** an item is blocked with `repair.limit_reached`
- **THEN** the agent proposes no amendment and reports that the developer can review the recorded repairs and raise `execution.adaptive_repair.max_per_plan`

#### Scenario: Amended revision is recorded
- **WHEN** revision 2 of a plan was written as an approved amendment and approved
- **THEN** the `proposalRevisions` of the plan's `metadata.json` end with an entry for revision 2 and the approved digest

# Spec Delta

## MODIFIED Requirements

### Requirement: Stop conditions
The skill SHALL have the agent stop the loop when `run next` reports a blocked disposition, when a command refuses, when the developer asks to stop, or when a worker or the agent's own inspection finds unresolved requirements, missing credentials or permissions, a major architecture conflict, changes to unrelated files other than adaptive repairs that the repair policy allows, or a need to expand the scope. Such findings are recorded as a `blocked` outcome with evidence.

#### Scenario: Unrelated files changed
- **WHEN** the worktree shows changes outside the item's scope after a stage, and they are not reported adaptive repairs of files the policy allows
- **THEN** the agent records the stage as blocked, reports the files and starts no further stage

#### Scenario: Developer stops the run
- **WHEN** the developer asks to stop
- **THEN** the agent ends the run with `sinsekvo run pause` and reports where the plan stands

#### Scenario: Reported adaptive repair
- **WHEN** the apply worker changed a test file of an earlier item, reported it as an adaptive repair, and the file matches a pattern of the repair policy
- **THEN** the agent does not treat the change as a stop condition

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

## ADDED Requirements

### Requirement: A scope amendment is proposed to the developer
When a stage stopped because its remedy lies outside the item's approved scope and outside the repair policy, and the remedy is clear, the skill SHALL have the agent end the run and propose an amendment: the item, the exact text to add to its prompt, and the reason. The agent MUST NOT change `plan.md` before the developer explicitly approved that text.

#### Scenario: Repair outside the patterns
- **WHEN** an item is blocked with `repair.outside_policy` for `src/app/signals.py`
- **THEN** the agent releases the run and shows the developer the item, the text it would add to the item's prompt, and why, and asks for a yes or no

#### Scenario: Developer declines
- **WHEN** the developer answers no, or answers something else than an approval of that text
- **THEN** `plan.md` is byte-identical, the plan stays blocked, and the agent reports what the developer can do instead

#### Scenario: No clear remedy
- **WHEN** a stage is blocked by an unresolved requirement that only the developer can decide
- **THEN** the agent reports the blocker and proposes no amendment

### Requirement: An approved amendment is written exactly as approved
After the developer approved an amendment, the skill SHALL have the agent add exactly the approved text at the end of the item's prompt, raise the plan's `Revision` by one, validate the plan, and approve the reported digest with `sinsekvo plan approve` and a `--note` that states the reason. It then starts the run again. Nothing else in `plan.md` changes, and a completed item is never amended.

#### Scenario: Amendment of a blocked item
- **WHEN** the developer approved the proposed text for item `033`
- **THEN** `plan.md` differs from before only in that item's prompt and in the revision, the new digest is approved with a note, and the next `run next` offers the `propose` stage of item `033`

#### Scenario: Validation fails
- **WHEN** `sinsekvo plan validate` reports an error after the edit
- **THEN** the agent does not approve, reports the diagnostics, and starts no run

#### Scenario: Limit of repairs reached
- **WHEN** an item is blocked with `repair.limit_reached`
- **THEN** the agent proposes no amendment and reports that the developer can review the recorded repairs and raise `execution.adaptive_repair.max_per_plan`

### Requirement: Adaptive repairs are delegated and inspected
The skill SHALL have the agent pass the `adaptiveRepair` member of `run context` to the apply worker and to the verifier, check after Apply that every changed file belongs to the item or is a reported repair of a file the patterns allow, and list the reported repairs in the `adaptiveRepairs` of the implementation evidence. The agent MUST NOT repair anything itself.

#### Scenario: Evidence of an Apply attempt with a repair
- **WHEN** the apply worker reported the repair of `tests/agent_evals/stub_agent.py` with its reason and `git status --porcelain` shows that file among the changes
- **THEN** the evidence the agent writes has `schemaVersion` 2 and lists that file and reason in `adaptiveRepairs`

#### Scenario: Unreported change outside the item
- **WHEN** a file outside the item's scope changed and the worker's report does not name it as a repair
- **THEN** the agent closes the attempt as `blocked` and reports the file

### Requirement: The report names amendments and adaptive repairs
The skill SHALL have the agent list in the `## Deviations` section of `report.md` every amendment of the plan (the item, the revision and the recorded note) and every adaptive repair (the item, the files and the reason), taken from `sinsekvo status --json` and the implementation evidence.

#### Scenario: Plan with a repair and an amendment
- **WHEN** the final report of a plan with one amendment and one adaptive repair is written
- **THEN** `## Deviations` names both, each with its item

#### Scenario: Neither occurred
- **WHEN** the plan had no amendment, no adaptive repair, no repaired verification failure and no repeated attempt
- **THEN** `## Deviations` reads `None.`

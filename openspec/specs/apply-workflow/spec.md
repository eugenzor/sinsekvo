# apply-workflow Specification

## Purpose

Defines how the bundled `sinsekvo-apply` skill starts or continues a plan: the checks and the approval before a run, the stage loop it drives through the command line and the native workers, and the conditions under which it stops, completes and releases the repository lock.

## Requirements

### Requirement: Preflight and presentation before a run
Before starting a run the `sinsekvo-apply` skill SHALL have the agent validate the plan with `sinsekvo plan validate`, read its recorded state with `sinsekvo status`, and show the developer the plan revision, the item count and the material risks named in the proposal.

#### Scenario: Presentation of a new plan
- **WHEN** apply is invoked for a proposed, valid plan
- **THEN** the agent shows its revision, its number of items and its material risks before any stage starts

#### Scenario: Invalid plan
- **WHEN** `sinsekvo plan validate` reports an error
- **THEN** the agent reports the diagnostics and starts no run

### Requirement: Approval rule
The skill SHALL have the agent approve the plan with the digest `plan validate` reported when the plan was never approved and the developer invoked apply for exactly that plan. When an earlier approval exists and the content has changed, or the plan changed after the developer's invocation, the agent SHALL ask for explicit confirmation before approving. An unchanged approval is reused without a question.

#### Scenario: First apply of a reviewed plan
- **WHEN** apply is invoked for a plan that was never approved
- **THEN** the agent approves the reported digest with `sinsekvo plan approve` and continues without asking

#### Scenario: Plan changed after approval
- **WHEN** the recorded approval differs from the plan's current digest
- **THEN** the agent shows what state the plan is in and asks for confirmation before it approves the new content

#### Scenario: Approval was withdrawn
- **WHEN** the plan has recorded state but no approval, because the command line withdrew it after the content changed
- **THEN** the agent treats the plan as changed, not as new, and approves only after the developer confirmed

#### Scenario: Continuation
- **WHEN** apply is invoked again for an approved, unchanged plan
- **THEN** the agent does not approve again and asks nothing about approval

### Requirement: Start or continue through one command
The skill SHALL start and continue a plan only with `sinsekvo run start`, naming the agent session's process as the run's owner when the host exposes it. It SHALL treat a completed or archived answer as the result, and SHALL report a refusal with its code and remediation instead of working around it. A dirty worktree, a changed provenance or an ambiguous lock owner SHALL be resolved only with the developer's explicit confirmation.

#### Scenario: Interrupted run is continued
- **WHEN** a session that drove a run was killed and apply is invoked in a new session
- **THEN** `run start` takes over the abandoned lock, ends the interrupted run and the new session continues the plan without asking the developer

#### Scenario: Live owner
- **WHEN** `run start` refuses because another live run holds the lock
- **THEN** the agent reports the holder and stops without disturbing it

#### Scenario: Completed plan
- **WHEN** apply is invoked for a completed plan
- **THEN** the agent reports the existing completion and starts no stage

#### Scenario: Confirmation flags
- **WHEN** `run start` refuses for uncommitted changes, changed provenance or an ambiguous lock owner
- **THEN** the agent explains the refusal and passes `--approve-baseline`, `--acknowledge-provenance` or `--take-over-lock` only after the developer confirmed

### Requirement: The command line decides every step
After a run started the skill SHALL have the agent repeat one cycle until `sinsekvo run next` no longer offers a stage: read the offer, open the attempt with a `started` transition unless one is open, read `sinsekvo run context`, delegate, evaluate, and close the attempt with `sinsekvo run transition`. The agent MUST NOT choose an item, a stage or a retry itself, and MUST NOT edit runtime state or a completion checkbox.

#### Scenario: Items complete in order
- **WHEN** a three-item plan is applied in a real session
- **THEN** every item passes explore, propose, apply, verify and archive in that order, the items complete in document order, and at no time is more than one of the plan's changes active

#### Scenario: Open attempt after an interruption
- **WHEN** `run next` offers a stage whose attempt is already open
- **THEN** the agent continues that attempt without sending `started` again

#### Scenario: Later item sees earlier results
- **WHEN** the second item of a plan is explored and proposed
- **THEN** this happens after the first item's change was archived, and the second change builds on the source and specifications the first one produced

### Requirement: Stages are delegated to the named worker
For every offered stage the skill SHALL have the agent delegate the work to the worker `run next` names, through the host's native subagent mechanism, passing the output of `run context` and the stage's exit criteria, and wait for it. Workers run one at a time. The agent MUST NOT perform a stage's work itself.

#### Scenario: Default routing in a real session
- **WHEN** a plan is applied with the default configuration
- **THEN** explore and propose run in `sinsekvo-openspec-explore` and `sinsekvo-openspec-propose`, apply and archive in `sinsekvo-openspec-apply` and `sinsekvo-openspec-archive`, and every verification in `sinsekvo-verify`

#### Scenario: Worker receives the item's context
- **WHEN** a stage is delegated
- **THEN** the delegation contains the plan ID, the item ID, the change ID, the exact prompt, the acceptance criteria and the evidence path from `run context`

#### Scenario: Propose worker receives the exploration
- **WHEN** the propose stage of an item is delegated
- **THEN** the delegation names the evidence file of the item's passed exploration, which a continuing session reads from the attempts in `sinsekvo status --json`

### Requirement: Block instead of substituting
When the named worker, its skill, its model, its effort or the host's delegation mechanism is unavailable, the skill SHALL have the agent close the attempt as `blocked` with the reason, or report the refusal when no attempt is open, and stop. It MUST NOT run the stage in its own context, on its own model, with another worker or with another skill.

#### Scenario: Worker cannot be started
- **WHEN** the host reports that the named subagent does not exist
- **THEN** the stage is recorded as blocked and no part of it is performed by the orchestrating agent

#### Scenario: Skill missing
- **WHEN** a worker reports that the skill of its stage is not installed
- **THEN** the agent records the stage as blocked with that reason and stops

### Requirement: The parent evaluates the result against the repository
After a worker returns, the skill SHALL have the agent inspect the actual artifacts of the stage (the change's status and validation, its tasks, the changed files, the archive) before closing the attempt. For explore, propose, apply and archive the agent writes the stage's evidence file from the worker's report and its own inspection; for verification it submits the file the verifier wrote, unchanged.

#### Scenario: Claimed work is checked
- **WHEN** a worker reports success but the artifacts do not show it
- **THEN** the agent does not report the stage as passed

#### Scenario: Verification evidence is not rewritten
- **WHEN** the verifier has written its evidence file
- **THEN** the agent passes exactly that file to `run transition` with the verdict the file states

### Requirement: Observed settings are reported honestly
The skill SHALL have the agent pass the model a worker reported from its host context as `--observed-model`, and SHALL have it pass no observed value the worker did not report, so that the value is recorded as unknown. The agent MUST NOT report the requested value as observed.

#### Scenario: Recorded provenance of a real session
- **WHEN** a plan has been applied with the default configuration
- **THEN** every attempt records its worker, the requested model and effort of its stage (`fable` and `high` for explore, propose and verify, `opus` and `medium` for apply, `sonnet` and `medium` for archive) and an observed model that matches the request or the literal `unknown`

#### Scenario: Effort is not exposed
- **WHEN** the host does not tell a worker its effort
- **THEN** the observed effort of the attempt is recorded as `unknown`

### Requirement: Heartbeats
The skill SHALL have the agent refresh the run's heartbeat with `sinsekvo run heartbeat` before each delegation and after each worker returns.

#### Scenario: Heartbeat around a stage
- **WHEN** a stage is delegated
- **THEN** the run's heartbeat is refreshed before the worker starts and again after it returned

### Requirement: Repair and re-verify loop
When item verification fails, the skill SHALL have the agent submit the failed evidence and continue with what `run next` offers: the apply stage of the same item, to which it passes the findings named by `failedVerification` in `run context`, followed by a fresh verification in the verification worker. The number of repairs is the command line's decision.

#### Scenario: Verification finds a defect
- **WHEN** the verifier reports an item as failed with findings
- **THEN** the same change returns to the apply worker with those findings, a new verification attempt runs afterwards, and the change is not archived before a verification passed

#### Scenario: Repairs exhausted
- **WHEN** `run next` reports the item as blocked after a failed verification
- **THEN** the agent reports the blocker and stops without archiving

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

### Requirement: Nothing is bypassed or rolled back
The skill MUST NOT have the agent mark an item complete, skip a test, a validation, a spec merge or an approval, pass `--skip-specs` or `--no-validate` to OpenSpec, or reset, clean, check out, stash or roll back the worktree. Partially completed work is preserved.

#### Scenario: Failed check
- **WHEN** a configured check fails during verification
- **THEN** the item is not archived, no later item starts and the worktree is left as it is

### Requirement: Final verification and report
When `run next` offers the final stage, the skill SHALL have the agent delegate it to the verification worker, write `report.md` in the plan directory, and only then submit the final evidence. The report SHALL contain the approved revision, a summary of outcomes, the path of every owned OpenSpec archive, the check results, the criterion coverage, deviations and unresolved risks, and no secret or unfiltered command output.

#### Scenario: Completed initiative
- **WHEN** the final verification of a real session passed
- **THEN** the plan is recorded as completed, `report.md` names the archive of every item and the result of every check, and `sinsekvo list` shows the plan as complete

#### Scenario: Final verification failed
- **WHEN** the final verifier reports failed or blocked
- **THEN** the plan is not completed, the report does not call the initiative completed, and the agent states that corrective work needs a new approved item

### Requirement: The lock is released at the end of every invocation
The skill SHALL have the agent end the run with `sinsekvo run release` when the plan completed, blocked or cannot continue, and with `sinsekvo run pause` when the developer stopped it, so that no invocation that returns control leaves the repository lock held.

#### Scenario: After completion
- **WHEN** the plan completed
- **THEN** no repository lock exists and the plan's state records no active run

#### Scenario: After a blocker
- **WHEN** the loop stopped on a blocker
- **THEN** the lock is released and the blocker stays recorded

### Requirement: Apply is the only way to continue
The skill SHALL state that invoking apply again continues from the recorded state, and SHALL NOT refer to a resume workflow. Work the records show as completed is never repeated.

#### Scenario: Second apply after an interruption
- **WHEN** a run was interrupted after the first item completed and apply is invoked again
- **THEN** the first item gets no new attempt and no second archive, and the remaining items and the final verification complete

### Requirement: Run credentials stay in the session
The skill SHALL have the agent keep the run ID and the run token from `run start` for the rest of the run, pass the token explicitly to every command that needs it, and never write the token to a file, a report or evidence.

#### Scenario: Token is not persisted
- **WHEN** a run has finished
- **THEN** no file in the repository contains the run token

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

### Requirement: A commit that cannot be made ends the run
When the host denies staging or committing, or the commit command fails, the skill SHALL have the agent end the run and report the denied or failed command, the message the commit should have had, and that allowing the two commands or setting `execution.auto_commit` to `false` resolves it. The agent MUST NOT retry with other options, skip commit hooks or reach the commit in another way.

#### Scenario: Commit denied
- **WHEN** the host denies the commit after item `001` completed
- **THEN** no further stage starts, the run is released, and the report names the denied command and the message

#### Scenario: Commit hook fails
- **WHEN** a commit hook of the repository rejects the commit
- **THEN** the agent does not repeat the commit with an option that skips hooks, ends the run and reports the hook's failure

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

### Requirement: Files of Sinsekvo's own that wait for an item's commit are announced
When `run start` names no commit although the plan's documents or the configuration are uncommitted, the `sinsekvo-apply` skill SHALL have the agent commit nothing at the start and tell the developer that those files are committed with the next completed item.

#### Scenario: Amended plan beside the item's work
- **WHEN** `run start` answers `commit` `null` after an amendment, because the work of the amended item is uncommitted
- **THEN** the agent makes no commit before the first attempt and tells the developer that the amended plan is committed with that item

#### Scenario: Raised limit beside the item's work
- **WHEN** the developer raised an attempt limit in `sinsekvo/config.yaml` for a blocked item and `run start` answers `commit` `null`
- **THEN** the agent makes no commit before the first attempt and tells the developer that the configuration is committed with that item

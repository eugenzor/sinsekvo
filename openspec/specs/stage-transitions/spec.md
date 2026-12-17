# stage-transitions Specification

## Purpose

Defines `run transition`, the only way item and final-stage progress changes: the permitted edges, the exit gate of every stage, the bounded failure policy, provenance of each attempt and the completion of an item with its checkbox.

## Requirements

### Requirement: Transition command
`sinsekvo run transition <plan-id> (<item-id> | --final) --run-id <id> --run-token <token> --expected-revision <n> --stage <stage> --outcome started|passed|failed|blocked [--evidence <file>] [--observed-model <m>] [--observed-effort <e>] [--json]` SHALL check ownership, then the expected revision, then the approval, before anything else, and on success print the new state revision.

#### Scenario: Stale revision
- **WHEN** `--expected-revision` differs from the current `stateRevision`
- **THEN** the command exits with code 5 and the code `state.stale_revision`, and nothing is written

#### Scenario: Wrong token
- **WHEN** the run token does not match the lock
- **THEN** the command exits with code 5 and nothing is written

#### Scenario: Edited prompt
- **WHEN** an approved byte of the plan changed since approval
- **THEN** the command exits with code 6 and the approval is invalidated

#### Scenario: Successful transition
- **WHEN** a permitted transition passes its gate with `--json`
- **THEN** stdout holds the plan ID, target, item ID, stage, outcome, the item's new status and stage, and the new `stateRevision`

### Requirement: Permitted edges
`--stage` SHALL equal the current stage of the target. `started` requires no open attempt and the target to be the one `run next` offers; `passed`, `failed` and `blocked` require an open attempt of that stage. Any other request MUST be refused with exit code 2 and the code `transition.invalid`, changing nothing.

#### Scenario: Skipping ahead
- **WHEN** an item is at stage `apply` and a transition for stage `archive` is submitted
- **THEN** it exits with code 2 and nothing is written

#### Scenario: Starting twice
- **WHEN** `started` is submitted for a stage whose attempt is already open
- **THEN** it exits with code 2

#### Scenario: Later item first
- **WHEN** item `001` is not completed and `started` is submitted for item `002`
- **THEN** it exits with code 2

#### Scenario: Evidence with a start
- **WHEN** `started` is submitted with `--evidence`
- **THEN** it exits with code 2 and nothing is written

#### Scenario: Closing without starting
- **WHEN** `passed` is submitted for a stage without an open attempt
- **THEN** it exits with code 2

### Requirement: Stage order
A `started` transition SHALL open a new attempt of the stage and set the item to `running`. A `passed` transition whose gate holds SHALL close the attempt as passed, record the checkpoint and move the item to the next stage: explore, propose, apply, verify, archive, then done.

#### Scenario: Explore passed
- **WHEN** Explore passes its gate
- **THEN** the item is `running` at stage `propose` and the Explore checkpoint names the attempt and its evidence

### Requirement: Evidence required to pass
`passed` SHALL require `--evidence` naming a file that satisfies the verification-evidence capability for the target, stage, attempt and outcome. A file that is missing, outside the plan's evidence directory or invalid is refused with exit code 2 without changing progress.

#### Scenario: Missing evidence
- **WHEN** `passed` is submitted without `--evidence`
- **THEN** the command exits with code 2 and nothing is written

### Requirement: Explore gate
Explore SHALL pass only when its evidence reports no scope conflict and no unresolved finding of severity `critical` or `major`.

#### Scenario: Scope conflict
- **WHEN** Explore evidence reports a scope conflict with outcome `passed`
- **THEN** the attempt is recorded as failed with the code `gate.scope_conflict` and the item stays at `explore`

### Requirement: Propose gate
Starting Propose SHALL make the plan the owner of the item's change ID; an OpenSpec change with that ID that the plan does not own makes the plan invalid, so every transition refuses with exit code 2. Propose SHALL pass only when the change is active, every artifact OpenSpec requires before implementation is done or skipped, and strict OpenSpec validation reports it valid.

#### Scenario: Unrelated change with the same ID
- **WHEN** an OpenSpec change with the item's change ID appears that this plan did not create, and Propose is started
- **THEN** the command exits with code 2 reporting `plan.change_id.openspec_collision`, nothing is written, and the change is not modified

#### Scenario: Ownership is recorded
- **WHEN** Propose is started while no change with the item's change ID exists
- **THEN** the item records that the plan owns the change, and later validation does not report the change as a collision

#### Scenario: Change not created
- **WHEN** Propose is reported passed but no active change with the item's change ID exists
- **THEN** the attempt is recorded as failed with `gate.change_missing`

#### Scenario: Strict validation fails
- **WHEN** the change exists but strict validation reports it invalid
- **THEN** the attempt is recorded as failed with `gate.validation_failed`, listing the issues

### Requirement: Apply gate
Starting Apply SHALL require the owned change to be active, blocking the item with `gate.change_missing` otherwise. Apply SHALL pass only when OpenSpec reports at least one task and no remaining task for the change.

#### Scenario: Tasks remaining
- **WHEN** Apply is reported passed while one OpenSpec task is unchecked
- **THEN** the attempt is recorded as failed with `gate.tasks_incomplete`, the item stays at `apply` and its box stays unchecked

### Requirement: Verify gate
Verify SHALL pass only with passed verification evidence that lists at least one check, includes every configured item check, reports exit code 0 for every check, maps every item acceptance criterion exactly once as met with evidence, and carries a fingerprint equal to the current one, while strict validation still reports the change valid and all its tasks complete.

#### Scenario: Configured check missing
- **WHEN** `item_checks` holds `["uv", "run", "pytest"]` and the evidence does not list that exact array
- **THEN** the attempt fails with `gate.checks_missing` and the item stays at `verify`

#### Scenario: Unmapped criterion
- **WHEN** the evidence omits one of the item's acceptance criteria
- **THEN** the attempt fails with `gate.criteria_unmapped`

#### Scenario: Empty configured checks
- **WHEN** `item_checks` is empty and the evidence lists no check
- **THEN** the attempt fails with `gate.checks_missing`

#### Scenario: Files changed during verification
- **WHEN** a source file changes between the context fingerprint and the transition
- **THEN** the attempt fails with `gate.fingerprint_stale`

### Requirement: Fresh verification before archive
Starting Archive SHALL require the item's current passed verification and a fingerprint equal to the one it recorded. Otherwise the verification is invalidated, the item returns to stage `verify` without using an attempt, a `verification.stale` event is recorded, and the command exits with code 3.

#### Scenario: Verification under an earlier approval
- **WHEN** the plan was revised and approved again after the item's Verify passed, and Archive is started
- **THEN** the command exits with code 3 and the code `verification.stale`, and the item is at stage `verify`

#### Scenario: Source edited after verification
- **WHEN** a source file is edited after Verify passed and Archive is started
- **THEN** the command exits with code 3, the item is at stage `verify` with no current verification, and no Archive attempt or intent exists

### Requirement: Archive gate
Archive SHALL pass only when the change is no longer active, exactly one archive `YYYY-MM-DD-<change-id>` exists and did not exist when Archive started, its content equals the verified change, every other active change and archive is unchanged, the spec updates are confirmed, and the other verified inputs are unchanged. A failed archive gate blocks the item.

#### Scenario: Change still active
- **WHEN** Archive is reported passed while the change is still active
- **THEN** the item is blocked at `archive` with `gate.change_still_active` and its box stays unchecked

#### Scenario: Two archives
- **WHEN** two archive directories match the change ID
- **THEN** the item is blocked with `gate.archive_ambiguous`

#### Scenario: Unrelated change archived
- **WHEN** an unrelated active change disappears during the Archive stage
- **THEN** the item is blocked with `gate.unrelated_change_touched`

#### Scenario: Spec merge missing
- **WHEN** the archived delta adds a requirement that the base specification does not contain
- **THEN** the item is blocked with `gate.specs_unconfirmed`

### Requirement: Item completion
After the Archive gate holds, Sinsekvo SHALL write the completion intent, record the item as `completed` at stage `done` with its archive path, verification evidence, definition digest and time, append `item.completed`, then re-validate the plan against the approval under the lock and set only that item's marker to `x`.

#### Scenario: One byte changes
- **WHEN** item `002` of a three-item plan completes
- **THEN** `plan.md` differs from its previous content in exactly the marker byte of item `002`, items `001` and `003` keep their markers, and `plan validate` reports the same digest and revision as before

#### Scenario: Plan edited concurrently
- **WHEN** `plan.md` is changed between re-validation and the write
- **THEN** the command exits with code 3 and the code `plan.changed_on_disk`, the file keeps the foreign content, and the item remains completed in the state with its box unchecked

#### Scenario: Not before the archive
- **WHEN** Archive is reported passed without an archive
- **THEN** no marker changes

### Requirement: Bounded failure policy
`failed` and `blocked` outcomes and failed gates SHALL close the open attempt with that result. A failed stage stays at its stage while its counted attempts are fewer than `execution.max_attempts_per_stage`, and is otherwise blocked with `attempts.exhausted`. Counted are the attempts under the current approval and, for Apply, only those of the current round. A `blocked` outcome blocks at once. A blocked target keeps its stage. An `interrupted` attempt keeps its number and is not counted.

#### Scenario: Retry within the budget
- **WHEN** the first Apply attempt fails and two attempts are allowed
- **THEN** the item stays `running` at `apply`, the failed attempt is recorded, and a second Apply attempt may be started

#### Scenario: Budget exhausted
- **WHEN** the second Apply attempt also fails
- **THEN** the item and the plan are `blocked`, the item's stage is `apply`, and `run next` reports the blocker

#### Scenario: Nothing completes by stopping
- **WHEN** an item fails or is blocked at any stage
- **THEN** its box stays unchecked, no later item can be started, and Archive cannot be started for it

#### Scenario: Interrupted attempt
- **WHEN** Apply attempt 1 was closed as `interrupted`, attempt 2 failed and two attempts are allowed
- **THEN** Apply attempt 3 may be started, and re-invoking Apply without a provenance change never closes or resets an attempt

#### Scenario: New round after a failed verification
- **WHEN** Apply attempt 1 failed, Apply attempt 2 passed, Verify attempt 1 failed with findings, and two attempts are allowed
- **THEN** Apply attempt 3 may be started, and if it fails, Apply attempt 4 may be started

#### Scenario: Round exhausted
- **WHEN** Apply attempts 3 and 4 of that round both fail
- **THEN** the item is blocked at `apply` with `attempts.exhausted`

### Requirement: Repair after failed verification
A `failed` Verify outcome SHALL be treated as repairable: it requires evidence with findings, invalidates the item's verification and returns the same item to `apply` in a new round, provided the Verify budget allows another attempt; otherwise the item is blocked at `verify` with `attempts.exhausted`. The Verify budget thereby bounds the number of repair rounds. A failed Verify gate keeps the item at `verify`.

#### Scenario: Defect found
- **WHEN** Verify fails with findings on its first attempt
- **THEN** the item is `running` at `apply` with no current verification, and Archive cannot be started until a new Verify attempt passes

#### Scenario: Repair succeeds
- **WHEN** the second Apply attempt passes and the second Verify attempt passes
- **THEN** Archive can be started and the verification it checks is the second one

#### Scenario: Repair exhausted
- **WHEN** the second Verify attempt also fails
- **THEN** the item is blocked at `verify` with `attempts.exhausted`

#### Scenario: Apply attempts of the first round do not prevent the repair
- **WHEN** the item needed both allowed Apply attempts to pass, and Verify attempt 1 then fails with findings
- **THEN** the item is `running` at `apply`, not blocked, and `run next` offers Apply attempt 3

### Requirement: Attempt provenance
Every attempt SHALL record the run ID, worker, requested model and effort from the run's routing snapshot, the configuration digest, and the observed model and effort given with the closing transition, or the literal `unknown` for a value not given. Times of start and finish and the approval digest are recorded with it.

#### Scenario: Observed values reported
- **WHEN** Apply is closed with `--observed-model opus --observed-effort medium`
- **THEN** the attempt records worker `sinsekvo-openspec-apply`, requested `opus`/`medium`, observed `opus`/`medium` and the configuration digest

#### Scenario: Observed values unknown
- **WHEN** an attempt is closed without observed values
- **THEN** both observed values are recorded as `unknown`

### Requirement: Provenance mismatch blocks
When a reported observed model or effort differs from the requested value, the transition SHALL record the attempt, block the target with the code `provenance.mismatch` and exit with code 3, whatever the outcome. An observed model `claude-<alias>-<suffix>` matches the requested alias `<alias>`.

#### Scenario: Different model reported
- **WHEN** Apply, requested as `opus`, is closed as passed with `--observed-model sonnet`
- **THEN** the item is blocked at `apply` and does not advance

#### Scenario: Resolved model identifier
- **WHEN** Apply, requested as `opus`, is closed with `--observed-model claude-opus-5-5`
- **THEN** no mismatch is reported

### Requirement: No destructive or upstream mutation by the CLI
The CLI MUST NOT run any Git command other than `status`, `ls-files` and `rev-parse`, and MUST NOT run any OpenSpec command that changes OpenSpec state. Rollback, reset, clean, checkout and stash are never performed.

#### Scenario: Git use during a complete run
- **WHEN** a plan is driven to completion, including failures and repairs
- **THEN** every Git invocation made by Sinsekvo is `status`, `ls-files` or `rev-parse`, and every OpenSpec invocation made by Sinsekvo is `--version`, `list`, `status`, `instructions apply` or `validate`

### Requirement: An Apply round begins when the item enters Apply
A new round of Apply attempts SHALL begin each time an item is set to the stage `apply`: when Propose passed, when a failed verification returned it, when Verify could not start because of open tasks, and when `run start` resumed it at `apply` after a failed verification. A retry within `apply` and the continuation of an open attempt begin no round.

#### Scenario: Retry
- **WHEN** Apply attempt 1 fails and attempt 2 is started
- **THEN** both attempts belong to the same round

#### Scenario: Return for open tasks
- **WHEN** both allowed Apply attempts were used, tasks were then added to the change, and starting Verify returned the item to `apply`
- **THEN** an Apply attempt may be started

#### Scenario: Re-invoking Apply
- **WHEN** a run is paused during `apply` and `run start` is invoked again
- **THEN** the round and its count are unchanged

### Requirement: An exhausted budget is named with its counts
The message of an `attempts.exhausted` blocker SHALL name the stage whose budget ran out, the number of attempts counted and the number allowed, in the form `` `<stage>` used <n> of <m> attempts ``, followed by the code and message of the last failure. `run next` and `status` report this message unchanged.

#### Scenario: Verify budget
- **WHEN** the second of two allowed Verify attempts fails with the summary `the calibration is off`
- **THEN** the blocker message starts with `` `verify` used 2 of 2 attempts `` and holds `[stage.failed] the calibration is off`

#### Scenario: Apply round
- **WHEN** both Apply attempts of a repair round fail
- **THEN** the blocker message starts with `` `apply` used 2 of 2 attempts ``

### Requirement: Verify starts only on a change without open tasks
Starting Verify for an item SHALL require OpenSpec to report no remaining task for the owned change. Otherwise no attempt is opened, the item returns to `apply` in a new round, a `stage.returned` event with the reason `verify.tasks_open` is recorded, and the command exits with code 3 and the code `verify.tasks_open`, naming the number of remaining tasks.

#### Scenario: Tasks added after Apply passed
- **WHEN** an item is at `verify` without an open attempt, seven tasks are added to its change, and Verify is started
- **THEN** the command exits with code 3 and the code `verify.tasks_open`, the item is `running` at `apply`, no Verify attempt was added, and `run next` offers the `apply` stage

#### Scenario: Complete change
- **WHEN** every task of the change is done and Verify is started
- **THEN** the Verify attempt opens as before

#### Scenario: Final stage
- **WHEN** the final verification is started
- **THEN** no task progress is read

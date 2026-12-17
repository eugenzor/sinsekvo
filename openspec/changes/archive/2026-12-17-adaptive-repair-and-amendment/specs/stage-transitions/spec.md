# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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

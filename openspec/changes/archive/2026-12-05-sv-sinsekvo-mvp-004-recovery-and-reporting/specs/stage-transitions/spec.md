# Spec Delta

## MODIFIED Requirements

### Requirement: Bounded failure policy
`failed` and `blocked` outcomes and failed gates SHALL close the open attempt with that result. A failed stage stays at its stage while its attempts under the current approval are fewer than `execution.max_attempts_per_stage`, and is otherwise blocked with `attempts.exhausted`. A `blocked` outcome blocks at once. A blocked target keeps its stage. An attempt closed as `interrupted` keeps its number and is not counted against the budget.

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

# final-acceptance Specification

## Purpose

Defines the final initiative verification that follows the last archived item and the only way a plan becomes completed: independent verification evidence, the completion of the state and the completion record in `metadata.json`.

## Requirements

### Requirement: Final stage address
The final verification stage SHALL be addressed with `--final` in place of an item ID in `run transition` and `run context`, with `--stage verify`. It can be started only when every item is completed and checked.

#### Scenario: Final started too early
- **WHEN** an item is not completed and `run transition <plan-id> --final --stage verify --outcome started` is submitted
- **THEN** the command exits with code 2 and the code `transition.invalid`

#### Scenario: Item ID and final together
- **WHEN** both an item ID and `--final` are given
- **THEN** the command exits with code 2

### Requirement: Independent final routing and checks
The final stage SHALL use the verification worker, model and effort of the run's routing snapshot, never the Apply settings, and its configured checks are `verification.final_checks`.

#### Scenario: Different Apply and verification settings
- **WHEN** Apply is configured as `opus`/`medium` and verification as `sonnet`/`low`
- **THEN** `run next` offers the final stage with worker `sinsekvo-verify`, model `sonnet` and effort `low`

### Requirement: Final gate
The final stage SHALL pass only with passed verification evidence for item null that lists at least one check, includes every configured final check, reports exit code 0 for every check, maps every plan-level acceptance criterion exactly once as met with evidence, and carries a fingerprint equal to the current one, while `report.md` exists in the plan directory.

#### Scenario: Missing report
- **WHEN** the final stage is reported passed while `sinsekvo/plans/<plan-id>/report.md` does not exist
- **THEN** the attempt fails with `gate.report_missing` and the plan is not completed

#### Scenario: Plan criterion unmapped
- **WHEN** the final evidence omits one plan-level acceptance criterion
- **THEN** the attempt fails with `gate.criteria_unmapped`

### Requirement: Completion on success
When the final gate holds, Sinsekvo SHALL write the final completion intent, set the plan status to `completed` and `completedAt` in the state, append `plan.completed`, and write the completion record of `metadata.json` with the same time, the accepted approval digest and version, and the report path `report.md`. Missing metadata is created first.

#### Scenario: Plan completed
- **WHEN** the final stage passes
- **THEN** the status is `completed`, `completedAt` in `state.json` equals `completion.completedAt` in `metadata.json`, and the completion record holds the approved digest and `report.md`

#### Scenario: Plan without metadata
- **WHEN** the plan directory had no `metadata.json`
- **THEN** it is created with `createdAt` and `updatedAt` equal to the completion time and the completion record

#### Scenario: Further transitions refused
- **WHEN** a transition is submitted for a completed plan
- **THEN** it exits with code 2 and nothing is written

### Requirement: Failure leaves the plan non-complete
A `failed` or `blocked` final outcome, or a failed final gate, SHALL record the attempt and set the final stage and the plan to `blocked`. `completedAt` stays null, no completion record is written, and the item checkboxes are left as they are.

#### Scenario: Failed final verification with every box checked
- **WHEN** every item is completed and checked and the final verification fails
- **THEN** the plan is `blocked`, `completedAt` is null, `metadata.json` has no completion record, every box is still checked, and `run next` reports the final blocker

### Requirement: Corrective items after a failed final verification
A re-approved plan that appends corrective items SHALL run those items before the final stage is offered again, and the final stage's attempt budget counts only attempts under the current approval.

#### Scenario: Corrective item
- **WHEN** final verification failed twice with two attempts allowed, a corrective item is appended, the plan is re-approved and started
- **THEN** `run next` offers the corrective item with an unchecked box first, and after it completes the final stage is offered again

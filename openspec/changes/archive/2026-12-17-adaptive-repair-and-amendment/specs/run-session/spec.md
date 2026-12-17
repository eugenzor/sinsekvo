# Spec Delta

## ADDED Requirements

### Requirement: A failed verification resumes at Apply
When `run start` resumes an item that is blocked at `verify` and whose last Verify attempt was closed as `failed` by the verifier's verdict, it SHALL set the item to `running` at `apply` in a new round with no current verification, so that the findings are repaired before Verify runs again. An item whose last Verify attempt was closed as `blocked` or failed its gate resumes at `verify`.

#### Scenario: Re-approved plan after exhausted repairs
- **WHEN** an item was blocked at `verify` with `attempts.exhausted` after a failed verdict, a revised plan that leaves the item's definition unchanged is approved, and `run start` is invoked
- **THEN** `run next` offers the `apply` stage of that item, and its context names the failed verification evidence

#### Scenario: Blocked verdict
- **WHEN** the verifier closed Verify as `blocked` because a required check was unavailable, and `run start` is invoked with budget left
- **THEN** the item is `running` at `verify`

#### Scenario: Start reports the return
- **WHEN** `run start --json` resumes an item at `apply` in this way
- **THEN** the `run.started` event and the output name the item among the targets returned to Apply, and exactly one transition was written

### Requirement: A raised attempt limit applies to a blocked item
`run start` SHALL measure every budget against the `execution.max_attempts_per_stage` of the current configuration, so that a raised limit lets an item continue that was blocked with `attempts.exhausted` under a lower one. The changed configuration is acknowledged like any other provenance change.

#### Scenario: Limit raised from 2 to 4
- **WHEN** an item was blocked at `verify` with `attempts.exhausted` under a limit of 2, the limit is set to 4, and `run start` is invoked with the provenance acknowledgement
- **THEN** the run starts and the item is resumed

#### Scenario: Limit unchanged
- **WHEN** nothing changed since the block
- **THEN** `run start` exits with code 3 and the code `run.blocked`

### Requirement: The refusal of a blocked plan names the cause and the remedies
When `run start` refuses with `run.blocked`, the message SHALL name each target it cannot resume with its stage, blocker code and message. For a target whose budget is exhausted the remediation SHALL name both remedies: approving a revised plan, or raising `execution.max_attempts_per_stage` in `sinsekvo/config.yaml`. For a blocker that needs a decision it names only the approval of a revised plan.

#### Scenario: Budget exhausted
- **WHEN** `run start` refuses because the Verify budget of item `033` is exhausted
- **THEN** stderr names item `033`, the stage `verify` and the attempts used and allowed, and the remediation names the plan revision and `execution.max_attempts_per_stage`

#### Scenario: Provenance mismatch
- **WHEN** `run start` refuses because an item is blocked with `provenance.mismatch` under the current approval
- **THEN** the remediation does not name the attempt limit

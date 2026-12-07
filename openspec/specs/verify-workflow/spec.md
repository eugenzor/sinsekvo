# verify-workflow Specification

## Purpose

Defines how the bundled `sinsekvo-verify` skill independently verifies one plan item or a finished initiative, which evidence document it writes for the engine, and what it is never allowed to change.

## Requirements

### Requirement: Item verification is independent
For an item the `sinsekvo-verify` skill SHALL have the verifier work from the approved prompt, the acceptance criteria, the initiative context, the exact change ID, the change's proposal, design, specification and task artifacts and the actual implementation, and judge completeness and scope, correctness, regressions, edge cases, security and architectural consistency itself. Checked task boxes and the implementer's report are not proof.

#### Scenario: Inputs are named
- **WHEN** the skill is read
- **THEN** it names these inputs and states that task checkboxes and the worker's own claims prove nothing

#### Scenario: Verification in a real session
- **WHEN** an item's implementation is verified
- **THEN** the verification runs in the `sinsekvo-verify` worker, separate from the worker that implemented the change

### Requirement: Final verification covers the whole initiative
For the final stage the skill SHALL have the verifier work from the approved plan, the evidence and archive of every item and the current repository, and judge the initiative's acceptance criteria, cross-item integration and regressions.

#### Scenario: Final inputs are named
- **WHEN** the skill is read
- **THEN** it distinguishes the final stage from an item and names the plan's acceptance criteria and every item's archive as its inputs

### Requirement: Checks are run and recorded exactly
The skill SHALL have the verifier run every configured check with exactly the argument array `run context` reports, identify and run the relevant existing tests, run OpenSpec's strict validation for an active change, and record each command's argument array, exit code, start and end time. An empty list of configured checks does not waive verification.

#### Scenario: Configured check appears in the evidence
- **WHEN** an item check is configured and the item is verified
- **THEN** the evidence lists that check with the configured argument array and its exit code

#### Scenario: No configured checks
- **WHEN** no check is configured
- **THEN** the verifier still runs the relevant tests it found and records them, or reports `blocked` when no meaningful automated verification exists

### Requirement: Every criterion is mapped to evidence
The skill SHALL have the verifier report each acceptance criterion of the target exactly once, word for word, as met or unmet with the observations that show it.

#### Scenario: Criteria of an item
- **WHEN** an item with two acceptance criteria passes verification
- **THEN** the evidence holds two criterion results whose texts equal the criteria of `run context`

### Requirement: Verdict rules
The skill SHALL allow the verdict `passed` only when every check passed, every criterion is met with evidence and no critical or major finding remains. Otherwise the verdict is `failed`, with at least one finding that states severity, file reference where applicable and what to repair, or `blocked` when verification cannot be performed or the correction would expand the scope.

#### Scenario: Unmet criterion
- **WHEN** a criterion is not met
- **THEN** the verdict is not `passed`

#### Scenario: Required check unavailable
- **WHEN** a configured check cannot be run
- **THEN** the verdict is `blocked` or `failed`, never `passed`

### Requirement: Evidence follows the engine's schema
The skill SHALL have the verifier write one evidence document to the evidence path `run context` reports, in the engine's verification schema, with the fingerprint that `sinsekvo run context` reports after the last check ran. The skill SHALL contain a complete example for a passed and for a failed verification.

#### Scenario: Evidence is accepted
- **WHEN** the verifier's evidence for a passed item is submitted with `run transition`
- **THEN** the command line accepts it without a schema or fingerprint error

#### Scenario: Examples validate
- **WHEN** the evidence examples of the skill are checked against the engine's evidence schema
- **THEN** each one validates

### Requirement: Verification changes nothing it judges
The skill MUST NOT have the verifier edit application code or tests, OpenSpec artifacts or specifications, task or plan checkboxes, or archive a change. It writes only its evidence file in the plan's runtime evidence directory; files that the checks themselves generate are the only other effect.

#### Scenario: Worktree after verification
- **WHEN** a verification has finished in a real session
- **THEN** the source and the change are byte for byte what they were before it, as the unchanged fingerprint shows

#### Scenario: Defect found
- **WHEN** the verifier finds a defect
- **THEN** it reports the defect as a finding and repairs nothing

### Requirement: Verification is native
The skill SHALL be the only verification workflow used: it MUST NOT direct the verifier to an OpenSpec verify skill or to any other verify skill, and it SHALL state that OpenSpec's structural validation is one input of the verdict, not the verdict.

#### Scenario: No upstream verify skill installed
- **WHEN** a plan is applied in an environment without any OpenSpec verify skill
- **THEN** every item and the final stage are verified through `sinsekvo-verify`, and no item is archived without passed verification evidence

# Spec Delta

## MODIFIED Requirements

### Requirement: Verdict rules
The skill SHALL allow the verdict `passed` only when every check passed, every criterion is met with evidence and no critical or major finding remains. Otherwise the verdict is `failed`, with at least one finding that states severity, file reference where applicable and what to repair, or `blocked` when verification cannot be performed or the correction would need more than the item's scope and the repair policy of the context allow.

#### Scenario: Unmet criterion
- **WHEN** a criterion is not met
- **THEN** the verdict is not `passed`

#### Scenario: Required check unavailable
- **WHEN** a configured check cannot be run
- **THEN** the verdict is `blocked` or `failed`, never `passed`

#### Scenario: Failure outside the item, inside the policy
- **WHEN** the only failing check is a test the item did not cause to fail, its repair lies in a file that a pattern of `adaptiveRepair.paths` matches, and `adaptiveRepair.remaining` is at least 1
- **THEN** the verdict is `failed`, not `blocked`

#### Scenario: Failure outside the item, outside the policy
- **WHEN** the repair of such a failure needs a file that no pattern matches, or `remaining` is 0
- **THEN** the verdict is `blocked`, and the evidence names the file and the repair

## ADDED Requirements

### Requirement: Failing checks are classified by origin
For an item, the skill SHALL have the verifier decide for every failing check and every regression whether the item caused it: by running the failing test alone and repeatedly, and by comparing the failure's files with the files the item changed. A failure the item did not cause is reported as a finding with the origin `outside` and the file to repair, with the observations that show it. A failure whose cause is not established counts as the item's.

#### Scenario: Flaky test of an earlier item
- **WHEN** a test of an archived item fails in the full run, the item's change touches neither the test nor what it imports, and the verifier measured the cause in the test's own fixture
- **THEN** the evidence holds a finding with the origin `outside`, the fixture as `file`, the measured cause in its message, and `schemaVersion` 2

#### Scenario: Regression caused by the item
- **WHEN** a test of an earlier item fails because the item changed the behavior it asserts
- **THEN** the finding has the origin `item`, and no repair of the test is suggested

#### Scenario: Cause unclear
- **WHEN** the verifier cannot show whether the item caused a failure
- **THEN** the finding has the origin `item`

### Requirement: Adaptive repairs are reviewed
When the context lists recorded adaptive repairs of the item, the skill SHALL have the verifier review the change of every repaired file. A repair that removes, skips or weakens what a test asserts about specified behavior, or that changes specified behavior, is a major finding with the origin `item`, so the verdict is not `passed`.

#### Scenario: Legitimate repair
- **WHEN** the repair moved the installation of a signal handler before slow imports in a test stub and the test asserts the same as before
- **THEN** the review names the repair and reports no finding on its account

#### Scenario: Weakened test
- **WHEN** the repair deleted an assertion or marked the failing test as skipped
- **THEN** the verdict is `failed` with a major finding that names the file

#### Scenario: No recorded repair
- **WHEN** `adaptiveRepair.recorded` is empty
- **THEN** the verifier reviews no repair

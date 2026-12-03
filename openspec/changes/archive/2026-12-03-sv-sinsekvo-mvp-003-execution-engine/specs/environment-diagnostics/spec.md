## ADDED Requirements

### Requirement: Git work tree check
The check `repository.git` SHALL report whether the repository root lies inside a Git work tree and Git can be run. For `doctor` a negative result is a warning, because only execution needs Git; for execution preflight it is an error.

#### Scenario: Git repository
- **WHEN** the repository root is inside a Git work tree
- **THEN** `repository.git` passes

#### Scenario: Doctor outside Git
- **WHEN** `doctor` runs in an initialized OpenSpec repository that is not a Git work tree
- **THEN** `repository.git` reports a warning stating that `run start` requires Git, and `doctor` exits with code 0 when nothing else fails

#### Scenario: Execution outside Git
- **WHEN** `run start` runs its preflight in a repository that is not a Git work tree
- **THEN** the same check reports an error and `run start` exits with code 4

### Requirement: Execution policy check
The check `execution.policy` SHALL report an error when `execution.stop_on_failure` is false, because execution is sequential and always stops at the first blocked item, so the setting cannot be honored.

#### Scenario: Unsupported policy
- **WHEN** `sinsekvo/config.yaml` sets `execution.stop_on_failure: false`
- **THEN** `doctor` reports an error for `execution.policy` with a remediation to set it to true, and exits with code 4

#### Scenario: Default policy
- **WHEN** the configuration keeps the default `stop_on_failure: true`
- **THEN** `execution.policy` passes

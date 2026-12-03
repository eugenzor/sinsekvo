# environment-diagnostics Specification

## Purpose

Defines what `sinsekvo doctor` checks in a repository and its environment, and how it reports findings so that a developer or agent knows whether Sinsekvo can run and how to fix it when it cannot.

## Requirements

### Requirement: Diagnostic report
`sinsekvo doctor` SHALL run every registered check and report each finding with the check identifier, a severity of `error`, `warning` or `info`, a message and, for errors and warnings, a remediation.

#### Scenario: Healthy repository
- **WHEN** `sinsekvo doctor` is run in an initialized repository with a compatible OpenSpec setup
- **THEN** every check is reported as passed and no error finding is present

#### Scenario: Finding carries a remediation
- **WHEN** a check reports an error or a warning
- **THEN** the finding names the check, describes the problem and states how to resolve it

### Requirement: Diagnostic exit status
`sinsekvo doctor` SHALL exit with code 0 when no finding has severity `error` and with code 4 when at least one does.

#### Scenario: Warnings only
- **WHEN** the only findings are warnings, such as an untested OpenSpec release within the supported range
- **THEN** the command exits with code 0

#### Scenario: Blocking finding
- **WHEN** at least one finding has severity `error`
- **THEN** the command exits with code 4

### Requirement: Structured diagnostic output
`sinsekvo doctor --json` SHALL print one JSON object containing the check results, all findings, the resolved stage routing, the configuration digest and the OpenSpec compatibility result.

#### Scenario: Resolved stages and digest
- **WHEN** `sinsekvo doctor --json` is run with a valid configuration
- **THEN** the object lists the worker, model and effort for Explore, Propose, Apply, Verify and Archive and includes the configuration digest

#### Scenario: OpenSpec compatibility
- **WHEN** `sinsekvo doctor --json` is run
- **THEN** the object reports the OpenSpec executable, detected version, compatibility classification, root, schema and each required workflow skill with whether and where it was found

#### Scenario: Structured output with blocking findings
- **WHEN** `sinsekvo doctor --json` finds an error
- **THEN** stdout is still exactly one JSON object describing the findings, diagnostics go to stderr, and the exit code is 4

### Requirement: Environment coverage
`sinsekvo doctor` SHALL check the repository root, the initialized project layout, configuration validity, legacy configuration entries, stage routing, the OpenSpec executable, version compatibility, OpenSpec root and schema, the usability of OpenSpec's structured output, and the required workflow skills.

#### Scenario: Repository not initialized
- **WHEN** the repository has no `sinsekvo/` layout
- **THEN** an error finding advises running `sinsekvo init`

#### Scenario: Invalid configuration
- **WHEN** `sinsekvo/config.yaml` is invalid
- **THEN** an error finding names the offending key

#### Scenario: Legacy verify override
- **WHEN** the configuration contains a legacy `openspec.models.verify` entry
- **THEN** an error finding states that it must be migrated to the `verification` settings

#### Scenario: Unsupported OpenSpec version
- **WHEN** the OpenSpec executable reports a version outside the supported range
- **THEN** an error finding reports the detected version and the supported range, and the command exits with code 4

#### Scenario: Malformed OpenSpec output
- **WHEN** the OpenSpec executable returns malformed JSON for a structured command
- **THEN** an error finding identifies the command and advises installing a supported release, and the command exits with code 4

#### Scenario: Missing workflow skill
- **WHEN** a required OpenSpec workflow skill is not installed
- **THEN** an error finding names the missing skill and explains how to restore it with OpenSpec's own tooling, and the command exits with code 4

#### Scenario: OpenSpec executable missing
- **WHEN** the OpenSpec executable cannot be located
- **THEN** an error finding explains how to install OpenSpec and the command exits with code 4

### Requirement: Dependent checks are skipped, not failed
When a check cannot run because a check it depends on failed, it SHALL be reported as skipped and MUST NOT produce an additional error.

#### Scenario: Version unknown because the executable is missing
- **WHEN** the OpenSpec executable is missing
- **THEN** the version, structured-output and root checks are reported as skipped and only the executable check reports an error

### Requirement: Diagnostics are read-only
`sinsekvo doctor` MUST NOT create, modify or delete any file and MUST NOT install or reconfigure anything.

#### Scenario: Repository is unchanged
- **WHEN** `sinsekvo doctor` is run in any repository state
- **THEN** every file in the repository is byte-identical to its previous state and no new file exists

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

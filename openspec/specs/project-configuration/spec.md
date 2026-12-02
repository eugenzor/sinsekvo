# project-configuration Specification

## Purpose

Defines the project-local `sinsekvo/config.yaml` contract: its defaults, validation, digest and how each lifecycle stage resolves to a worker, model and reasoning effort.

## Requirements

### Requirement: Bundled default configuration
The package SHALL bundle a default configuration whose values match the documented defaults exactly.

#### Scenario: Default stage models
- **WHEN** the bundled default configuration is resolved
- **THEN** Explore and Propose resolve to model `fable` with effort `high`, Apply and Archive resolve to model `opus` with effort `medium`, and verification resolves to model `fable` with effort `high`

#### Scenario: Default settings
- **WHEN** the bundled default configuration is resolved
- **THEN** it has schema version 1, OpenSpec root `openspec`, executable `openspec`, profile `core`, schema `spec-driven`, provider `claude-code`, delegation `native-subagent`, two attempts per stage, stop on failure enabled, dirty worktree disallowed, automatic plan archival disabled, and empty item and final check lists

### Requirement: Strict validation
Loading a configuration SHALL reject unknown keys, wrong value types, unsupported schema versions, unsafe YAML constructs and out-of-range values, and SHALL name the offending key.

#### Scenario: Unknown key
- **WHEN** the configuration contains a key that the schema does not define
- **THEN** loading fails as invalid input with exit code 2 and the message names the key path

#### Scenario: Unsupported schema version
- **WHEN** `schema_version` is not a supported version
- **THEN** loading fails with exit code 2 and states that an explicit migration is required

#### Scenario: Malformed YAML
- **WHEN** the file is not valid YAML, is not a mapping, or uses a YAML tag that would construct arbitrary objects
- **THEN** loading fails with exit code 2 and nothing is executed or instantiated from the file

#### Scenario: Invalid attempt limit
- **WHEN** `execution.max_attempts_per_stage` is zero, negative or not an integer
- **THEN** loading fails with exit code 2

### Requirement: Defaults for omitted values
Values omitted from a configuration file SHALL resolve from the bundled defaults, and loading MUST NOT modify the file.

#### Scenario: Partial configuration
- **WHEN** a configuration file defines only `schema_version` and one stage model
- **THEN** every other value resolves from the defaults and the explicitly set value is kept

#### Scenario: File is not rewritten
- **WHEN** a configuration with omitted values is loaded
- **THEN** the file's bytes are unchanged afterwards

### Requirement: Stage routing resolution
Each lifecycle stage SHALL resolve to a worker name, a requested model and a requested effort: Explore, Propose, Apply and Archive from `openspec.models`, and Verify from `verification`.

#### Scenario: Worker names
- **WHEN** the stages are resolved
- **THEN** the workers are `sinsekvo-openspec-explore`, `sinsekvo-openspec-propose`, `sinsekvo-openspec-apply`, `sinsekvo-verify` and `sinsekvo-openspec-archive`

#### Scenario: Custom stage settings
- **WHEN** the Apply stage is configured with model `sonnet` and effort `low`
- **THEN** the Apply stage resolves to exactly that model and effort and the other stages keep their own settings

### Requirement: Independent verification routing
Verification settings SHALL be resolved independently of every OpenSpec stage and SHALL default to model `fable` and effort `high` when omitted.

#### Scenario: Verification omitted while Apply is customized
- **WHEN** Apply is configured with model `sonnet` and effort `low` and the `verification` model and effort are omitted
- **THEN** verification resolves to model `fable` with effort `high`

#### Scenario: Verification configured differently from Apply
- **WHEN** verification is configured with model `opus` and effort `max` and Apply with model `sonnet` and effort `medium`
- **THEN** each stage resolves to its own configured values

### Requirement: Model and effort values
Every resolved stage SHALL have a non-empty model identifier and an effort that is one of `low`, `medium`, `high`, `xhigh` or `max`.

#### Scenario: Unsupported effort
- **WHEN** a stage effort is `extreme`
- **THEN** loading fails with exit code 2 and lists the supported effort values

#### Scenario: Empty model
- **WHEN** a stage model is an empty string or contains whitespace
- **THEN** loading fails with exit code 2

#### Scenario: Full model identifier
- **WHEN** a stage model is a full model identifier instead of an alias
- **THEN** it is accepted and passed through unchanged

### Requirement: Codex requires explicit models
When the provider is `codex`, every stage SHALL have an explicitly configured model that is not a Claude alias; defaults MUST NOT be applied to Codex stages.

#### Scenario: Codex with default models
- **WHEN** the provider is `codex` and the stage models are omitted or left at the Claude defaults
- **THEN** stage resolution reports missing Codex model mappings and names every affected stage

#### Scenario: Codex with explicit models
- **WHEN** the provider is `codex` and every stage, including verification, has an explicit non-Claude model
- **THEN** stage resolution succeeds with those models

### Requirement: Legacy verify override detection
A legacy `openspec.models.verify` entry SHALL be detected and reported as requiring migration; it MUST NOT be applied to verification or rewritten silently.

#### Scenario: Legacy override present
- **WHEN** the configuration contains `openspec.models.verify`
- **THEN** the configuration loads, verification still resolves from `verification` or its defaults, and a legacy-override finding names the key and the required migration

#### Scenario: Legacy override is left in place
- **WHEN** a configuration with a legacy override is loaded
- **THEN** the file's bytes are unchanged afterwards

### Requirement: Verification checks as argument arrays
`verification.item_checks` and `verification.final_checks` SHALL each be a list of commands, where every command is a non-empty array of non-empty strings.

#### Scenario: Valid checks
- **WHEN** `item_checks` contains `["uv", "run", "pytest", "-q"]`
- **THEN** the configuration loads and exposes that command as an argument array

#### Scenario: Shell string instead of an array
- **WHEN** a check is given as the single string `uv run pytest -q`
- **THEN** loading fails with exit code 2

### Requirement: Contained OpenSpec root
`openspec.root` SHALL be a relative path that resolves inside the repository root.

#### Scenario: Root escaping the repository
- **WHEN** `openspec.root` is `../other` or an absolute path
- **THEN** loading fails with exit code 2

### Requirement: Configuration digest
The resolved configuration SHALL have a stable SHA-256 digest that depends only on its resolved values.

#### Scenario: Formatting does not change the digest
- **WHEN** two configuration files differ only in comments, key order, whitespace or in omitting values that equal the defaults
- **THEN** their digests are identical

#### Scenario: A value change changes the digest
- **WHEN** any resolved value, such as a stage effort, differs between two configurations
- **THEN** their digests differ

#### Scenario: Digest format
- **WHEN** the digest is reported
- **THEN** it has the form `sha256:` followed by 64 lowercase hexadecimal characters

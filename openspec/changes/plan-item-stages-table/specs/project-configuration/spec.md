# Spec Delta

## MODIFIED Requirements

### Requirement: Bundled default configuration
The package SHALL bundle a default configuration whose values match the documented defaults exactly.

#### Scenario: Default stage models
- **WHEN** the bundled default configuration is resolved
- **THEN** Explore and Propose resolve to model `fable` with effort `high`, Apply resolves to model `opus` with effort `medium`, Archive resolves to model `sonnet` with effort `medium`, and verification resolves to model `fable` with effort `high`

#### Scenario: Default settings
- **WHEN** the bundled default configuration is resolved
- **THEN** it has schema version 1, OpenSpec root `openspec`, executable `openspec`, profile `core`, schema `spec-driven`, provider `claude-code`, delegation `native-subagent`, two attempts per stage, stop on failure enabled, dirty worktree disallowed, automatic plan archival disabled, automatic commits enabled, the adaptive repair patterns `tests/**`, `test/**`, `**/__tests__/**`, `**/*.test.*` and `**/*.spec.*`, at most five adaptive repairs per plan, empty item and final check lists, and an empty `pricing` mapping

#### Scenario: Configuration written before the setting existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `execution.auto_commit` is loaded
- **THEN** the setting resolves to `true`, and an explicit `openspec.models.archive.model` in that file keeps its value

#### Scenario: Configuration written before adaptive repair existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `execution.adaptive_repair` is loaded
- **THEN** both of its settings resolve to the bundled defaults, and the file's bytes are unchanged

#### Scenario: Configuration written before pricing existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `pricing` is loaded
- **THEN** `pricing` resolves to an empty mapping, and the file's bytes are unchanged

### Requirement: Configuration digest
The resolved configuration SHALL have a stable SHA-256 digest that depends only on its resolved values other than `pricing`. The rates do not affect how a stage is executed, so changing them MUST NOT change the digest.

#### Scenario: Formatting does not change the digest
- **WHEN** two configuration files differ only in comments, key order, whitespace or in omitting values that equal the defaults
- **THEN** their digests are identical

#### Scenario: A value change changes the digest
- **WHEN** any resolved value other than a rate, such as a stage effort, differs between two configurations
- **THEN** their digests differ

#### Scenario: Digest format
- **WHEN** the digest is reported
- **THEN** it has the form `sha256:` followed by 64 lowercase hexadecimal characters

#### Scenario: Rates do not change the digest
- **WHEN** two configurations differ only in `pricing`
- **THEN** their digests are identical, and the digest of a configuration without `pricing` equals the digest it had before the key existed

#### Scenario: Rates entered during a plan
- **WHEN** rates are added to `pricing` between two runs of a plan
- **THEN** `run start` continues without asking for an acknowledgement of changed provenance

## ADDED Requirements

### Requirement: Pricing rates
The configuration SHALL accept an optional mapping `pricing` from a model identifier to the four rates `input`, `output`, `cache_write` and `cache_read`, in US dollars per million tokens. An entry MUST hold all four rates, each a number that is zero or greater, and the model identifier MUST be a valid model identifier. Anything else is rejected like any other invalid value, naming the key path. No rate is bundled.

#### Scenario: Valid entry
- **WHEN** `pricing` holds one model with the rates 10, 50, 12.5 and 1
- **THEN** the configuration loads and resolves those four rates for that model

#### Scenario: Missing rate
- **WHEN** an entry of `pricing` lacks `cache_read`
- **THEN** loading fails with exit code 2 and the message names `pricing.<model>.cache_read`

#### Scenario: Negative or non-numeric rate
- **WHEN** a rate is negative, a text or a boolean
- **THEN** loading fails with exit code 2 and the message names the key path

#### Scenario: Unknown rate name
- **WHEN** an entry holds a key other than the four rates
- **THEN** loading fails with exit code 2 and the message names the key path

#### Scenario: Model matched exactly
- **WHEN** `pricing` holds rates for `claude-opus-5-5` and a usage names `claude-opus-5-5-20260101`
- **THEN** that model has no rates

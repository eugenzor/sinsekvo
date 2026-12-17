# Spec Delta

## MODIFIED Requirements

### Requirement: Bundled default configuration
The package SHALL bundle a default configuration whose values match the documented defaults exactly.

#### Scenario: Default stage models
- **WHEN** the bundled default configuration is resolved
- **THEN** Explore and Propose resolve to model `fable` with effort `high`, Apply resolves to model `opus` with effort `medium`, Archive resolves to model `sonnet` with effort `medium`, and verification resolves to model `fable` with effort `high`

#### Scenario: Default settings
- **WHEN** the bundled default configuration is resolved
- **THEN** it has schema version 1, OpenSpec root `openspec`, executable `openspec`, profile `core`, schema `spec-driven`, provider `claude-code`, delegation `native-subagent`, two attempts per stage, stop on failure enabled, dirty worktree disallowed, automatic plan archival disabled, automatic commits enabled, the adaptive repair patterns `tests/**`, `test/**`, `**/__tests__/**`, `**/*.test.*` and `**/*.spec.*`, at most five adaptive repairs per plan, and empty item and final check lists

#### Scenario: Configuration written before the setting existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `execution.auto_commit` is loaded
- **THEN** the setting resolves to `true`, and an explicit `openspec.models.archive.model` in that file keeps its value

#### Scenario: Configuration written before adaptive repair existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `execution.adaptive_repair` is loaded
- **THEN** both of its settings resolve to the bundled defaults, and the file's bytes are unchanged

## ADDED Requirements

### Requirement: Adaptive repair settings
`execution.adaptive_repair.paths` SHALL be a list of path patterns and `execution.adaptive_repair.max_per_plan` an integer of at least 1. A pattern is a non-empty relative path with `/` as its separator, without a leading `/`, a backslash or a `..` segment. A list in the file replaces the default list as a whole, and an empty list is valid and turns adaptive repair off.

#### Scenario: Project patterns
- **WHEN** `paths` is `["spec/**", "features/**"]`
- **THEN** the configuration loads with exactly those two patterns and none of the defaults

#### Scenario: Turned off
- **WHEN** `paths` is `[]`
- **THEN** the configuration loads with no pattern

#### Scenario: Unsafe pattern
- **WHEN** a pattern is `../other/**`, `/etc/**` or an empty string
- **THEN** loading fails with exit code 2 and names `execution.adaptive_repair.paths`

#### Scenario: Invalid limit
- **WHEN** `max_per_plan` is zero, negative or not an integer
- **THEN** loading fails with exit code 2 and names `execution.adaptive_repair.max_per_plan`

#### Scenario: Setting changes the digest
- **WHEN** two configurations differ only in one adaptive repair pattern
- **THEN** their configuration digests differ

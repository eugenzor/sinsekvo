# Spec Delta

## MODIFIED Requirements

### Requirement: Bundled default configuration
The package SHALL bundle a default configuration whose values match the documented defaults exactly.

#### Scenario: Default stage models
- **WHEN** the bundled default configuration is resolved
- **THEN** Explore and Propose resolve to model `fable` with effort `high`, Apply resolves to model `opus` with effort `medium`, Archive resolves to model `sonnet` with effort `medium`, and verification resolves to model `fable` with effort `high`

#### Scenario: Default settings
- **WHEN** the bundled default configuration is resolved
- **THEN** it has schema version 1, OpenSpec root `openspec`, executable `openspec`, profile `core`, schema `spec-driven`, provider `claude-code`, delegation `native-subagent`, two attempts per stage, stop on failure enabled, dirty worktree disallowed, automatic plan archival disabled, automatic commits enabled, and empty item and final check lists

#### Scenario: Configuration written before the setting existed
- **WHEN** a `sinsekvo/config.yaml` that does not name `execution.auto_commit` is loaded
- **THEN** the setting resolves to `true`, and an explicit `openspec.models.archive.model` in that file keeps its value

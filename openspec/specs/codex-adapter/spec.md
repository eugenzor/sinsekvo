# codex-adapter Specification

## Purpose

Defines where Sinsekvo installs its assets for Codex and how it renders Codex agent definitions from the explicit, provider-specific model mapping, so that a Claude model name is never sent to Codex.

## Requirements

### Requirement: Codex installation paths
The Codex adapter SHALL install every file of a bundled skill below `.agents/skills/<skill-name>/` and each agent definition as `.codex/agents/<worker-name>.toml`. It SHALL manage no file outside these two directories and SHALL install no command wrapper, because Codex invokes a skill by its name as `$<skill-name>`.

#### Scenario: Skill path
- **WHEN** the bundle lists the skill `sinsekvo-apply` with the file `SKILL.md` and Codex is selected
- **THEN** it is installed as `.agents/skills/sinsekvo-apply/SKILL.md` with the bundled bytes

#### Scenario: Both adapters
- **WHEN** `claude` and `codex` are both selected
- **THEN** each skill file is installed once below `.claude/skills/` and once below `.agents/skills/`, and the manifest records both copies under their adapters

#### Scenario: No command wrapper
- **WHEN** the bundle lists command wrappers and only Codex is selected
- **THEN** no command wrapper is installed

### Requirement: Codex agent definitions
Each Codex definition SHALL be a TOML file with exactly the keys `name` (the worker name), `description` and `developer_instructions` (from the template), `model` and `model_reasoning_effort` (the stage's entry in `codex.models`). The file SHALL parse as TOML to exactly those five values, and both `model` and `model_reasoning_effort` are always written.

#### Scenario: Rendered definition
- **WHEN** `codex.models.apply` is `model: gpt-6.2-sol` and `effort: high` and the definitions are rendered
- **THEN** `.codex/agents/sinsekvo-openspec-apply.toml` parses to `name` `sinsekvo-openspec-apply`, that model and `model_reasoning_effort` `high`, with the template's description and instructions

#### Scenario: Instructions with quotes and line breaks
- **WHEN** a template's instructions contain double quotes, backslashes and several lines
- **THEN** parsing the rendered file returns the instructions unchanged

### Requirement: No definition without a mapping
A Codex definition MUST NOT be rendered from `openspec.models`, from `verification` or from any default. While a stage has no usable entry in `codex.models`, none of the Codex definitions is written, the skills are still installed, and the installation is reported as not synchronized.

#### Scenario: Codex selected without mappings
- **WHEN** `sinsekvo init --tools codex` is run in a fresh OpenSpec repository
- **THEN** it exits with code 0, installs the Codex skills, writes no file under `.codex/agents/`, and warns that the Codex model mappings are missing and how to supply them

#### Scenario: Mappings added later
- **WHEN** the five entries are added to `codex.models` and `sinsekvo update` is run
- **THEN** the five definitions are written with the mapped models and efforts

#### Scenario: Claude alias in a mapping
- **WHEN** `codex.models.verify.model` is `fable` or an identifier that starts with `claude-`
- **THEN** the stage counts as unmapped and no Codex definition is written

### Requirement: Codex session restart advice
After a run that changed Codex assets, the report SHALL state that changed skills are detected by a running Codex session, that a new session is required for changed agent definitions, and that Codex loads `.codex/agents/` only in a project the user trusts.

#### Scenario: Definitions written
- **WHEN** `sinsekvo update` writes Codex definitions
- **THEN** the report states that Codex must be restarted and that the project must be trusted

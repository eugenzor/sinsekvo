# Spec Delta

## MODIFIED Requirements

### Requirement: Subagent definitions carry explicit model and effort
Each Claude Code definition SHALL be a Markdown file whose YAML frontmatter holds exactly `name`, `description`, `model` and `effort`, followed by the template's instructions. `name` is the worker name, `description` comes from the template, and `model` and `effort` are the resolved values of the definition's stage in the active configuration. The frontmatter SHALL parse as YAML to exactly those four values for any model identifier the configuration accepts.

#### Scenario: Default routing
- **WHEN** the definitions are rendered from the default configuration
- **THEN** explore and propose have `model: fable` and `effort: high`, apply has `model: opus` and `effort: medium`, archive has `model: sonnet` and `effort: medium`, and `sinsekvo-verify` has `model: fable` and `effort: high`

#### Scenario: Verification is independent of Apply
- **WHEN** Apply is configured with `sonnet` and `low` and verification with `opus` and `max`
- **THEN** `sinsekvo-openspec-apply.md` holds `sonnet` and `low`, and `sinsekvo-verify.md` holds `opus` and `max`

#### Scenario: Model identifier that needs quoting
- **WHEN** a stage model contains characters with a meaning in YAML, such as `claude-opus-5-5[1m]`
- **THEN** parsing the rendered frontmatter returns exactly that identifier

#### Scenario: Generated file is marked
- **WHEN** a definition is rendered
- **THEN** its frontmatter starts with a comment stating that the file is generated from `sinsekvo/config.yaml` and is refreshed by `sinsekvo update`

# claude-code-adapter Specification

## Purpose

Defines where Sinsekvo installs its assets for Claude Code and how it renders the model-aware subagent definitions and the command wrappers that Claude Code discovers in a repository.

## Requirements

### Requirement: Claude Code installation paths
The Claude Code adapter SHALL install every file of a bundled skill below `.claude/skills/<skill-name>/`, each subagent definition as `.claude/agents/<worker-name>.md`, and each command wrapper as `.claude/commands/sinsekvo/<workflow>.md`. It SHALL manage no file outside these three directories.

#### Scenario: Skill path
- **WHEN** the bundle lists the skill `sinsekvo-verify` with the file `SKILL.md`
- **THEN** it is installed as `.claude/skills/sinsekvo-verify/SKILL.md` with the bundled bytes

#### Scenario: Definition paths
- **WHEN** the definitions are rendered for Claude Code
- **THEN** the files are `.claude/agents/sinsekvo-openspec-explore.md`, `sinsekvo-openspec-propose.md`, `sinsekvo-openspec-apply.md`, `sinsekvo-verify.md` and `sinsekvo-openspec-archive.md`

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

### Requirement: Rendering is deterministic
Rendering the same template under the same stage settings SHALL produce the same bytes, and the rendered bytes SHALL depend on nothing but the template, the worker name and the stage's model and effort.

#### Scenario: Unrelated configuration change
- **WHEN** only `verification.item_checks` changes in the configuration
- **THEN** every rendered definition has the same bytes as before

#### Scenario: Stage change
- **WHEN** the effort of Apply changes from `medium` to `high`
- **THEN** only `sinsekvo-openspec-apply.md` renders to different bytes

### Requirement: Command wrappers provide the namespaced invocations
A command wrapper SHALL be installed as `.claude/commands/sinsekvo/<workflow>.md`, the path that provides the invocation `/sinsekvo:<workflow>`. Wrappers are optional: the adapter SHALL install exactly those the bundle lists and none when it lists none.

#### Scenario: Wrapper path
- **WHEN** the bundle lists a command wrapper for the workflow `explore`
- **THEN** it is installed as `.claude/commands/sinsekvo/explore.md` with the bundled bytes

#### Scenario: Bundle without wrappers
- **WHEN** the bundle lists no command wrapper
- **THEN** `.claude/commands/sinsekvo/` is not created

### Requirement: Claude Code session restart advice
After a run that changed Claude Code assets, the report SHALL state per kind what the host needs: changed skills and subagent definitions are picked up by a running session, with `/reload-skills` or a restart advised if a change does not appear, and changed command wrappers require a new session. A run that changed nothing reports that no restart is needed.

#### Scenario: Definitions re-rendered
- **WHEN** `sinsekvo update` re-renders definitions and changes nothing else
- **THEN** the report states that a running Claude Code session picks the change up and advises a restart only if it does not appear

#### Scenario: Nothing changed
- **WHEN** `sinsekvo update` changes no file
- **THEN** the report states that no restart is needed

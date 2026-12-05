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
`sinsekvo doctor --json` SHALL print one JSON object containing the check results, all findings, the resolved stage routing, the configuration digest, the OpenSpec compatibility result, the installed managed assets with their versions, and the detected host overrides.

#### Scenario: Resolved stages and digest
- **WHEN** `sinsekvo doctor --json` is run with a valid configuration
- **THEN** the object lists the worker, model and effort for Explore, Propose, Apply, Verify and Archive and includes the configuration digest

#### Scenario: OpenSpec compatibility
- **WHEN** `sinsekvo doctor --json` is run
- **THEN** the object reports the OpenSpec executable, detected version, compatibility classification, root, schema and each required workflow skill with whether and where it was found

#### Scenario: Structured output with blocking findings
- **WHEN** `sinsekvo doctor --json` finds an error
- **THEN** stdout is still exactly one JSON object describing the findings, diagnostics go to stderr, and the exit code is 4

#### Scenario: Installed asset versions
- **WHEN** `sinsekvo doctor --json` is run in an initialized repository
- **THEN** the `assets` member holds the manifest path, the installed and bundled package versions, the manifest's configuration digest, the adapters, and for every managed file its adapter, kind, name, path, installed version, bundled version and state

#### Scenario: Detected overrides
- **WHEN** `sinsekvo doctor --json` detects an override
- **THEN** the `host` member lists it with its source, setting, value, the affected stages and whether it is a conflict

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

### Requirement: Managed asset checks
`sinsekvo doctor` SHALL compare the managed assets with the bundle of the installed package and the active configuration in four checks: `assets.manifest`, `assets.files`, `assets.definitions` and `assets.conflicts`. Every difference from a synchronized installation is an error finding that names the path and advises `sinsekvo update`, `sinsekvo init` or how to resolve the conflict.

#### Scenario: Synchronized installation
- **WHEN** `sinsekvo doctor` is run after `sinsekvo init` with nothing changed
- **THEN** the four asset checks pass

#### Scenario: No manifest
- **WHEN** the layout exists and `sinsekvo/.installation.json` does not
- **THEN** `assets.manifest` reports an error that advises `sinsekvo init`, the other asset checks are skipped, and `doctor` exits with code 4

#### Scenario: Stale definition
- **WHEN** the Apply model is changed in `config.yaml` without running `update`
- **THEN** `assets.definitions` reports an error that names `.claude/agents/sinsekvo-openspec-apply.md` and advises `sinsekvo update`, and `doctor` exits with code 4

#### Scenario: Outdated skill
- **WHEN** the installed package bundles a newer version of an installed skill
- **THEN** `assets.files` reports an error that names the skill, its installed and bundled versions and `sinsekvo update`

#### Scenario: Modified managed file
- **WHEN** a managed file was edited by hand
- **THEN** `assets.conflicts` reports an error that names the path and states that the file is restored by removing it and running `sinsekvo update`

#### Scenario: Deleted definition
- **WHEN** a managed definition was deleted
- **THEN** `assets.definitions` reports it as missing and `doctor` exits with code 4

### Requirement: Provider adapter check
The check `assets.manifest` SHALL report an error when the adapter of the configured `agent.provider` is not among the manifest's adapters, naming the provider and the `sinsekvo init --tools` invocation that installs it.

#### Scenario: Provider without its adapter
- **WHEN** the repository was initialized for Claude Code only and `agent.provider` is set to `codex`
- **THEN** `doctor` reports that the Codex adapter is not installed and exits with code 4

### Requirement: Codex mapping check
Whenever Codex is selected and `codex.models` does not hold a usable entry for every stage, `doctor` SHALL report one error with the unmapped stages: in `routing.stages` when Codex is the configured provider, and in `routing.codex` when only its adapter is installed. `routing.codex` passes without a finding when Codex is not selected or is fully mapped.

#### Scenario: Codex adapter without mappings
- **WHEN** the repository was initialized with `--tools claude,codex`, `agent.provider` is `claude-code` and `codex.models` is omitted
- **THEN** `routing.codex` reports missing Codex model mappings for the five stages, and `doctor` exits with code 4

#### Scenario: Codex provider without mappings
- **WHEN** `agent.provider` is `codex` and `codex.models` lacks the verify stage
- **THEN** `doctor` reports the missing mapping naming `verify` and exits with code 4

#### Scenario: Complete mapping
- **WHEN** Codex is selected and `codex.models` maps every stage to a non-Claude model
- **THEN** `routing.codex` passes

### Requirement: Stage capability check
The check `routing.capabilities` SHALL report an error for a stage whose model cannot be requested explicitly (`inherit` or `default` under Claude Code) and for a stage whose effort a known model does not support, and a warning for a Claude Code stage model that is neither a Claude alias nor an identifier containing `claude`. A model about which nothing is known produces no finding.

#### Scenario: Effort a model does not support
- **WHEN** a stage is configured with model `claude-opus-4-6` and effort `xhigh`
- **THEN** an error names the stage, the model and the effort and states that the host would run a lower effort

#### Scenario: Inherited model
- **WHEN** a stage model is `inherit`
- **THEN** an error states that the stage would run on the orchestrator's model

#### Scenario: Unknown model
- **WHEN** a stage model is a full Claude identifier that the capability table does not list
- **THEN** no finding is reported for it

#### Scenario: Default routing
- **WHEN** the default configuration is checked
- **THEN** `routing.capabilities` passes

### Requirement: Host override detection
For the provider `claude-code`, the check `host.overrides` SHALL read the process environment and the `env` and `availableModels` members of the managed, user, project and local Claude Code settings files, and report an error for each override that makes a stage run with another model or effort than configured. Each finding names its source, the setting and the affected stages.

#### Scenario: Forced subagent model
- **WHEN** the environment holds `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`
- **THEN** an error states that Claude Code ignores the model of every definition, and `doctor` exits with code 4

#### Scenario: Effort level from a settings file
- **WHEN** `.claude/settings.json` sets `env.CLAUDE_CODE_EFFORT_LEVEL` to `low` and the default routing is configured
- **THEN** an error names the file, the value and the five stages whose effort it replaces

#### Scenario: Effort level equal to every stage
- **WHEN** every stage is configured with effort `high` and `CLAUDE_CODE_EFFORT_LEVEL` is `high`
- **THEN** no conflict is reported

#### Scenario: Restricted model list
- **WHEN** the user settings hold `availableModels` of `sonnet` and `haiku` and Apply is configured with `opus`
- **THEN** an error names the settings file and the stages whose model is not permitted, and states that Claude Code would substitute another model

#### Scenario: No override
- **WHEN** neither the environment nor any settings file holds such a value
- **THEN** `host.overrides` passes

#### Scenario: Pinned alias
- **WHEN** `ANTHROPIC_DEFAULT_OPUS_MODEL` is set and a stage requests `opus`
- **THEN** an information finding reports the identifier the alias resolves to, and it is not a conflict

#### Scenario: Unreadable settings file
- **WHEN** a Claude Code settings file exists and is not valid JSON
- **THEN** a warning names the file and states that overrides in it cannot be detected

### Requirement: Unobservable settings are never reported as verified
`doctor` MUST NOT state that the requested model or effort of any stage is in effect. Its output SHALL state that the effective settings of a worker are not observable by the command line, and for the provider `codex` that no model or effort override can be detected.

#### Scenario: Claude Code
- **WHEN** `sinsekvo doctor --json` passes `host.overrides` for the provider `claude-code`
- **THEN** the `host` member holds `effectiveSettings` `not-observable` and the list of sources that were inspected

#### Scenario: Codex
- **WHEN** `sinsekvo doctor` is run with the provider `codex`
- **THEN** an information finding states that Codex overrides cannot be detected and that the requested settings are not verified

### Requirement: Native verification needs no upstream skill
No check SHALL look for or require an OpenSpec verify skill. The verification stage is satisfied by the generated `sinsekvo-verify` definition and the bundled Sinsekvo skills alone.

#### Scenario: No upstream verify skill
- **WHEN** no OpenSpec verify skill is installed anywhere and the installation is synchronized
- **THEN** `doctor` exits with code 0 and no finding mentions a verify skill

#### Scenario: Independent verification routing
- **WHEN** Apply is configured with `sonnet` and `low` and the verification settings are omitted
- **THEN** `doctor --json` reports the verify stage with `fable` and `high`, and after `update` the installation is synchronized

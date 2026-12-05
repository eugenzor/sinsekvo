# Spec Delta

## ADDED Requirements

### Requirement: Adapter selection
`sinsekvo init [--tools <list>] [--json]` SHALL install the assets of the selected adapters. `--tools` takes a comma-separated list of `claude` and `codex`. Without the option the adapters recorded in the manifest are kept, and Claude Code is selected when there is no manifest. With the option exactly the named adapters are selected, and the managed files of an adapter that is no longer selected are removed under the rule for obsolete files.

#### Scenario: Default adapter
- **WHEN** `sinsekvo init` is run without `--tools` in a fresh OpenSpec repository
- **THEN** the manifest records the adapter `claude-code` and no file is written under `.agents/` or `.codex/`

#### Scenario: Both adapters
- **WHEN** `sinsekvo init --tools claude,codex` is run
- **THEN** the manifest records `claude-code` and `codex`

#### Scenario: Repeated run keeps the selection
- **WHEN** a repository was initialized with `--tools claude,codex` and `sinsekvo init` is run again without the option
- **THEN** both adapters stay selected and nothing changes

#### Scenario: Deselected adapter
- **WHEN** a repository initialized with `--tools claude,codex` is initialized again with `--tools claude`
- **THEN** the unmodified managed Codex files are removed and the manifest records `claude-code` only

#### Scenario: Unknown tool
- **WHEN** `--tools` names a tool other than `claude` and `codex`, names one twice, or is empty
- **THEN** the command exits with code 2, names the value, and creates nothing

### Requirement: Managed assets are installed at initialization
After the layout and the configuration exist, `sinsekvo init` SHALL install every asset of the bundle for the selected adapters, render the subagent definitions from the configuration, and write `sinsekvo/.installation.json`. On a repository that is already initialized it synchronizes the managed assets by the same rules as `update`.

#### Scenario: Fresh repository
- **WHEN** `sinsekvo init` is run in a fresh OpenSpec repository
- **THEN** the four directories, the default configuration, every bundled asset, the five definitions under `.claude/agents/` with fable/high for explore, propose and verify and opus/medium for apply and archive, and the manifest with a version, path and SHA-256 digest for every installed file exist

#### Scenario: Definitions follow an existing configuration
- **WHEN** `sinsekvo/config.yaml` already sets Apply to `sonnet` and `low` and `sinsekvo init` is run for the first time
- **THEN** the Apply definition holds `sonnet` and `low`

#### Scenario: Layout from an earlier release without a manifest
- **WHEN** the layout and configuration exist, no manifest exists, and `sinsekvo init` is run
- **THEN** the assets are installed and the manifest is written, and the configuration and plans are unchanged

## MODIFIED Requirements

### Requirement: Idempotent initialization
Repeated initialization SHALL leave the repository unchanged and SHALL preserve an existing configuration, plans, archives, runtime data, managed assets and the manifest.

#### Scenario: Second run
- **WHEN** `sinsekvo init` is run twice in the same repository
- **THEN** the file tree and every file's content after the second run are identical to those after the first, and no managed file or the manifest was written again

#### Scenario: Customized configuration
- **WHEN** `sinsekvo/config.yaml` has been edited and `sinsekvo init` is run again
- **THEN** the file is preserved byte for byte

#### Scenario: Existing plans
- **WHEN** `sinsekvo/plans/` contains plan directories and `sinsekvo init` is run again
- **THEN** every existing plan file is unchanged

### Requirement: OpenSpec is never modified
`sinsekvo init` MUST NOT install, upgrade or reconfigure OpenSpec, and MUST NOT create, change or remove any file under the OpenSpec root, any OpenSpec skill, or any file in an agent directory other than the managed assets of the selected adapters.

#### Scenario: OpenSpec files are untouched
- **WHEN** `sinsekvo init` completes
- **THEN** every file under the OpenSpec root, every OpenSpec skill and every user-written skill, agent and command in the agent directories is byte-identical to its state before the command

#### Scenario: Only read-only OpenSpec commands are used
- **WHEN** `sinsekvo init` invokes the OpenSpec executable
- **THEN** it invokes only commands that read state

#### Scenario: User scope is not written
- **WHEN** `sinsekvo init` completes
- **THEN** no file under the user's home directory was created or changed

### Requirement: Conflicts are reported before any change
`sinsekvo init` SHALL detect conflicts and invalid existing settings first and, when any is found, SHALL exit without changing the repository. A managed file that was modified locally and a user-owned file at the path of an asset are conflicts.

#### Scenario: Invalid existing configuration
- **WHEN** `sinsekvo/config.yaml` exists but is invalid
- **THEN** the command exits with code 2, names the problem, and changes nothing

#### Scenario: Path occupied by a file
- **WHEN** a regular file exists where one of the Sinsekvo directories must be
- **THEN** the command exits with code 4, names the conflicting path, and changes nothing

#### Scenario: Layout path escapes the repository
- **WHEN** `sinsekvo/` or one of its required directories is a symbolic link that leads outside the repository root
- **THEN** the command exits with code 2 and writes nothing through the link

#### Scenario: User-owned file at an asset path
- **WHEN** `.claude/agents/sinsekvo-verify.md` exists with other content before the first `sinsekvo init`
- **THEN** the command exits with code 3 and the code `assets.conflict`, names the path, and creates no directory, configuration, asset or manifest

#### Scenario: Locally modified managed file
- **WHEN** a managed file was edited by hand and `sinsekvo init` is run again with a newer bundle
- **THEN** the command exits with code 3, names the path, and no file is replaced

#### Scenario: Legacy verify override
- **WHEN** the existing configuration holds `openspec.models.verify`
- **THEN** the command exits with code 3 and the code `config.legacy_verify`, advises `sinsekvo update --migrate-legacy-verify`, and changes nothing

### Requirement: Initialization summary
`sinsekvo init` SHALL report the repository root, the configuration path, which items were created and which already existed, the selected adapters, the installed skills and definitions with their versions, the manifest path, the next steps and whether the host session must be restarted; with `--json` it SHALL report the same information as structured output.

#### Scenario: Text summary
- **WHEN** `sinsekvo init` succeeds
- **THEN** stdout names the repository root and configuration path, marks each directory and the configuration as created or existing, lists the adapters and each installed asset, states the restart advice, and suggests running `sinsekvo doctor`

#### Scenario: Structured summary
- **WHEN** `sinsekvo init --json` succeeds
- **THEN** stdout is one JSON object with `schemaVersion`, the root, the configuration path, the lists of created and existing paths, `adapters`, `manifestPath`, an `assets` array with the action, adapter, kind, name, version and path of each managed file, `sessionRestart` and `nextSteps`

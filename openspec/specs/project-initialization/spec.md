# project-initialization Specification

## Purpose

Defines what `sinsekvo init` creates, preserves and refuses when it prepares an existing OpenSpec repository for Sinsekvo.

## Requirements

### Requirement: Project layout creation
`sinsekvo init` SHALL create the directories `sinsekvo/`, `sinsekvo/plans/`, `sinsekvo/archive/` and `sinsekvo/.runtime/` under the repository root and SHALL write `sinsekvo/config.yaml` from the bundled defaults when that file does not exist.

#### Scenario: Fresh OpenSpec repository
- **WHEN** `sinsekvo init` is run in a repository that has a compatible OpenSpec setup and no `sinsekvo/` directory
- **THEN** the four directories exist, `sinsekvo/config.yaml` equals the bundled default template, and the command exits with code 0

#### Scenario: Run from a subdirectory
- **WHEN** `sinsekvo init` is run from a subdirectory of the repository
- **THEN** the layout is created under the repository root, not under the subdirectory

### Requirement: Idempotent initialization
Repeated initialization SHALL leave the repository unchanged and SHALL preserve an existing configuration, plans, archives and runtime data.

#### Scenario: Second run
- **WHEN** `sinsekvo init` is run twice in the same repository
- **THEN** the file tree and every file's content after the second run are identical to those after the first

#### Scenario: Customized configuration
- **WHEN** `sinsekvo/config.yaml` has been edited and `sinsekvo init` is run again
- **THEN** the file is preserved byte for byte

#### Scenario: Existing plans
- **WHEN** `sinsekvo/plans/` contains plan directories and `sinsekvo init` is run again
- **THEN** every existing plan file is unchanged

### Requirement: Runtime directory is ignored by Git
`sinsekvo init` SHALL ensure that `.gitignore` at the repository root ignores `sinsekvo/.runtime/`, adding the entry at most once and preserving all existing content.

#### Scenario: No .gitignore
- **WHEN** the repository has no `.gitignore`
- **THEN** one is created containing the `sinsekvo/.runtime/` entry

#### Scenario: Existing .gitignore without the entry
- **WHEN** `.gitignore` exists without the entry
- **THEN** the entry is appended on its own line and all previous lines are unchanged

#### Scenario: Entry already present
- **WHEN** `.gitignore` already contains the entry and `sinsekvo init` is run any number of times
- **THEN** the file is unchanged and contains the entry exactly once

### Requirement: Compatible OpenSpec is a precondition
`sinsekvo init` SHALL verify that a compatible OpenSpec executable and an initialized OpenSpec root are present before creating anything.

#### Scenario: OpenSpec executable missing
- **WHEN** the OpenSpec executable cannot be found
- **THEN** the command exits with code 4, explains how to install OpenSpec, and creates no file or directory

#### Scenario: Unsupported OpenSpec version
- **WHEN** the installed OpenSpec version is outside the supported range
- **THEN** the command exits with code 4, reports the detected and supported versions, and creates no file or directory

#### Scenario: OpenSpec not initialized
- **WHEN** the repository has no OpenSpec root directory
- **THEN** the command exits with code 4, advises running `openspec init`, and creates no file or directory

#### Scenario: Workflow skills missing
- **WHEN** OpenSpec is compatible but required workflow skills are not installed
- **THEN** initialization succeeds and prints a warning that points to `sinsekvo doctor`

### Requirement: OpenSpec is never modified
`sinsekvo init` MUST NOT install, upgrade or reconfigure OpenSpec, and MUST NOT create, change or remove any file under the OpenSpec root or in any skill directory.

#### Scenario: OpenSpec files are untouched
- **WHEN** `sinsekvo init` completes
- **THEN** every file under the OpenSpec root and under the agent skill directories is byte-identical to its state before the command

#### Scenario: Only read-only OpenSpec commands are used
- **WHEN** `sinsekvo init` invokes the OpenSpec executable
- **THEN** it invokes only commands that read state

### Requirement: Conflicts are reported before any change
`sinsekvo init` SHALL detect conflicts and invalid existing settings first and, when any is found, SHALL exit without changing the repository.

#### Scenario: Invalid existing configuration
- **WHEN** `sinsekvo/config.yaml` exists but is invalid
- **THEN** the command exits with code 2, names the problem, and changes nothing

#### Scenario: Path occupied by a file
- **WHEN** a regular file exists where one of the Sinsekvo directories must be
- **THEN** the command exits with code 4, names the conflicting path, and changes nothing

#### Scenario: Layout path escapes the repository
- **WHEN** `sinsekvo/` or one of its required directories is a symbolic link that leads outside the repository root
- **THEN** the command exits with code 2 and writes nothing through the link

### Requirement: Initialization summary
`sinsekvo init` SHALL report the repository root, the configuration path, which items were created and which already existed, and the next steps; with `--json` it SHALL report the same information as structured output.

#### Scenario: Text summary
- **WHEN** `sinsekvo init` succeeds
- **THEN** stdout names the repository root and configuration path, marks each directory and the configuration as created or existing, and suggests running `sinsekvo doctor`

#### Scenario: Structured summary
- **WHEN** `sinsekvo init --json` succeeds
- **THEN** stdout is one JSON object with `schemaVersion`, the root, the configuration path, and the lists of created and existing paths

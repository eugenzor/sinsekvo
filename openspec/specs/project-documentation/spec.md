# project-documentation Specification

## Purpose

Defines the documentation a user needs to install and use Sinsekvo and to judge whether it fits their environment, and keeps that documentation in agreement with the command line, the configuration and the tested versions.

## Requirements

### Requirement: README covers the use of the tool
`README.md` SHALL describe what Sinsekvo is, its installation, a quick start, the five workflows (explore, propose, apply, status, archive), the command line with its exit codes, the configuration, how interruption and continuation work, the security model and the known limitations.

#### Scenario: Required sections are present
- **WHEN** the headings of `README.md` are listed
- **THEN** there is a section for each of: what Sinsekvo is, installation, quick start, workflows, command-line reference, exit codes, configuration reference, interruption and continuation, security model, known limitations

#### Scenario: Installation matches the specification
- **WHEN** the installation section is read
- **THEN** it installs OpenSpec with npm, Sinsekvo as an isolated uv tool, and runs `sinsekvo init` and `sinsekvo doctor` in a repository that OpenSpec initialized, and says that Sinsekvo never installs or upgrades OpenSpec

#### Scenario: Five workflows with their host commands
- **WHEN** the workflows section is read
- **THEN** it names `/sinsekvo:explore`, `/sinsekvo:propose`, `/sinsekvo:apply`, `/sinsekvo:status` and `/sinsekvo:archive`, says what each does, and says that invoking Apply again is the only way to continue an interrupted plan

#### Scenario: Links work where the README is shown
- **WHEN** the README is rendered outside the repository, such as on a package index page
- **THEN** every link is an absolute URL or an anchor within the README

### Requirement: Command-line reference agrees with the command line
Every `sinsekvo` command and option that the README names SHALL exist, every command of the command line SHALL be named in the README's reference, and the exit code table SHALL equal the exit codes the command line uses.

#### Scenario: Unknown command or option in the README
- **WHEN** the README names a `sinsekvo` command, subcommand or option that the command line does not have
- **THEN** an automated check fails and names the text

#### Scenario: Undocumented command
- **WHEN** the command line has a command that the README's reference does not name
- **THEN** an automated check fails and names the command

#### Scenario: Exit codes
- **WHEN** the README's exit code table is compared with the command line's exit codes
- **THEN** it lists exactly 0 to 6 with the meanings success, unexpected error, invalid arguments or plan, blocked or failed gate, incompatible environment, lock conflict and approval mismatch

### Requirement: Configuration reference agrees with the default configuration
The README SHALL explain every key of the default `sinsekvo/config.yaml` with its default value and the `codex.models` mapping, and SHALL say which values are fixed in this release.

#### Scenario: Every key is explained
- **WHEN** the keys of the bundled default configuration are compared with the configuration reference
- **THEN** every key path is named there with the default value the template holds

#### Scenario: Fixed values are named
- **WHEN** the configuration reference is read
- **THEN** it says that `execution.stop_on_failure` accepts only `true`, that `openspec.schema` and `agent.delegation` accept only their default values, and that `openspec.profile` is recorded but selects nothing

### Requirement: Compatibility matrix
`docs/compatibility.md` SHALL list the supported Python versions and operating systems, the OpenSpec range Sinsekvo accepts and each OpenSpec release it is tested with, the Claude Code version of the stored real-session record, and the status of Codex.

#### Scenario: OpenSpec releases
- **WHEN** the matrix is compared with the compatibility data of the package
- **THEN** it names the same supported range and exactly the releases listed as tested, and says for each what tested it (the contract tests in CI, the real session)

#### Scenario: Claude Code version
- **WHEN** the matrix is compared with the stored real-session record
- **THEN** it names the Claude Code version, the OpenSpec release and the date that the record's summary states

#### Scenario: Codex status
- **WHEN** the Codex row is read
- **THEN** it says that Codex is not supported: the adapter installs assets, no Codex session has passed the end-to-end procedure, and execution with Codex requires explicit model mappings

#### Scenario: Python and operating systems
- **WHEN** the matrix is compared with the package metadata and the CI workflow
- **THEN** it names the same Python versions, Linux and macOS as supported, and Windows as not supported

### Requirement: Changelog
`CHANGELOG.md` SHALL have an entry for the first release that names its version, summarizes what the release contains and is marked as not yet released until the owner publishes it.

#### Scenario: Entry of the first release
- **WHEN** `CHANGELOG.md` is read
- **THEN** its newest entry carries the version of the package metadata and lists the command line, the plan format, the execution engine, recovery, the installer and adapters, the bundled skills and the supported environment

#### Scenario: Version agreement
- **WHEN** the version of the newest changelog entry is compared with the package version
- **THEN** they are equal

### Requirement: Specification changes in its status line only
The specification `docs/sinsekvo-specification-v0.5.md` SHALL be changed in the value of its `Status` row only; every other byte stays as it was before this change.

#### Scenario: Status row
- **WHEN** the `Status` row of the specification's property table is read
- **THEN** it states that the MVP is implemented in the first release and that the package is not published

#### Scenario: Any other edit
- **WHEN** a byte outside the `Status` row differs from the specification as it was before this change
- **THEN** an automated check fails

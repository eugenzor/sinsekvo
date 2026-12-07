# package-distribution Specification

## Purpose

Defines how Sinsekvo is built, installed and invoked, and which files its built distributions must carry so that the tool works without a source checkout.

## Requirements

### Requirement: Command-line entry points
The package SHALL expose a `sinsekvo` console command and SHALL be runnable as `python -m sinsekvo`, with both forms behaving identically.

#### Scenario: Console command lists available commands
- **WHEN** `sinsekvo --help` is run
- **THEN** the command exits with code 0 and the output lists `init` and `doctor`

#### Scenario: Module invocation matches the console command
- **WHEN** `python -m sinsekvo --help` is run
- **THEN** the command exits with code 0 and lists the same commands as `sinsekvo --help`

#### Scenario: Version is reported
- **WHEN** `sinsekvo --version` is run
- **THEN** the installed package version is printed on stdout and the command exits with code 0

### Requirement: Only delivered commands are exposed
The command line SHALL expose only commands whose behavior is implemented; it MUST NOT register placeholder commands for functionality that is not yet delivered.

#### Scenario: Undelivered command is unknown
- **WHEN** a command that does not exist, such as `sinsekvo resume`, is run
- **THEN** the command line reports an unknown command and exits with code 2

#### Scenario: Delivered commands are listed
- **WHEN** `sinsekvo --help` and `sinsekvo run --help` are run
- **THEN** the first lists `init`, `update`, `doctor`, `status`, `list` and `archive` and the second lists `reconcile` and `recover`

### Requirement: Supported Python versions
The package SHALL declare Python 3.12 as its minimum supported version.

#### Scenario: Package metadata states the minimum version
- **WHEN** the metadata of a built distribution is inspected
- **THEN** it declares `Requires-Python: >=3.12`

### Requirement: Distributions carry bundled resources
The built wheel and source distribution SHALL contain every bundled resource file, including the default configuration template, the bundle index and every file the index lists, and the installed package SHALL read those resources without access to the source tree.

#### Scenario: Wheel contains the default configuration template
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/templates/config.yaml`

#### Scenario: Source distribution contains the default configuration template
- **WHEN** the project is built and the source distribution contents are listed
- **THEN** the archive contains the default configuration template under the package's `resources/templates/` directory

#### Scenario: Resources are read from the installed package
- **WHEN** the default configuration is requested while the working directory is outside the source tree
- **THEN** the bundled template content is returned

#### Scenario: Wheel contains the bundle
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/index.json` and every file that index lists, including the five subagent templates

#### Scenario: Source distribution contains the bundle
- **WHEN** the project is built and the source distribution contents are listed
- **THEN** the archive contains the bundle index and every file it lists

#### Scenario: Wheel contains the skills and command wrappers
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/skills/<name>/SKILL.md` for each of the six skills and `sinsekvo/resources/templates/commands/<workflow>.md` for each of the five command wrappers, with the bytes of the source tree

#### Scenario: Installed wheel provides the skills
- **WHEN** the wheel is installed into an environment outside the source tree and the bundle is loaded there
- **THEN** it lists the six skills and the five command wrappers

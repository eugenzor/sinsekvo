# Spec Delta

## MODIFIED Requirements

### Requirement: Only delivered commands are exposed
The command line SHALL expose only commands whose behavior is implemented; it MUST NOT register placeholder commands for functionality that is not yet delivered.

#### Scenario: Undelivered command is unknown
- **WHEN** a command that does not exist, such as `sinsekvo resume`, is run
- **THEN** the command line reports an unknown command and exits with code 2

#### Scenario: Delivered commands are listed
- **WHEN** `sinsekvo --help` and `sinsekvo run --help` are run
- **THEN** the first lists `init`, `update`, `doctor`, `status`, `list` and `archive` and the second lists `reconcile` and `recover`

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

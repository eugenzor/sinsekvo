# Spec Delta

## MODIFIED Requirements

### Requirement: Only delivered commands are exposed
The command line SHALL expose only commands whose behavior is implemented; it MUST NOT register placeholder commands for functionality that is not yet delivered.

#### Scenario: Undelivered command is unknown
- **WHEN** a command that is not implemented, such as `sinsekvo update`, is run
- **THEN** the command line reports an unknown command and exits with code 2

#### Scenario: Delivered commands are listed
- **WHEN** `sinsekvo --help` and `sinsekvo run --help` are run
- **THEN** the first lists `status`, `list` and `archive` and the second lists `reconcile` and `recover`

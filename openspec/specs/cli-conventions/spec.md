# cli-conventions Specification

## Purpose

Defines the exit codes, structured output and input-safety rules that every Sinsekvo command follows, so that agents and scripts can rely on deterministic, machine-readable results.

## Requirements

### Requirement: Exit codes
Every command SHALL exit with one of these codes: `0` success, `1` unexpected error, `2` invalid arguments, configuration or plan, `3` blocked or failed gate, `4` incompatible environment, `5` lock conflict, `6` approval mismatch.

#### Scenario: Successful command
- **WHEN** a command completes its work
- **THEN** it exits with code 0

#### Scenario: Invalid input
- **WHEN** a command receives an unknown option, an invalid identifier or an invalid configuration file
- **THEN** it exits with code 2 and names the offending input on stderr

#### Scenario: Incompatible environment
- **WHEN** a command needs OpenSpec and the executable is missing, unsupported or returns an unusable response
- **THEN** it exits with code 4 and states a remediation on stderr

#### Scenario: Unexpected error
- **WHEN** a command fails for a reason it does not classify
- **THEN** it exits with code 1 and prints a one-line message on stderr without a stack trace

### Requirement: Structured output
A command run with `--json` SHALL print exactly one JSON object on stdout that contains an integer `schemaVersion`, and SHALL send all diagnostics to stderr.

#### Scenario: Successful structured output
- **WHEN** a command that supports `--json` succeeds with that option
- **THEN** stdout parses as a single JSON object with a `schemaVersion` field and contains nothing else

#### Scenario: Failure with structured output
- **WHEN** a command run with `--json` fails with a classified error
- **THEN** stdout is a single JSON object with `schemaVersion` and an `error` object holding a stable `code` and a `message`, and the exit code matches the error class

#### Scenario: Diagnostics stay off stdout
- **WHEN** a command run with `--json` emits warnings or progress messages
- **THEN** those messages appear on stderr only

### Requirement: Deterministic, non-interactive operation
Commands SHALL NOT prompt for input, and identical inputs and repository state SHALL produce identical output apart from timestamps.

#### Scenario: No terminal attached
- **WHEN** a command is run with stdin closed
- **THEN** it completes or fails according to its arguments without waiting for input

#### Scenario: Repeated invocation
- **WHEN** a read-only command is run twice against unchanged state
- **THEN** both runs print the same output

### Requirement: Identifier validation
Plan, item and change identifiers SHALL consist of lowercase letters, digits and single hyphens between them, with a bounded length. Anything else MUST be rejected before any filesystem access that uses the identifier.

#### Scenario: Valid identifiers
- **WHEN** the identifiers `organization-permissions`, `001` and `sv-organization-permissions-001-org-model` are validated
- **THEN** all are accepted

#### Scenario: Malicious or malformed identifiers
- **WHEN** an identifier is empty, contains `/`, `\`, `.`, whitespace, an uppercase letter, a NUL byte, consecutive hyphens, a leading or trailing hyphen, or exceeds the length limit
- **THEN** it is rejected as invalid input with exit code 2 and no file or directory is created, changed or removed

### Requirement: Path containment
Every path to repository content taken from arguments, configuration or plan content SHALL resolve inside the repository root. Absolute paths, parent-directory traversal and symbolic links that lead outside the root MUST be rejected before any filesystem mutation. The location of an external executable is not repository content.

#### Scenario: Parent traversal
- **WHEN** a configured or supplied relative path contains a `..` component
- **THEN** it is rejected with exit code 2 and nothing is written

#### Scenario: Absolute path where a relative path is required
- **WHEN** an absolute path is supplied where a repository-relative path is required
- **THEN** it is rejected with exit code 2 and nothing is written

#### Scenario: Symbolic link escaping the root
- **WHEN** a path inside the repository is a symbolic link whose target lies outside the repository root
- **THEN** it is rejected with exit code 2 and nothing is written through the link

#### Scenario: Symbolic link staying inside the root
- **WHEN** a path is a symbolic link whose target lies inside the repository root
- **THEN** it is accepted

### Requirement: Shell-free external execution
External programs SHALL be started from explicit argument arrays and MUST NOT be passed through a shell.

#### Scenario: Argument with shell metacharacters
- **WHEN** an external program is started with an argument containing `;`, `$(...)`, quotes or spaces
- **THEN** the program receives that argument unchanged as a single argument and no shell interprets it

#### Scenario: Missing executable
- **WHEN** the requested executable cannot be found
- **THEN** the failure is reported as an incompatible environment naming the executable

### Requirement: Atomic file replacement
Files that Sinsekvo rewrites SHALL be replaced atomically, so that a reader observes either the complete previous content or the complete new content.

#### Scenario: Successful replacement
- **WHEN** an existing file is replaced
- **THEN** the file holds exactly the new content and no temporary file remains beside it

#### Scenario: Failure during replacement
- **WHEN** writing the new content fails before the replacement completes
- **THEN** the original file is unchanged and no temporary file remains beside it

### Requirement: UTC timestamps
Timestamps written by Sinsekvo SHALL be timezone-aware UTC values in ISO 8601 format with a `Z` suffix.

#### Scenario: Timestamp format
- **WHEN** a timestamp is produced for machine-readable output or persisted data
- **THEN** it matches the form `YYYY-MM-DDTHH:MM:SSZ`

#### Scenario: Timestamp without timezone
- **WHEN** a persisted timestamp without timezone information is read
- **THEN** it is rejected as invalid

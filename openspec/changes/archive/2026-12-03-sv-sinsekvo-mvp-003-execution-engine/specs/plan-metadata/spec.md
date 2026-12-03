## MODIFIED Requirements

### Requirement: Plan record command
`sinsekvo plan record <plan-id> --activity exploration|proposal [--json]` SHALL record the named activity for `sinsekvo/plans/<plan-id>/` and report whether anything changed. It is the only command that creates or updates `metadata.json` in this capability, it changes no other file, it replaces the file atomically, and it runs under the repository lock, so it requires an initialized repository.

#### Scenario: Structured output
- **WHEN** the command succeeds with `--json`
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `activity`, `changed`, `path` and the resulting `metadata` document

#### Scenario: Text output
- **WHEN** the command succeeds without `--json`
- **THEN** it prints one line that states the activity, the plan and whether it was recorded or already up to date

#### Scenario: Only metadata changes
- **WHEN** the command records an activity
- **THEN** `metadata.json` is the only file in the repository that was created or changed

#### Scenario: Unknown activity or plan
- **WHEN** `--activity` is omitted or has another value, the plan identifier is unsafe, or the plan directory does not exist
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Metadata linked outside the plan directory
- **WHEN** `metadata.json` is a symbolic link to a file outside the plan directory
- **THEN** the command exits with code 2 with the code `plan.companion.escapes` and the link target is neither read nor written

#### Scenario: Lock held by a run
- **WHEN** an execution run holds the repository lock
- **THEN** the command exits with code 5 and `metadata.json` is unchanged

#### Scenario: Repository not initialized
- **WHEN** the repository has no `sinsekvo/.runtime/` directory
- **THEN** the command exits with code 4 and the code `project.not_initialized`, and creates nothing

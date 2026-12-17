# Spec Delta

## MODIFIED Requirements

### Requirement: Plan approve command
`sinsekvo plan approve <plan-id> --digest <sha256> [--note <text>] [--json]` SHALL validate the plan, compute its approval digest and, under the repository lock, record the approval when the given digest equals the computed one. `--digest` accepts `sha256:<64 hex digits>` or the 64 digits alone, in lowercase. `--note` gives one line of text, at most 500 characters, that is recorded with the approval.

#### Scenario: Matching digest
- **WHEN** a valid plan is approved with the digest that `plan validate` reports
- **THEN** the command exits with code 0, `state.json` records `approval` with `planRevision`, `digest`, `algorithm` `sha256`, `digestVersion` 1, `approvedAt`, `note` and `amendedItems`, the status is `approved`, and a `plan.approved` event is appended

#### Scenario: Structured output
- **WHEN** the command succeeds with `--json`
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `changed`, `approval`, `status` and `stateRevision`

#### Scenario: Wrong digest
- **WHEN** the given digest differs from the computed digest
- **THEN** the command exits with code 6 and the code `approval.digest_mismatch`, and no runtime file is created or changed

#### Scenario: Invalid plan
- **WHEN** the plan has validation errors
- **THEN** the command exits with code 2, lists the diagnostics on stderr and writes nothing

#### Scenario: Malformed digest argument
- **WHEN** `--digest` is missing, is not 64 lowercase hexadecimal digits or has another prefix
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Note recorded
- **WHEN** a revised plan is approved with `--note "Widen item 033 to repair the stub of item 031"`
- **THEN** the recorded approval and the `plan.approved` event hold that text as `note`

#### Scenario: Unusable note
- **WHEN** `--note` is blank, holds a line break or is longer than 500 characters
- **THEN** the command exits with code 2 and writes nothing

#### Scenario: Note with an unchanged approval
- **WHEN** the digest that is already approved is approved again with `--note`
- **THEN** the command reports `changed` false, and `state.json` and `events.jsonl` are byte-identical afterwards

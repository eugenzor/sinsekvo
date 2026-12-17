# Spec Delta

## ADDED Requirements

### Requirement: The worker of a delegation is named for its usage
The skill SHALL have the agent pass, with the transition that closes an attempt, the identifier that the host returned for each delegation of that attempt as `--worker-id`, once per delegation. When the host returned no identifier, the agent SHALL pass none. The agent MUST NOT invent an identifier, reuse the identifier of another attempt, or pass a token count, a duration or a price of its own.

#### Scenario: One delegation
- **WHEN** the host returned an identifier with the result of the Apply worker
- **THEN** the closing transition of that attempt carries that identifier as `--worker-id`

#### Scenario: Verifier asked twice in one attempt
- **WHEN** the verify stage was delegated a second time in the same attempt to have the verifier correct its document
- **THEN** the closing transition carries both identifiers

#### Scenario: Host without identifiers
- **WHEN** the host states no identifier for a delegation
- **THEN** the closing transition carries no `--worker-id`, and the skill names no other source for one

### Requirement: Usage never changes what the agent does
The skill SHALL state that the recorded usage and the `Stages` section are the command line's: the agent does not read a worker transcript, does not write the section into `plan.md`, and continues exactly as before when the command line reports that a usage is unknown.

#### Scenario: Usage reported as unknown
- **WHEN** `run transition` exits with code 0 and prints a diagnostic that the usage is unknown
- **THEN** the agent continues with the next step and does not repeat the command

#### Scenario: Section in the plan
- **WHEN** an item completes and `plan.md` gained a `Stages` section
- **THEN** the agent commits the file as the command line wrote it and edits no part of the section

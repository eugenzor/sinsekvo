# Spec Delta

## ADDED Requirements

### Requirement: Status reports approvals and adaptive repairs
`status --json` SHALL hold, under `persisted`, `approvals` (every recorded approval in order, with its plan revision, digest, time, `note` and `amendedItems`) and `adaptiveRepairs` with `used`, `limit` and `repairs`, each repair naming its item, its Apply attempt number and its files. Each attempt of an item lists its `adaptiveRepair` files. The text form prints one line per amendment and per repair between the progress line and the next action, and prints none when there are none.

#### Scenario: Plan with one amendment and one repair
- **WHEN** revision 4 of a plan was approved with a note that amended item `033`, and Apply attempt 3 of item `033` recorded the repair of `tests/agent_evals/stub_agent.py`
- **THEN** `persisted.approvals` ends with an entry holding revision 4, that note and `amendedItems` `["033"]`, and `persisted.adaptiveRepairs` holds `used` 1, the configured `limit` and one repair for item `033`, attempt 3, with that file

#### Scenario: Nothing amended or repaired
- **WHEN** a plan was approved once and no attempt recorded a repaired file
- **THEN** `approvals` has one entry with `note` `null` and empty `amendedItems`, `adaptiveRepairs.used` is 0 with an empty `repairs` list, and the text form has no line about amendments or repairs

#### Scenario: Never approved plan
- **WHEN** the command is run for a plan without runtime state
- **THEN** `approvals` is empty and `adaptiveRepairs.used` is 0

### Requirement: Status names the remedy of an exhausted budget
For an item that is blocked with `attempts.exhausted`, the next action of `status` SHALL name the stage and the attempts used and allowed, and both remedies: approving a revised plan, or raising `execution.max_attempts_per_stage`.

#### Scenario: Verify budget exhausted
- **WHEN** item `033` is blocked at `verify` after two of two allowed attempts
- **THEN** the next action names item `033`, `verify`, 2 of 2 attempts, the plan revision and the attempt limit

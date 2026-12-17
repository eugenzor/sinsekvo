# Spec Delta

## ADDED Requirements

### Requirement: Status reports the stage rows
The JSON form SHALL hold, for every item under `persisted.items` and for the final stage, a member `stages`: one object per stage that has an attempt, in stage order, with `stage`, `attempts`, `models`, `effort`, `tokens`, `tokensComplete`, `costMicroUsd`, `costComplete`, `startedAt` and `durationSeconds`. The values SHALL be those the `Stages` section of the plan is rendered from.

#### Scenario: Completed item
- **WHEN** `status --json` reports a completed item whose plan section shows `210k` tokens for explore
- **THEN** the `stages` entry of explore holds the exact token sum, `tokensComplete` true and the same model, effort and start

#### Scenario: Final verification
- **WHEN** the final verification has a closed attempt
- **THEN** `persisted.final.stages` holds one entry for `verify`

### Requirement: Stage rows state what is not recorded
In a `stages` entry `tokens` and `costMicroUsd` SHALL be `null` when no attempt of the stage has that value, and `tokensComplete` and `costComplete` SHALL be false when at least one attempt of the stage lacks it. An open attempt counts in `attempts` and contributes no duration.

#### Scenario: Item in progress
- **WHEN** an item has passed Explore and Propose and its Apply attempt is open
- **THEN** `stages` has three entries, and the entry of apply has `attempts` 1, `tokens` `null` and `durationSeconds` 0

#### Scenario: State without usage
- **WHEN** a version 2 state is reported
- **THEN** every `stages` entry has `tokens` `null`, `costMicroUsd` `null` and its recorded start and duration

### Requirement: Text form shows the stages of the work in progress
Without `--json` the command SHALL print a section `Stages:` between the progress line and the next action when the first item that is not completed has at least one attempt, with one line per stage of that item in the cell formats of the plan's table, and likewise for the final stage once it has an attempt. Completed items are not listed there; their rows are in `plan.md`.

#### Scenario: Item at Apply
- **WHEN** item `003` has passed Explore and Propose and is at Apply
- **THEN** the output holds a `Stages:` section with the lines of explore, propose and apply of item `003`, and none for items `001` and `002`

#### Scenario: Nothing started
- **WHEN** no attempt of the first open item exists
- **THEN** the output has no `Stages:` section

#### Scenario: Status stays read-only
- **WHEN** `status` reports stage rows
- **THEN** it reads no transcript and no file outside the repository, and writes nothing

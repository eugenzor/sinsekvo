# Spec Delta

## Purpose

Defines how the token use and the rough cost of one stage attempt are obtained from the agent host, priced with the configured rates and recorded with the attempt, and that an attempt whose usage cannot be obtained is recorded without it.

## ADDED Requirements

### Requirement: Usage is collected when an attempt closes
When a transition closes an attempt and names at least one worker with `--worker-id`, Sinsekvo SHALL ask the adapter of the configured provider for the usage of those workers and record the answer as the attempt's `usage`. Without a worker identifier, and for an attempt that is closed by recovery, the `usage` SHALL be `null`.

#### Scenario: Worker named on a passed stage
- **WHEN** Apply is closed as passed with `--worker-id a1b2c3` and the transcript of that worker is readable
- **THEN** the attempt's `usage` holds the worker identifier, the number of model calls and the token counts per model

#### Scenario: No worker named
- **WHEN** an attempt is closed without `--worker-id`
- **THEN** its `usage` is `null` and the command prints no diagnostic about usage

#### Scenario: Failed and blocked attempts
- **WHEN** an attempt is closed as failed or blocked with a worker identifier whose transcript is readable
- **THEN** its `usage` is recorded as for a passed attempt

#### Scenario: Attempt closed by recovery
- **WHEN** an open attempt is closed as `interrupted`
- **THEN** its `usage` is `null`

### Requirement: Claude Code usage comes from the worker transcript
With the provider `claude-code`, the usage of a worker SHALL be read from the file `agent-<worker-id>.jsonl` in a `subagents` directory below the `.claude/projects` directory of the user's home directory. The file SHALL be found by comparing directory entry names with that name; the identifier MUST NOT be joined into a path. Exactly one regular file must match.

#### Scenario: Transcript found
- **WHEN** one session directory of one project holds `subagents/agent-a1b2c3.jsonl` and the worker `a1b2c3` is named
- **THEN** that file is read

#### Scenario: No transcript
- **WHEN** no `subagents` directory holds a file of that name
- **THEN** the usage is unknown

#### Scenario: Two matches or not a regular file
- **WHEN** two files of that name exist, or the only match is a symbolic link or a directory
- **THEN** the usage is unknown and no file is read

### Requirement: One model call is counted once
A transcript SHALL be read line by line as JSON objects. A line counts when its `type` is `assistant` and its `message` holds a text `id`, a text `model` and an object `usage`. Lines with the same `message.id` are one model call, the last such line giving its values. The counts of a call are `input_tokens`, `output_tokens`, `cache_creation_input_tokens` and `cache_read_input_tokens`, a missing one counting as zero. A call whose four counts are all zero is not counted.

#### Scenario: A call on several lines
- **WHEN** a transcript holds six lines with the same `message.id`, each stating 898 output tokens
- **THEN** the call contributes 898 output tokens, not 5,388

#### Scenario: Four calls
- **WHEN** a transcript holds four distinct message identifiers on thirteen lines
- **THEN** `calls` is 4 and every token count is the sum over those four calls

#### Scenario: Other lines are ignored
- **WHEN** a transcript also holds lines of other types, lines that are not JSON objects and blank lines
- **THEN** they change no count

#### Scenario: Two models
- **WHEN** the calls of one transcript name two models
- **THEN** the usage lists both models in the order of their first call, each with its own four counts

### Requirement: Usage is all or nothing
The usage of an attempt SHALL be recorded only when every named worker yielded a transcript in which at least one call was counted and every counted call was well formed. A count that is not a non-negative integer, or a model name that is not a safe model identifier, makes the whole usage unknown. A partial sum MUST NOT be recorded.

#### Scenario: Negative count
- **WHEN** one counted call states `"output_tokens": -1`
- **THEN** the attempt's `usage` is `null`

#### Scenario: One of two workers unreadable
- **WHEN** two workers are named and the transcript of the second does not exist
- **THEN** the attempt's `usage` is `null`

#### Scenario: Transcript without a model call
- **WHEN** the transcript holds no counted call
- **THEN** the attempt's `usage` is `null`

### Requirement: Unknown usage never changes a transition
No condition of usage collection SHALL change the exit code of `run transition`, the outcome it records, or any gate: a malformed worker identifier, a missing or unreadable transcript, unexpected content, or a provider without usage support. Each such condition SHALL be reported once on stderr as a diagnostic, and the attempt recorded with `usage` `null`.

#### Scenario: Malformed worker identifier
- **WHEN** a stage is closed as passed with `--worker-id ../../etc`
- **THEN** the command exits with code 0, the attempt is recorded as passed with `usage` `null`, stderr names the rejected identifier, and no file outside the plan's records was opened on its account

#### Scenario: Unreadable transcript
- **WHEN** the transcript exists and cannot be read
- **THEN** the transition is recorded exactly as without the option and stderr states that the usage is unknown

#### Scenario: Codex
- **WHEN** the provider is `codex` and a worker identifier is given
- **THEN** the attempt is recorded with `usage` `null`

#### Scenario: Worker named when an attempt is opened
- **WHEN** `--worker-id` is given with the outcome `started`
- **THEN** the attempt is opened as without the option and nothing is read

### Requirement: Cost follows the token counts and the configured rates
The cost of an attempt SHALL be, summed over the models of its usage, each of the four token counts multiplied by the rate of that model and kind in `pricing`, divided by one million, rounded half up to a whole millionth of a US dollar, and recorded as `costMicroUsd`. When any model of the usage has no entry in `pricing`, `costMicroUsd` SHALL be `null`.

#### Scenario: One model with rates
- **WHEN** the usage holds 1,000,000 input, 200,000 output, 400,000 cache write and 3,000,000 cache read tokens of a model whose rates are 10, 50, 12.5 and 1
- **THEN** `costMicroUsd` is 28000000

#### Scenario: Model without rates
- **WHEN** the usage names two models and `pricing` holds rates for one of them
- **THEN** `costMicroUsd` is `null` and the token counts are recorded

#### Scenario: Empty pricing
- **WHEN** `pricing` is empty
- **THEN** every recorded `costMicroUsd` is `null`

### Requirement: A recorded usage is never recomputed
The `usage` of a closed attempt, including its `costMicroUsd`, SHALL NOT change afterwards: not when the rates change, not when the transcript changes or is deleted, and not when the state is upgraded.

#### Scenario: Rates changed after the attempt
- **WHEN** the rates of a model are changed after an attempt with that model was closed, and another stage then closes
- **THEN** the earlier attempt keeps its `costMicroUsd` and the later attempt is priced with the new rates

#### Scenario: Transcript deleted
- **WHEN** the host deletes a transcript after its attempt was closed
- **THEN** `status` reports the same usage as before

### Requirement: Only counts, identifiers and model names leave the transcript
From a transcript Sinsekvo SHALL take the token counts, the message identifiers for counting, and the model names. No other content of a transcript SHALL be stored in `state.json`, `events.jsonl` or `plan.md`, or printed.

#### Scenario: Transcript with prompts and tool output
- **WHEN** a transcript holds message text, tool inputs and tool results
- **THEN** none of that text appears in the state, the event log, the plan or the command's output

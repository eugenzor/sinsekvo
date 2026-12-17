# adaptive-repair Specification

## Purpose

Defines the bounded repair, inside an item's Apply stage, of a failure that the item did not cause
and that lies in a file outside the item's scope: which files the project configuration allows,
how such a repair is admitted or refused at a transition, how many a plan may have, and what
`run context` tells the workers about it.

## Requirements

### Requirement: Repairable files come from the configuration
A file SHALL be repairable exactly when its repository-relative path matches at least one pattern of `execution.adaptive_repair.paths` and lies neither under `sinsekvo/` nor under the OpenSpec root. In a pattern, `*` matches any characters within one path segment and `**` matches any number of whole segments, including none; every other character matches itself, and case matters. With an empty list no file is repairable.

#### Scenario: Directory pattern
- **WHEN** the patterns hold `tests/**`
- **THEN** `tests/unit/test_export.py` and `tests/conftest.py` are repairable, and `src/tests_helper.py` is not

#### Scenario: File name pattern at any depth
- **WHEN** the patterns hold `**/*.test.*`
- **THEN** `app.test.ts` and `web/src/app.test.ts` are repairable, and `web/src/app.ts` is not

#### Scenario: Protected directories
- **WHEN** the patterns hold `**` and the OpenSpec root is `openspec`
- **THEN** `openspec/specs/demo/spec.md` and `sinsekvo/plans/demo/plan.md` are not repairable

#### Scenario: Feature turned off
- **WHEN** `execution.adaptive_repair.paths` is an empty list
- **THEN** no file is repairable

### Requirement: A plan has a limit of adaptive repairs
A plan SHALL count one adaptive repair for every Apply attempt of any of its items that recorded at least one repaired file. The count MUST NOT exceed `execution.adaptive_repair.max_per_plan`. The repairs left are that limit minus the count, and never less than zero.

#### Scenario: Count across items
- **WHEN** an Apply attempt of item `003` and one of item `007` each recorded repaired files and the limit is 5
- **THEN** the plan has 2 adaptive repairs and 3 left

#### Scenario: Several files in one attempt
- **WHEN** one Apply attempt recorded three repaired files
- **THEN** it counts as one adaptive repair

### Requirement: The context names the repair policy
`sinsekvo run context` for an item SHALL hold the member `adaptiveRepair` with `paths` (the configured patterns), `remaining` (the repairs the plan has left) and `recorded` (the item's recorded repairs, each with its Apply attempt number and its files). For the final stage the member is `null`.

#### Scenario: Default configuration, nothing repaired
- **WHEN** the context of an item at `apply` is requested under the default configuration
- **THEN** `adaptiveRepair.paths` holds the five default patterns, `remaining` is 5 and `recorded` is empty

#### Scenario: Item with a recorded repair
- **WHEN** Apply attempt 3 of the item recorded `tests/agent_evals/stub_agent.py` and the context of its Verify stage is requested
- **THEN** `adaptiveRepair.recorded` holds one entry with attempt 3 and that file, and `remaining` is 4

#### Scenario: Final stage
- **WHEN** the context is requested with `--final`
- **THEN** `adaptiveRepair` is `null`

### Requirement: A failed verification may name failures outside the item
When Verify is closed as `failed` with at least one finding whose `origin` is `outside`, the item SHALL return to `apply` like any failed verification only if the file of every such finding is repairable and the plan has a repair left. Otherwise the attempt is recorded as failed and the item is blocked at `verify`: with the code `repair.outside_policy` when a file is not repairable, else with `repair.limit_reached`. The blocker names the files.

#### Scenario: Flaky test of an earlier item
- **WHEN** Verify fails with one finding of origin `outside` for `tests/agent_evals/stub_agent.py`, the patterns hold `tests/**` and the plan has repairs left
- **THEN** the item is `running` at `apply`, and the Apply context names the failed evidence

#### Scenario: File outside the patterns
- **WHEN** Verify fails with a finding of origin `outside` for `src/app/signals.py` and the patterns hold only `tests/**`
- **THEN** the item and the plan are `blocked`, the item's stage is `verify`, and the blocker has the code `repair.outside_policy` and names `src/app/signals.py`

#### Scenario: Limit reached
- **WHEN** Verify fails with a repairable finding of origin `outside` and the plan has no repair left
- **THEN** the item is blocked at `verify` with the code `repair.limit_reached`

#### Scenario: Findings of the item only
- **WHEN** Verify fails with findings that all have the origin `item`
- **THEN** the patterns and the limit are not consulted

### Requirement: An Apply attempt records its adaptive repairs
When Apply is closed with implementation evidence that lists adaptive repairs, every listed file SHALL be repairable and the plan SHALL have a repair left. Then the closed attempt records the files in `adaptiveRepair`, the event of the transition names them, and the outcome is handled as usual. Otherwise the attempt is closed as `blocked` and the item is blocked at `apply` with `repair.outside_policy` or `repair.limit_reached`, and the command exits with code 3.

#### Scenario: Repair within the policy
- **WHEN** Apply is closed as passed with evidence listing the repair of `tests/agent_evals/stub_agent.py`, which the patterns allow
- **THEN** the item moves to `verify`, the attempt records that file, and the `stage.passed` event names it

#### Scenario: Reported file outside the patterns
- **WHEN** Apply is closed as passed with evidence listing the repair of `src/app/signals.py`, which no pattern matches
- **THEN** the command exits with code 3 and the code `repair.outside_policy`, the item is blocked at `apply`, and no file in the worktree is changed by the command

#### Scenario: Evidence without repairs
- **WHEN** Apply is closed with evidence whose `adaptiveRepairs` is empty or absent
- **THEN** the attempt records no repaired file and the plan's count is unchanged

### Requirement: A repair blocker needs a decision
`run start` SHALL resume an item that is blocked with `repair.outside_policy` or `repair.limit_reached` only after the plan was approved again, or when the current configuration admits the repair: every file the blocker names is repairable and the plan has a repair left. Otherwise it exits with code 3 and the code `run.blocked`.

#### Scenario: Unchanged plan and configuration
- **WHEN** an item was blocked with `repair.outside_policy` and `run start` is invoked without any change
- **THEN** it exits with code 3 and the code `run.blocked`, naming the blocker, and no lock exists afterwards

#### Scenario: Patterns widened
- **WHEN** the developer adds a pattern that matches the named file, and `run start` is invoked with the provenance acknowledgement
- **THEN** the item is resumed

#### Scenario: Amended plan approved
- **WHEN** a revised plan was approved after the block
- **THEN** `run start` resumes the item

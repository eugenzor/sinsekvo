# Spec Delta

## Purpose

Defines the `#### Stages` section that Sinsekvo writes into `plan.md` for a completed item: the rows and formats of its table, the one moment it is written, and that it is optional, so that no missing value and no failed write ever blocks an item.

## ADDED Requirements

### Requirement: The table is written when the item completes
When an item completes under an approval of digest version 2, Sinsekvo SHALL set the item's completion marker and insert its `#### Stages` section in one atomic replacement of `plan.md`, after the state and the event are written. The section SHALL be inserted directly after the line ending of the item's last non-blank line. Every byte outside the marker and the inserted section MUST be preserved.

#### Scenario: Second item of three completes
- **WHEN** item `002` of a three-item plan completes
- **THEN** `plan.md` differs from its previous content in the marker byte of item `002` and in one inserted run of bytes that ends the item, items `001` and `003` are byte-identical, and `plan validate` reports the same digest and revision as before

#### Scenario: Nothing before completion
- **WHEN** an item passes Explore, Propose, Apply and Verify
- **THEN** `plan.md` is byte-identical to its approved content

#### Scenario: Last item of a plan
- **WHEN** the last item of a plan whose file ends with a line ending completes
- **THEN** the section is the end of the file and the file still ends with a line ending

### Requirement: Section layout
The inserted bytes SHALL be an empty line, the line `#### Stages`, an empty line, a table header, a separator row and one row per stage, each line ended with the line ending of the item's completion line. The header cells are `Action`, `Model`, `Effort`, `Tokens`, `Price`, `Started at` and `Duration`. A line is `| `, the cells joined by ` | `, and ` |`; every cell is padded with spaces on the right to the widest cell of its column, and the separator cells are hyphens of that width.

#### Scenario: Rendered section
- **WHEN** an item whose stages each ran once completes
- **THEN** the section reads

  ```
  #### Stages

  | Action  | Model  | Effort | Tokens | Price  | Started at        | Duration |
  | ------- | ------ | ------ | ------ | ------ | ----------------- | -------- |
  | explore | fable  | high   | 210k   | ~$0.40 | 2026-12-17 09:02Z | 4m       |
  ```

  followed by the rows of propose, apply, verify and archive

#### Scenario: CRLF plan
- **WHEN** the completion line of the item ends with CRLF
- **THEN** every inserted line ends with CRLF

### Requirement: One row per stage that ran
The table SHALL hold one row for each stage of the item that has at least one attempt, in the order explore, propose, apply, verify, archive. The action cell is the stage name, followed by ` x<n>` when the stage has `n` attempts and `n` is greater than one. Figures of a stage are taken over all of its attempts.

#### Scenario: Apply repeated after a failed verification
- **WHEN** an item completes after three Apply attempts and two Verify attempts
- **THEN** the table has five rows and the action cells of two of them read `apply x3` and `verify x2`

#### Scenario: Stage order
- **WHEN** any item completes
- **THEN** its rows appear in the order explore, propose, apply, verify, archive

### Requirement: Model and effort cells
The model cell SHALL list the models that the recorded usage of the stage's attempts names, in the order of first use and joined by `, `. When no attempt of the stage has a usage, it SHALL be the requested model of the stage's last attempt. The effort cell SHALL be the requested effort of the stage's last attempt.

#### Scenario: Usage names the model
- **WHEN** the usage of the Apply attempt names `claude-opus-5-5` and the requested model is `opus`
- **THEN** the model cell reads `claude-opus-5-5`

#### Scenario: No usage
- **WHEN** no attempt of a stage has a usage and the requested model is `opus` with effort `medium`
- **THEN** the model cell reads `opus` and the effort cell reads `medium`

### Requirement: Tokens and price cells
The tokens cell SHALL be the sum of the four token counts over the stage's attempts that have a usage: below 1,000 as digits, below 999,500 in thousands rounded half up with `k`, otherwise in millions with one decimal with `M`. The price cell SHALL be the sum of their recorded costs in US dollars with two decimals after `~$`, or `<$0.01` for a cost above zero and below half a cent. A sum that misses an attempt of the stage ends with `+`. A cell for which nothing is recorded is empty.

#### Scenario: Token formats
- **WHEN** the token sums of three stages are 812, 209,553 and 3,104,000
- **THEN** their tokens cells read `812`, `210k` and `3.1M`

#### Scenario: Price formats
- **WHEN** the cost sums of two stages are 28,000,000 and 3,000 micro-USD
- **THEN** their price cells read `~$28.00` and `<$0.01`

#### Scenario: One of three attempts without usage
- **WHEN** two of three Apply attempts have a usage of 100,000 tokens each with a cost of 0.50 US dollars each, and the third has none
- **THEN** the tokens cell reads `200k+` and the price cell reads `~$1.00+`

#### Scenario: Tokens known, price unknown
- **WHEN** the only attempt of a stage has a usage whose cost is unknown
- **THEN** the tokens cell holds the sum and the price cell is empty

#### Scenario: Nothing known
- **WHEN** no attempt of a stage has a usage
- **THEN** the tokens and price cells are empty and the row still holds its action, model, effort, start and duration

### Requirement: Start and duration cells
The started-at cell SHALL be the start of the stage's first attempt in UTC as `YYYY-MM-DD HH:MMZ`. The duration cell SHALL be the sum over the stage's attempts of the time from start to finish, with minutes rounded down: `<1m` below one minute, `<m>m` below one hour, otherwise `<h>h <mm>m` with two-digit minutes.

#### Scenario: Formats
- **WHEN** the attempts of three stages took 45 seconds, 4 minutes 50 seconds and 1 hour 5 minutes 10 seconds, the first of them starting at `2026-12-17T09:02:41Z`
- **THEN** the duration cells read `<1m`, `4m` and `1h 05m`, and the first started-at cell reads `2026-12-17 09:02Z`

#### Scenario: Several attempts
- **WHEN** a stage has attempts of 10 and 15 minutes with an hour between them
- **THEN** its duration cell reads `25m` and its started-at cell is the start of the first attempt

#### Scenario: Independent of the machine
- **WHEN** the same state is rendered on machines with different time zones and locales
- **THEN** the rendered bytes are identical

### Requirement: The table is optional
When the section cannot be written, Sinsekvo SHALL set only the completion marker, as it does without this capability, and the item SHALL complete. This holds when the current approval has digest version 1, when the item's last non-blank line has no line ending, and when the section or the combined update cannot be produced for any other reason. A completed item without the section is valid and is never reported as drift.

#### Scenario: Plan approved under digest version 1
- **WHEN** an item of a plan whose current approval has digest version 1 completes
- **THEN** exactly the marker byte of that item changes and the approval still matches

#### Scenario: File without a final line ending
- **WHEN** the last item of a plan whose file does not end with a line ending completes
- **THEN** exactly the marker byte changes and no section is written

#### Scenario: Rendering fails
- **WHEN** the section cannot be rendered from the records
- **THEN** the command exits with code 0, the item is completed with its box checked, and no section is written

#### Scenario: No finding for a missing section
- **WHEN** a plan with a completed item that has no `Stages` section is reconciled
- **THEN** no finding concerns the section

### Requirement: The section is rendered from the records alone
The bytes of the section SHALL be determined by the item's recorded attempts and the line ending of its completion line, and by nothing else: not the transcript, the configuration, the clock or the environment. The same function SHALL produce the bytes that are written, the bytes that reconciliation expects and the rows that `status` reports.

#### Scenario: Rates changed after completion
- **WHEN** the rates are changed after an item completed and the plan is reconciled
- **THEN** the expected section equals the written one and no finding is reported

#### Scenario: Written and expected bytes agree
- **WHEN** an item completes and the plan is reconciled without any other change
- **THEN** no finding is reported

### Requirement: The existing plan guard still applies
The combined write SHALL be refused when the file on disk no longer equals the validated content, exactly as the marker write is: the command exits as blocked with `plan.changed_on_disk`, the file keeps the foreign content, and the item remains completed in the state with its box unchecked. Recovery then writes the marker and the section together.

#### Scenario: Plan edited between validation and the write
- **WHEN** `plan.md` is changed between re-validation and the write
- **THEN** the command exits with code 3 and the code `plan.changed_on_disk`, and nothing of the plan is overwritten

#### Scenario: Process ended before the plan write
- **WHEN** the process ends after the state records the item as completed and before `plan.md` is written, and `run recover` runs
- **THEN** the item's box is checked and its section is present, in one replacement of the file

# plan-status Specification

## Purpose

Defines the read-only `status` command that explains where one plan stands: its revisions, the progress of every item, blockers, the next action and the archived OpenSpec changes, with the persisted state kept apart from the drift found in the repository.

## Requirements

### Requirement: Status command
`sinsekvo status <plan-id> [--json]` SHALL report the plan revision, the approved revision, the number of verified completed items and the total, each item's status, stage and attempts, the blockers, the next action and the archive path of every completed item's OpenSpec change. It exits with code 0 whenever it can report and with code 2 when no plan with that ID exists.

#### Scenario: Plan in progress
- **WHEN** `status --json` is run for a four-item plan with items `001` and `002` completed and item `003` at Apply with one open attempt
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `title`, `planRevision`, `approvedRevision`, `progress` holding 2 completed of 4, `persisted`, `drift`, `archivedChanges` naming the two archive paths, and `nextAction`

#### Scenario: Never approved plan
- **WHEN** the command is run for a valid plan without runtime state
- **THEN** `approvedRevision` is null, every item is `pending`, and the next action is to review and approve the plan with its digest

#### Scenario: Unknown plan
- **WHEN** neither `sinsekvo/plans/<plan-id>/` nor an archive of that plan exists
- **THEN** the command exits with code 2 and the code `plan.not_found`

### Requirement: Status is read-only
`status` MUST NOT write or create any file, take the repository lock or the state mutex, or start the OpenSpec executable, and it MUST NOT change any timestamp. It SHALL work while a run holds the lock.

#### Scenario: Status during a run
- **WHEN** the command is run while a run of the plan holds the lock
- **THEN** it exits with code 0 and every file of the repository has the same content and modification time as before

#### Scenario: Repeated status
- **WHEN** the command is run twice against unchanged state
- **THEN** both runs print the same output

### Requirement: Persisted state is separated from drift
The JSON form SHALL hold what `state.json` records under `persisted` (status, state revision, timestamps, the active run, every item with its status, stage, attempts, blocker and archive path, and the final stage) and every reconciliation finding under `drift`, each with its code, action, item and message. The text form SHALL list the findings in a section of their own. A finding never alters the persisted values shown.

#### Scenario: Manually checked unfinished item
- **WHEN** pending item `002` is checked by hand
- **THEN** `persisted` shows item `002` as `pending`, `drift` holds `plan.checkbox_without_completion` for item `002`, progress does not count it, and `plan.md` is byte-identical afterwards

#### Scenario: Manually unchecked completed item
- **WHEN** the box of completed item `001` is unchecked by hand
- **THEN** `persisted` shows item `001` as `completed`, `drift` holds `plan.checkbox_missing` with the action `repair`, and nothing is written

#### Scenario: No drift
- **WHEN** records and repository agree
- **THEN** `drift` is empty and the text form has no drift section

### Requirement: Derived run status
The reported status SHALL be the persisted status, except that a persisted `running` plan is reported as `interrupted` when the state's active run does not hold the lock or its lock is conclusively inactive, and a plan in `sinsekvo/archive/` is reported as `archived`.

#### Scenario: Run with a live owner
- **WHEN** the active run holds the lock and its owner process is alive
- **THEN** the status is `running`

#### Scenario: Session ended abruptly
- **WHEN** the state records an active run and its owner process is gone
- **THEN** the status is `interrupted`, `persisted.status` is `running`, and the next action is to invoke Apply again

#### Scenario: Archived plan
- **WHEN** the plan directory was moved to `sinsekvo/archive/2026-12-05-demo/`
- **THEN** the status is `archived` and the report names that path

### Requirement: Next action
`status` SHALL state exactly one next action, chosen in this order: resolve the first finding that needs a human; review and approve a plan without a matching approval; repair by invoking Apply or `run recover`; continue the stage in progress; run the final verification; archive a completed initiative; nothing for an archived plan. For an item at Apply the text is `finish the owned OpenSpec change and verify acceptance.`

#### Scenario: Item at Apply
- **WHEN** the first unfinished item is at Apply
- **THEN** the next action is `finish the owned OpenSpec change and verify acceptance.`

#### Scenario: Blocked item
- **WHEN** an item is blocked with `attempts.exhausted`
- **THEN** the blockers name the item, its stage, the code and the message, and the next action is to resolve that blocker

#### Scenario: All items archived, final acceptance pending
- **WHEN** every item is completed and the final stage has not passed
- **THEN** progress shows every item, the status is not `completed`, and the next action is the final verification

#### Scenario: Completed plan
- **WHEN** final acceptance is recorded
- **THEN** the status is `completed` with the completion time, and the next action is `sinsekvo archive <plan-id>`

### Requirement: Text form follows the specification example
Without `--json` the command SHALL print the title and plan revision as `<title> — revision <n>`, then `Progress: <completed>/<total> items archived`, a blank line, one row per item with its ID, its title padded to a common column and `<STATUS>` or `<STATUS> / <STAGE>` in upper case, a blank line, and last `Next action: <text>`. Further lines (approved revision, status, final stage, attempts, blockers, archived changes, drift) appear only between the progress line and the next action.

#### Scenario: The example of the specification
- **WHEN** the command is run for a plan titled `Organization permissions`, revision 1, with items `Organization model` and `Memberships` completed, `Permissions` running at Apply and `Administration UI` pending
- **THEN** the output starts with `Organization permissions — revision 1` and `Progress: 2/4 items archived`, holds the rows `001 Organization model       COMPLETED`, `002 Memberships              COMPLETED`, `003 Permissions              RUNNING / APPLY` and `004 Administration UI        PENDING` in that order, and ends with `Next action: finish the owned OpenSpec change and verify acceptance.`

#### Scenario: Terminal without Unicode
- **WHEN** stdout cannot encode the dash of the title line
- **THEN** the line is printed as `<title> - revision <n>` and the command still exits with code 0

### Requirement: Status explains plans that cannot be measured
For an exploration draft, an invalid plan or a plan whose runtime state cannot be read, `status` SHALL still exit with code 0 and report what is known: the status `exploring`, `invalid` or `unknown`, the validation diagnostics or the reason, and no invented item progress.

#### Scenario: Invalid plan
- **WHEN** `plan.md` has validation errors
- **THEN** the status is `invalid`, the diagnostics are listed with their codes and lines, and no item count is reported

#### Scenario: Exploration draft
- **WHEN** the plan directory holds only `exploration.md`
- **THEN** the status is `exploring` and no items are listed

#### Scenario: Unreadable state
- **WHEN** `state.json` is not valid
- **THEN** the status is `unknown`, the drift holds `state.invalid`, and the file is byte-identical afterwards

### Requirement: Status reports approvals and adaptive repairs
`status --json` SHALL hold, under `persisted`, `approvals` (every recorded approval in order, with its plan revision, digest, time, `note` and `amendedItems`) and `adaptiveRepairs` with `used`, `limit` and `repairs`, each repair naming its item, its Apply attempt number and its files. Each attempt of an item lists its `adaptiveRepair` files. The text form prints one line per amendment and per repair between the progress line and the next action, and prints none when there are none. For a plan without recorded state `persisted` stays `null`, and neither form reports an approval or a repair.

#### Scenario: Plan with one amendment and one repair
- **WHEN** revision 4 of a plan was approved with a note that amended item `033`, and Apply attempt 3 of item `033` recorded the repair of `tests/agent_evals/stub_agent.py`
- **THEN** `persisted.approvals` ends with an entry holding revision 4, that note and `amendedItems` `["033"]`, and `persisted.adaptiveRepairs` holds `used` 1, the configured `limit` and one repair for item `033`, attempt 3, with that file

#### Scenario: Nothing amended or repaired
- **WHEN** a plan was approved once and no attempt recorded a repaired file
- **THEN** `approvals` has one entry with `note` `null` and empty `amendedItems`, `adaptiveRepairs.used` is 0 with an empty `repairs` list, and the text form has no line about amendments or repairs

#### Scenario: Never approved plan
- **WHEN** the command is run for a plan without runtime state
- **THEN** `persisted` is `null`, as for every plan that was never approved, and the text form has no line about amendments or repairs

### Requirement: Status names the remedy of an exhausted budget
For an item that is blocked with `attempts.exhausted`, the next action of `status` SHALL name the stage and the attempts used and allowed, and both remedies: approving a revised plan, or raising `execution.max_attempts_per_stage`.

#### Scenario: Verify budget exhausted
- **WHEN** item `033` is blocked at `verify` after two of two allowed attempts
- **THEN** the next action names item `033`, `verify`, 2 of 2 attempts, the plan revision and the attempt limit

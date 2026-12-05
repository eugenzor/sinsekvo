# run-dispatch Specification

## Purpose

Defines how the CLI decides deterministically which item and stage come next, and exactly what context a stage worker receives for it, without calling any AI model.

## Requirements

### Requirement: Run next command
`sinsekvo run next <plan-id> --run-id <id> [--json]` SHALL report, without changing any file, one disposition: `stage` with the target, item ID, change ID, stage, attempt number, whether that attempt is already open, worker, requested model and effort and the state revision; `blocked` with the target, stage, code and message; or `completed`. It exits with code 0 for every disposition.

#### Scenario: Next stage of a fresh run
- **WHEN** `run next --json` is invoked right after the first `run start` of a plan with items `001` to `003`
- **THEN** the disposition is `stage` for target `item`, item `001`, its change ID, stage `explore`, attempt 1 not open, worker `sinsekvo-openspec-explore`, model `fable`, effort `high`, and the current state revision

#### Scenario: Run ID of another run
- **WHEN** the given run ID is not the run that holds the lock
- **THEN** the command exits with code 5

#### Scenario: Approval no longer matches
- **WHEN** an approved byte of the plan changed
- **THEN** the command exits with code 6 and changes nothing

### Requirement: One item at a time, in order
The next item SHALL be the first item in document order that is not completed, and it is eligible only when all its dependencies are completed. When that item is blocked, the disposition is `blocked` and no later item is ever offered.

#### Scenario: Earlier item blocked
- **WHEN** item `001` is blocked and item `002` is pending
- **THEN** `run next` reports `blocked` for item `001` with its stage and blocker code, and never offers item `002`

#### Scenario: Item in progress
- **WHEN** item `002` is running at stage `verify` with an open attempt 1
- **THEN** `run next` reports item `002`, stage `verify`, attempt 1, open, and the worker `sinsekvo-verify`

### Requirement: Completed items are checked before the next item
Before offering work, `run next` SHALL compare the completion checkboxes with the state. A completed item whose box is unchecked yields a `blocked` disposition with the code `plan.checkbox_missing`. A checked box of an item that is not completed is reported as drift and never causes work to be skipped.

#### Scenario: Missing checkmark
- **WHEN** completed item `001` is unchecked by hand
- **THEN** `run next` reports `blocked` with `plan.checkbox_missing` naming item `001`

#### Scenario: Checkmark without completion
- **WHEN** pending item `002` is checked by hand
- **THEN** `run next` still offers item `002` at its current stage and reports the drift for item `002`

### Requirement: Final verification after the last item
When every item is completed and checked, `run next` SHALL offer target `final`, stage `verify`, with the verification worker, model and effort, until final acceptance is recorded; then the disposition is `completed`.

#### Scenario: All items archived
- **WHEN** every item is completed and the final stage has not passed
- **THEN** the disposition is `stage` for target `final`, stage `verify`, worker `sinsekvo-verify`, with the verification model and effort

#### Scenario: Completed plan
- **WHEN** final acceptance has been recorded
- **THEN** the disposition is `completed` with `completedAt`

### Requirement: Run context command
`sinsekvo run context <plan-id> (<item-id> | --final) [--json]` SHALL report, without changing any file or taking the lock, the context of the current stage: the exact prompt text, the canonical plan path, the item's title, acceptance criteria, dependencies and change ID, the stage and attempt, the approved initiative context, prior outcomes, the configured checks and the evidence path for the attempt.

#### Scenario: Exact prompt
- **WHEN** the context of an item whose prompt holds tabs, trailing spaces, `$HOME` and `- [ ] Complete` is requested
- **THEN** `prompt` equals the bytes between the item's fence delimiter lines, decoded as UTF-8, and `planPath` is `sinsekvo/plans/<plan-id>/plan.md`

#### Scenario: Approved initiative context
- **WHEN** the plan directory holds `proposal.md` and `exploration.md`
- **THEN** the initiative context holds the plan title, goal, acceptance criteria, approved revision and digest and the path of `proposal.md`, and does not reference `exploration.md`

#### Scenario: Prior outcomes
- **WHEN** items `001` and `002` are completed and the context of item `003` is requested
- **THEN** prior outcomes list both items with their change IDs, archive paths and verification evidence paths

#### Scenario: Checks as argument arrays
- **WHEN** `verification.item_checks` is `[["uv", "run", "pytest"]]`
- **THEN** the item context lists that check as the array `["uv", "run", "pytest"]`, and the final context lists `verification.final_checks`

#### Scenario: Unknown item
- **WHEN** the item ID is not in the plan, or both an item ID and `--final` are given, or neither
- **THEN** the command exits with code 2

### Requirement: Verification context
For the Verify stage and the final stage, the context SHALL include the current input fingerprint and, after a failed verification, the path of that failed evidence, so that the verifier and the repairing Apply worker receive them.

#### Scenario: Fingerprint for the verifier
- **WHEN** the context of an item at stage `verify` is requested
- **THEN** it holds the fingerprint computed from the current repository

#### Scenario: Findings for the repair
- **WHEN** Verify failed and the item returned to Apply
- **THEN** the Apply context names the failed verification evidence

### Requirement: Archived plan disposition
For a plan whose status is `archived`, `run next` SHALL report the disposition `completed` with `completedAt` and the `archivePath`, without reading the plan directory, which is no longer in `sinsekvo/plans/`. For every other disposition `archivePath` is null.

#### Scenario: Automatic archive during the run
- **WHEN** final acceptance archived the plan under the automatic archive policy and the run's owner invokes `run next`
- **THEN** the disposition is `completed`, `archivePath` names `sinsekvo/archive/<date>-<plan-id>`, and the exit code is 0

#### Scenario: Completed plan that is not archived
- **WHEN** final acceptance was recorded without the policy
- **THEN** the disposition is `completed` and `archivePath` is null

# plan-listing Specification

## Purpose

Defines the deterministic `list` command that shows every non-archived initiative with its verified progress and its last activity or completion date, as aligned terminal text and as a versioned JSON object, without locking or changing anything.

## Requirements

### Requirement: List command and discovery
`sinsekvo list [--json]` SHALL show one row for every directory in `sinsekvo/plans/`, including completed plans that were not archived yet. It MUST NOT show a plan that was moved to `sinsekvo/archive/` or whose archived status is reconciled, and it MUST NOT drop a directory because its plan is invalid or unreadable. It needs no agent session, no AI call, no network access and no OpenSpec executable.

#### Scenario: Mix of plans
- **WHEN** the repository holds a pending plan, an interrupted plan, a completed plan and an archived plan
- **THEN** the pending, interrupted and completed plans are listed and the archived plan is not

#### Scenario: Completed but not archived
- **WHEN** a plan's final acceptance is recorded and `sinsekvo archive` was not run
- **THEN** the plan is listed

#### Scenario: Interrupted archive
- **WHEN** the state records a plan as archived while its directory is still in `sinsekvo/plans/`
- **THEN** the plan is listed with a diagnostic stating that its archive is pending

### Requirement: Verified item counts
For a plan that is not completed, the row SHALL show the number of verified completed items and the total number of items. An item is counted only when the state records it as completed, its recorded archive exists as the single archive of its change, and its box is checked. OpenSpec task checkboxes and unverified plan checkmarks are never counted.

#### Scenario: Two of four completed
- **WHEN** two items of a four-item plan are completed with evidence and checked
- **THEN** the row shows `2/4 items` and the JSON entry has `completedItems` 2 and `totalItems` 4

#### Scenario: Never started
- **WHEN** a valid plan with 39 items was never approved and no box is checked
- **THEN** the row shows `0/39 items`

#### Scenario: Unverified checkmark
- **WHEN** an item that is not completed is checked by hand
- **THEN** it is not counted, the row carries the note `discrepancy`, and the JSON entry has a `diagnostic` with the code `plan.checkbox_without_completion`

#### Scenario: Removed checkmark
- **WHEN** the box of a completed item is unchecked by hand
- **THEN** that item is not counted, the row carries the note `discrepancy`, and `plan.md` is byte-identical afterwards

### Requirement: Complete only after final acceptance
The row SHALL show `✓ Complete` and the completion date only when the plan's completion is confirmed: every item verified completed and final acceptance recorded. When every item is done and final acceptance is pending or failed, the row shows the item fraction with the note `verification pending` or `blocked`, and `completedAt` is null.

#### Scenario: Accepted plan
- **WHEN** final acceptance was recorded on 9 December 2026 local time
- **THEN** the row shows `✓ Complete` and `9/12/2026`, and the JSON entry has the status `completed` and the UTC `completedAt`

#### Scenario: Final verification failed
- **WHEN** every box is checked and the final stage is blocked
- **THEN** the row shows `12/12 items` with the note `blocked` and not `Complete`

#### Scenario: Final verification pending
- **WHEN** the last item was archived and the final stage has not passed
- **THEN** the row shows the full fraction with the note `verification pending`

### Requirement: Activity time and local dates
The time of an incomplete plan SHALL be relative to its latest `updatedAt` among `state.json` and `metadata.json` (their `createdAt` when nothing happened later): `just now` under one minute, then `<n>m ago`, `<n>h ago` and `<n>d ago`, each rounded down. Completion dates use `D/M/YYYY` without leading zeros in the local timezone. A plan without any recorded time shows `-`. File modification times are never used.

#### Scenario: Relative steps
- **WHEN** plans were last active 30 seconds, 12 minutes, 3 hours and 2 days ago
- **THEN** their rows show `just now`, `12m ago`, `3h ago` and `2d ago`

#### Scenario: Local timezone
- **WHEN** a plan was completed at `2026-12-09T22:30:00Z` and the local timezone is fourteen hours ahead of UTC
- **THEN** the row shows `10/12/2026` and the JSON entry shows `2026-12-09T22:30:00Z`

#### Scenario: Plan without recorded times
- **WHEN** a valid plan has neither `metadata.json` nor runtime state
- **THEN** its row shows `-` as its time and the JSON entry has `createdAt` and `updatedAt` null

### Requirement: Ordering
Plans whose completion is not confirmed SHALL come first, ordered by descending activity time, plans without a time last. Completed plans follow, ordered by descending completion time. Equal times are ordered by plan ID. The JSON array has the same order as the text rows.

#### Scenario: Stable order
- **WHEN** plans `b` and `a` were both active three hours ago, plan `c` one hour ago, and plans `y` and `x` were completed yesterday and today
- **THEN** the order is `c`, `a`, `b`, `x`, `y`

### Requirement: Aligned text without truncation
The text form SHALL print `Plans:` and then one row per plan, indented by two spaces, with the plan ID, the progress and the time in columns whose widths follow the longest value. Item fractions are right-aligned so that `items` lines up. A plan ID is never shortened.

#### Scenario: Columns follow the content
- **WHEN** the plans are `direct-api-host` with 10 of 43 items, `add-blog` with 0 of 39 and the completed `seo-optimization`
- **THEN** the rows are `  direct-api-host       10/43 items    3h ago` and `  add-blog               0/39 items    3h ago`, and the row of `seo-optimization` starts its progress `✓ Complete` in the same column as `10/43 items`

#### Scenario: Long plan ID
- **WHEN** a plan ID has 64 characters
- **THEN** it is printed in full and the other rows are padded to its width

### Requirement: ASCII fallback
When stdout cannot encode the check mark, the completed indicator SHALL be `[x] Complete`, and every other character that cannot be encoded is replaced, so that the command never fails on output encoding.

#### Scenario: ASCII terminal
- **WHEN** `list` runs with an ASCII stdout encoding and a completed plan exists
- **THEN** it exits with code 0 and the row shows `[x] Complete` and the date

### Requirement: Drafts, invalid and unknown plans
A directory without `plan.md` that holds `exploration.md` or `metadata.json` SHALL be listed as `Exploring` with null counts. A plan that does not validate is listed as `invalid`. A plan whose progress cannot be determined safely (unreadable state, or traces of execution without runtime state) is listed with `?` in place of its completed count and the status `unknown`. No count is invented, and each such JSON entry carries a `diagnostic` with a code and a message.

#### Scenario: Exploration draft
- **WHEN** a plan directory holds only `exploration.md` and its `metadata.json`
- **THEN** the row shows `Exploring` and its activity time, and the JSON entry has the status `exploring` and `completedItems` and `totalItems` null

#### Scenario: Invalid plan
- **WHEN** a plan has validation errors
- **THEN** the row shows `invalid`, the JSON entry has the status `invalid`, null counts and a `diagnostic`, and the exit code is 0

#### Scenario: Unknown progress in a new clone
- **WHEN** a valid five-item plan has two checked boxes, no completion record and no runtime directory
- **THEN** the row shows `?/5 items`, and the JSON entry has the status `unknown`, `completedItems` null and `totalItems` 5

#### Scenario: Completed plan in a new clone
- **WHEN** a plan has no runtime directory and its completion is confirmed by its completion record and archives
- **THEN** the row shows `✓ Complete` with the recorded date

### Requirement: Empty result
When `sinsekvo/plans/` holds no plan directory or does not exist, the text form SHALL print `No plans found.` and the JSON form an empty `plans` array, both with exit code 0.

#### Scenario: Empty repository
- **WHEN** `list` is run in a repository without plans
- **THEN** stdout is `No plans found.` and the exit code is 0

#### Scenario: Only archived plans
- **WHEN** every plan was archived
- **THEN** the result is the same empty result

### Requirement: Listing never locks or writes
`list` MUST NOT take the repository lock or the state mutex, and MUST NOT create, change or touch any file. It SHALL read each file once as an atomic snapshot and work while a run holds the lock. When a plan directory changes while it is read, its row has the status `unknown` and a diagnostic instead of mixed data.

#### Scenario: Listing during execution
- **WHEN** `list` and `list --json` are run while a run holds the lock
- **THEN** both exit with code 0, show the same plans in the same order, and every file of the repository has the same content and modification time as before

#### Scenario: Listing does not move activity time
- **WHEN** `list` is run twice one minute apart on an idle repository
- **THEN** `updatedAt` of every plan is unchanged between the two JSON results

### Requirement: JSON form
`list --json` SHALL print one object with `schemaVersion` 1 and a `plans` array. Each entry has `id`, `status` (`exploring`, `proposed`, `approved`, `running`, `interrupted`, `paused`, `blocked`, `completed`, `invalid` or `unknown`), `completedItems`, `totalItems`, `createdAt`, `updatedAt` and `completedAt`, and a `diagnostic` object only when there is something to report. Counts and times are null when unknown; times are UTC `YYYY-MM-DDTHH:MM:SSZ`, never relative.

#### Scenario: Paused plan
- **WHEN** a plan with 10 of 43 verified items was paused
- **THEN** its entry is `{"id": "direct-api-host", "status": "paused", "completedItems": 10, "totalItems": 43, "createdAt": "...", "updatedAt": "...", "completedAt": null}` with UTC timestamps and no `diagnostic` member

#### Scenario: Interrupted plan
- **WHEN** the state records an active run whose owner process is gone
- **THEN** the entry has the status `interrupted` and the text row carries the note `interrupted`

#### Scenario: Same scope as the text form
- **WHEN** both forms are produced from the same repository state
- **THEN** the JSON entries name exactly the plans of the text rows, in the same order

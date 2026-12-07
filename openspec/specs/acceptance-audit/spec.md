# acceptance-audit Specification

## Purpose

Proves that the finished project meets its specification: every acceptance scenario AC-01 to AC-48 is mapped to the evidence that demonstrates it, every section of the specification is reviewed against the implementation, and automated checks keep both records true.

## Requirements

### Requirement: Acceptance matrix
`docs/acceptance.md` SHALL contain one row for each acceptance scenario of section 16 of the specification, AC-01 to AC-48, in the order of the specification. Each row SHALL state the scenario's ID and name at least one piece of evidence: an automated test by its file and test name, or a check of a stored real-session record by the record's path and the check's name.

#### Scenario: Every scenario has a row
- **WHEN** `docs/acceptance.md` is compared with the scenario table of the specification
- **THEN** it has exactly one row for each of AC-01 to AC-48, in the same order, and no row for an ID the specification does not define

#### Scenario: Every row names evidence
- **WHEN** a row of `docs/acceptance.md` is read
- **THEN** it names at least one automated test or one check of a stored real-session record

#### Scenario: Partial demonstration is stated
- **WHEN** part of a scenario's expected result is demonstrated only by the real-session record, or cannot be observed at all (such as a worker's effective effort)
- **THEN** the row says which part each piece of evidence demonstrates and what remains unobservable

### Requirement: Referenced evidence exists
An automated check SHALL fail when `docs/acceptance.md` lacks a scenario, names a test that does not exist in the test suite, or names a record check that the stored record does not report as passed.

#### Scenario: Referenced test was removed or renamed
- **WHEN** a row names a test function that no longer exists in the named file
- **THEN** the check fails and names the row and the missing test

#### Scenario: Referenced record check is absent
- **WHEN** a row names a check that the stored session record does not list as passed
- **THEN** the check fails and names the row and the check

#### Scenario: Scenario without a row
- **WHEN** a row of `docs/acceptance.md` is deleted or the specification gains a scenario
- **THEN** the check fails and names the scenario without a row

#### Scenario: Complete matrix
- **WHEN** every scenario has a row and every reference resolves
- **THEN** the check passes

### Requirement: Scenarios only a real agent can demonstrate cite the session record
Scenarios whose expected result depends on what a real agent does (AC-02 for exploring and proposing, AC-04 for the second item building on the first, AC-23 and AC-36 for delegation to the routed workers) SHALL cite the stored real-session record as evidence. Results of the simulated agent alone MUST NOT be presented as demonstrating them.

#### Scenario: Explore and propose of a three-item initiative
- **WHEN** the row of AC-02 is read
- **THEN** it cites the record's checks that only the exploration document was written and that a valid three-item plan was proposed without application edits or OpenSpec changes

#### Scenario: Default routing in a real run
- **WHEN** the rows of AC-23 and AC-36 are read
- **THEN** they cite the record's routing, provenance and verification checks, and state that the host reported each worker's model but not its effort

### Requirement: Unsafe identifiers are refused by every command
Every command that takes a plan ID or an item ID SHALL refuse an identifier that is not a safe slug (path traversal, a path separator, uppercase letters, an empty value) with exit code 2 before it creates or changes any file. (AC-14)

#### Scenario: Malicious plan ID
- **WHEN** `../x`, `a/b` or `Demo` is passed as the plan ID to `plan validate`, `plan approve`, `plan record`, `status`, `archive`, `run start`, `run next`, `run context`, `run transition`, `run heartbeat`, `run pause`, `run release`, `run reconcile` or `run recover`
- **THEN** the command exits with code 2 and the code `identifier.invalid`, and the repository and everything outside it are unchanged

#### Scenario: Malicious item ID
- **WHEN** `../001` is passed as the item ID to `run context` or `run transition`
- **THEN** the command exits with code 2 and nothing is created or changed

### Requirement: A later item works on the results of earlier items
When an item starts, the changes of the items it follows SHALL already be archived and their specifications merged, so that its change is proposed against the updated source and specifications. (AC-04)

#### Scenario: Second item modifies a capability of the first
- **WHEN** item 001 adds a capability and is completed, and item 002 proposes a change that modifies that capability
- **THEN** the base specification of the capability exists before item 002's Explore stage starts, `run context` of item 002 names item 001's archive, and after item 002 completes the base specification holds the requirement as item 002 modified it

### Requirement: Failed or unconfirmed work is never shown as complete
An item whose verification or archive failed, or whose run was interrupted before its archive was confirmed, SHALL keep an unchecked box and MUST NOT be counted as completed by `list` or `status`; a plan whose final verification failed MUST NOT be reported as complete. (AC-12, AC-44, AC-48)

#### Scenario: Interrupted before the archive is confirmed
- **WHEN** the session ends after the upstream archive of item 001 and before its completion is recorded, and `list --json` and `status --json` are run before the next Apply
- **THEN** the item's line in `plan.md` is still `- [ ] Complete`, `completedItems` does not count the item, and no file changed

#### Scenario: Verification blocked after exhausted repairs
- **WHEN** the verification of item 001 fails until the attempt budget is used up
- **THEN** the item's box is unchecked and `list --json` reports `completedItems` 0

#### Scenario: Failing configured final check
- **WHEN** every item is archived and the final verification reports a configured final check with a nonzero exit code
- **THEN** the plan is not completed, `completedAt` is null, `list` shows the item fraction with a blocked indicator and `sinsekvo archive` refuses the plan

#### Scenario: Corrective item that is already checked
- **WHEN** a corrective item is added to a plan whose final verification failed and its box is already checked
- **THEN** the item is not treated as completed: execution does not start until the box is unchecked

### Requirement: Any edit of approved content stops execution
An edit of approved plan content other than a recognized completion marker SHALL stop a run with exit code 6 until the plan is approved again, whether the edit is in a prompt, a title, the goal or a criterion. (AC-06, AC-47)

#### Scenario: Title, goal or criterion edited after approval
- **WHEN** an item's title, the goal or an acceptance criterion of an approved plan is edited and `run start` or `run transition` is run
- **THEN** the command exits with code 6 and the code `approval.digest_mismatch`, the plan returns to `proposed`, and no stage starts until the plan is approved again

### Requirement: Finished plans answer without effects
Repeating `status`, or starting a run of a completed or archived plan, SHALL return the recorded result and MUST NOT change the content or the modification time of any file. (AC-16, AC-34)

#### Scenario: Repeated status of a completed plan
- **WHEN** `status --json` is run twice on a completed plan
- **THEN** both outputs are identical and every file of the repository keeps its content and modification time

#### Scenario: Start of a completed and of an archived plan
- **WHEN** `run start` is run on a completed plan and on an archived plan
- **THEN** each exits with code 0 naming the terminal status without a run ID, and every file under `sinsekvo/`, including the archive, keeps its content and modification time

### Requirement: Unavailable workflow, model or mapping blocks a start
`run start` SHALL refuse to start with exit code 4, creating no run and no lock, when a bundled Sinsekvo skill is missing, when the host restricts the available models so that a routed model is excluded, or when Codex is the provider and a stage has no Codex model mapping. (AC-13, AC-24, AC-28)

#### Scenario: Bundled skill deleted
- **WHEN** the installed `sinsekvo-verify` skill file is deleted and `doctor` and `run start` are run
- **THEN** `doctor` reports the missing skill and exits with code 4, and `run start` exits with code 4 without creating a run

#### Scenario: Restricted model list
- **WHEN** the host's settings restrict the available models to a list without a routed model and `run start` is run
- **THEN** the command exits with code 4 naming the stage and the model, and no run is recorded

#### Scenario: Codex provider without mappings
- **WHEN** `agent.provider` is `codex`, `codex.models` maps no stage and `run start` is run
- **THEN** the command exits with code 4 naming the unmapped stages, and no run is recorded

### Requirement: Update is refused during a real run
While a run started by `run start` holds the repository lock, `sinsekvo update` SHALL exit with code 5 and MUST NOT change any skill, definition, manifest, state or event record. (AC-25)

#### Scenario: Update while a run is live
- **WHEN** a run was started with `run start` for a live owner process, a newer bundle is installed and `sinsekvo update` is run
- **THEN** the command exits with code 5 and `state.json`, `events.jsonl`, the manifest and every managed file are byte for byte unchanged

### Requirement: One listing shows a mix of plans correctly
A single `sinsekvo list`, in text and in JSON, SHALL show pending, interrupted and completed plans with their verified counts, relative activity and completion date in the specified order, and SHALL omit archived plans. (AC-29)

#### Scenario: Mixed listing
- **WHEN** a repository holds a pending plan, an interrupted plan with one of three items completed, a completed plan and an archived plan, and `list` and `list --json` are run
- **THEN** both show exactly the three plans that are not archived, incomplete plans first by descending activity and the completed plan last, the interrupted plan with `1/3`, the completed plan with the check mark and its completion date as `D/M/YYYY` in text and `completedAt` in UTC in JSON

### Requirement: Specification review
`docs/spec-review.md` SHALL have one entry for every numbered section of the specification, stating how the section is implemented or that it is intentionally not implemented (sections 2.2 and 18), and SHALL list every known deviation with the specification's wording, the actual behavior and the reason. An automated check SHALL fail when a section of the specification has no entry.

#### Scenario: Section without an entry
- **WHEN** the specification has a numbered section that `docs/spec-review.md` does not name
- **THEN** the check fails and names the section

#### Scenario: Deviation is recorded with its reason
- **WHEN** the implementation differs from a statement of the specification
- **THEN** `docs/spec-review.md` lists the statement, what Sinsekvo does instead and why, and the README names the deviation among the known limitations when a user can observe it

#### Scenario: No unimplemented MVP requirement
- **WHEN** the review is complete
- **THEN** every entry of an MVP section is marked implemented or as a recorded deviation, and none is marked missing

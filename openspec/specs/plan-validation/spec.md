# plan-validation Specification

## Purpose

Defines the rules a plan must satisfy beyond its grammar (identity, uniqueness, dependencies, collisions and containment), how every problem is reported, and the read-only `sinsekvo plan validate` command that agents and developers use before a plan can be approved.

## Requirements

### Requirement: Plan identity
The `Plan ID` SHALL be a safe plan identifier equal to the name of the plan's directory. `Schema version` SHALL be exactly `2`. `Revision` SHALL be a positive decimal integer without sign, whitespace or leading zero, of at most 18 digits.

#### Scenario: Plan ID differs from its directory
- **WHEN** `sinsekvo/plans/alpha/plan.md` declares `Plan ID: beta`
- **THEN** the plan is rejected with `plan.id.mismatch` at the line of that entry

#### Scenario: Unsafe plan ID
- **WHEN** the plan declares `Plan ID: ../escape` or `Plan ID: Alpha`
- **THEN** the plan is rejected with `plan.id.invalid`

#### Scenario: Unsupported schema version
- **WHEN** the plan declares `Schema version: 1` or `Schema version: 3`
- **THEN** the plan is rejected with `plan.schema_version.unsupported` naming the supported version

#### Scenario: Invalid revision
- **WHEN** the plan declares `Revision: 0`, `Revision: -1`, `Revision: 1.5`, `Revision: 01` or `Revision: one`
- **THEN** the plan is rejected with `plan.revision.invalid`

#### Scenario: Revision too long
- **WHEN** the plan declares a revision of 19 digits, or of several thousand digits
- **THEN** the plan is rejected with `plan.revision.invalid` and the command exits with code 2, not with an unexpected error

### Requirement: Unique and safe item and change identifiers
Item identifiers and change identifiers SHALL be safe identifiers, and each SHALL be unique within the plan.

#### Scenario: Duplicate change ID
- **WHEN** two items declare the same `Change ID`
- **THEN** the plan is rejected with `plan.change_id.duplicate` at the line of the second entry, naming the first item

#### Scenario: Duplicate item ID
- **WHEN** two item headings use the identifier `001`
- **THEN** the plan is rejected with `plan.item.id_duplicate` at the line of the second heading

#### Scenario: Unsafe identifiers
- **WHEN** an item heading reads `### 1/2 — Title` or an item declares `Change ID: ../x`, `Change ID: Sv-Demo` or an empty change ID
- **THEN** the plan is rejected with `plan.item.id_invalid` or `plan.change_id.invalid` at the line of the offending value

### Requirement: Dependencies
Every dependency SHALL name an existing item that appears earlier in the document than the dependent item. An item MUST NOT depend on itself, list the same dependency twice, or take part in a dependency cycle.

#### Scenario: Valid chain
- **WHEN** item `002` depends on `001` and item `003` depends on `001, 002`
- **THEN** the plan is valid and the item summary lists those dependencies

#### Scenario: Unknown dependency
- **WHEN** an item depends on `999` and no such item exists
- **THEN** the plan is rejected with `plan.dependency.unknown` at the line of that `Depends on` entry

#### Scenario: Forward dependency
- **WHEN** item `001` depends on `002`, which appears later in the document
- **THEN** the plan is rejected with `plan.dependency.forward`

#### Scenario: Cycle
- **WHEN** item `001` depends on `002` and item `002` depends on `001`, or an item depends on itself
- **THEN** the plan is rejected with `plan.dependency.cycle` naming the items of the cycle

#### Scenario: Repeated dependency
- **WHEN** an item declares `Depends on: 001, 001`
- **THEN** the plan is rejected with `plan.dependency.duplicate`

### Requirement: Change ID collisions with other plans
A change ID SHALL NOT be used by any other known plan, whether under `sinsekvo/plans/` or under `sinsekvo/archive/`. When another plan cannot be read completely, validation SHALL say so with a warning instead of treating its change IDs as known.

#### Scenario: Collision with an active plan
- **WHEN** plan `alpha` and plan `beta` both contain an item with change ID `sv-shared-001-x`
- **THEN** validating either plan reports `plan.change_id.plan_collision` at the line of that entry, naming the other plan

#### Scenario: Collision with an archived plan
- **WHEN** `sinsekvo/archive/2026-11-30-old/plan.md` contains change ID `sv-old-001-x` and plan `new` uses the same change ID
- **THEN** validating `new` reports `plan.change_id.plan_collision` naming the archived plan's path

#### Scenario: Another plan is unreadable
- **WHEN** another plan directory holds an invalid or legacy plan
- **THEN** the validated plan keeps its own validity and a warning `plan.collision.unverified` names the other plan

#### Scenario: Another plan is badly broken
- **WHEN** another plan, active or archived, has a whitespace-only goal or a revision of several thousand digits
- **THEN** validating a valid plan still succeeds with a warning for each such plan

### Requirement: Change ID collisions with OpenSpec changes
A change ID SHALL NOT equal the identifier of an active or archived OpenSpec change unless the plan owns that change. A plan owns the changes that its runtime state records as owned; a plan without runtime state owns none. `plan validate`, `plan approve`, `plan record`, `run start` and `run transition` all apply this ownership.

#### Scenario: Unrelated active change
- **WHEN** `openspec/changes/sv-demo-001-model/` exists, the plan has no runtime state, and a plan item declares that change ID
- **THEN** `plan validate` reports `plan.change_id.openspec_collision` at the line of that entry, naming the active change

#### Scenario: Unrelated archived change
- **WHEN** `openspec/changes/archive/2026-11-30-sv-demo-001-model/` exists, the plan has no runtime state, and a plan item declares `sv-demo-001-model`
- **THEN** `plan validate` reports `plan.change_id.openspec_collision` naming the archive directory

#### Scenario: Similar but different names
- **WHEN** the only OpenSpec changes are `sv-demo-001-model-extra` and the archive `2026-11-30-other-sv-demo-001-model`
- **THEN** a plan item with change ID `sv-demo-001-model` does not collide

#### Scenario: Owned change
- **WHEN** validation is given `sv-demo-001-model` as a change the plan owns and that change exists in OpenSpec
- **THEN** no collision is reported for it

#### Scenario: Ownership recorded by execution
- **WHEN** the plan's runtime state records that item `001` owns `sv-demo-001-model` and that change is active or archived
- **THEN** `plan validate` reports no collision for it and the plan stays valid

#### Scenario: Revised plan with a started item is recorded
- **WHEN** the plan's runtime state records that item `001` owns the active change `sv-demo-001-model`, the plan's revision is raised, and `sinsekvo plan record <plan-id> --activity proposal` is run
- **THEN** the command exits with code 0 and records the new proposal revision

#### Scenario: Recording still rejects a change the plan does not own
- **WHEN** an active OpenSpec change has the change ID of an item whose change the plan's runtime state does not record as owned, and `sinsekvo plan record <plan-id> --activity proposal` is run
- **THEN** the command exits with code 2, reports `plan.change_id.openspec_collision` and writes nothing

#### Scenario: Unreadable runtime state
- **WHEN** the plan's `state.json` is malformed
- **THEN** `plan validate` exits with code 2 and the code `state.invalid`, and writes nothing

### Requirement: Companion files stay inside the plan directory
The plan directory SHALL resolve inside the repository root, and `plan.md`, `proposal.md`, `exploration.md`, `metadata.json` and `report.md` SHALL each, when present, be a regular file that resolves inside the plan directory after symbolic links are followed. A file that fails this is never read.

#### Scenario: Proposal linked outside the plan directory
- **WHEN** `proposal.md` is a symbolic link to a file outside the plan directory
- **THEN** the plan is rejected with `plan.companion.escapes` naming `proposal.md` and no digest is reported

#### Scenario: Plan file linked outside the repository
- **WHEN** `plan.md` is a symbolic link to a file outside the repository
- **THEN** the plan is rejected with `plan.companion.escapes` and the target is not read

#### Scenario: Link that stays inside the plan directory
- **WHEN** `proposal.md` is a symbolic link to another regular file in the same plan directory
- **THEN** it is accepted

#### Scenario: Companion that is not a file
- **WHEN** `proposal.md` is a directory
- **THEN** the plan is rejected with `plan.companion.not_a_file`

#### Scenario: Missing plan file
- **WHEN** the plan directory exists and holds neither `plan.md` nor `plan.json`
- **THEN** the plan is rejected with `plan.file.missing`

### Requirement: Complete, located and stable diagnostics
Validation SHALL report every problem it can find in one run instead of stopping at the first. Each diagnostic SHALL carry a stable code, a severity of `error` or `warning`, a message, the repository-relative path of the file and, when the problem has a position, its 1-based line number. A plan is valid when it has no diagnostic of severity `error`. Diagnostics SHALL be ordered by line, then code.

#### Scenario: Several independent problems
- **WHEN** a plan has an unsupported schema version, a duplicate change ID in its third item and an empty prompt in its fifth item
- **THEN** one validation run reports all three diagnostics, each with the line of its own problem

#### Scenario: Deterministic order
- **WHEN** the same invalid plan is validated twice
- **THEN** both runs report the same diagnostics in the same order

#### Scenario: Warning only
- **WHEN** the only diagnostic is a warning
- **THEN** the plan is valid

### Requirement: Plan validate command
`sinsekvo plan validate <plan-id> [--json]` SHALL validate `sinsekvo/plans/<plan-id>/` and report validity, all diagnostics and, for a valid plan, the title, plan revision, ordered item summary and approval digest. It SHALL exit with code 0 for a valid plan and with code 2 for an invalid one.

#### Scenario: Valid plan as text
- **WHEN** `sinsekvo plan validate organization-permissions` is run on the section 8.1 example
- **THEN** it exits with code 0 and prints the plan ID, `valid`, the title, revision 1, one line per item in document order with its checkbox state, identifier, change ID and dependencies, and the digest

#### Scenario: Valid plan as JSON
- **WHEN** the same command is run with `--json`
- **THEN** stdout is one JSON object with `schemaVersion`, `planId`, `path`, `valid: true`, `legacyFormat: null`, `title`, `planSchemaVersion: 2`, `revision`, an `items` array whose entries hold `id`, `title`, `changeId`, `dependsOn`, `checked` and `line`, a `digest` object and an empty `diagnostics` array

#### Scenario: Invalid plan
- **WHEN** the command is run on a plan with errors, with or without `--json`
- **THEN** it exits with code 2 and reports every diagnostic with its code, severity, path and line; with `--json` the object has `valid: false`, the full `diagnostics` array, and `null` for `title`, `planSchemaVersion`, `revision`, `items` and `digest`, and the diagnostics are also written to stderr

#### Scenario: Unknown plan
- **WHEN** no directory `sinsekvo/plans/<plan-id>/` exists
- **THEN** the command exits with code 2 and the error code `plan.not_found`

#### Scenario: Unreadable plan file
- **WHEN** `plan.md` or `proposal.md` of the validated plan exists inside the plan directory but cannot be read
- **THEN** the command exits with code 2 and the error code `plan.file.unreadable`, naming the file

#### Scenario: Malicious plan identifier
- **WHEN** the plan identifier argument is `../../etc`, `a/b`, `Plan` or an empty string
- **THEN** the command exits with code 2 before reading any path derived from it

#### Scenario: Root plan of this repository
- **WHEN** a copy of this repository's root `plan.md` is placed at `sinsekvo/plans/sinsekvo-mvp/plan.md` in a temporary repository and validated
- **THEN** the command exits with code 0 and reports seven items in order `001` to `007`

### Requirement: Validation is read-only
`plan validate` SHALL NOT create, change or delete any file, SHALL NOT start the OpenSpec executable, and SHALL NOT need network access. In particular no JSON plan, plan mirror or prompt file is ever written.

#### Scenario: Repository unchanged after validation
- **WHEN** `plan validate` is run on a valid plan, on an invalid plan and on a legacy plan
- **THEN** every file and directory of the repository, including the runtime directory, is byte-identical afterwards and no `plan.json` or prompt file exists

#### Scenario: No OpenSpec executable available
- **WHEN** `plan validate` is run while no `openspec` executable can be found
- **THEN** it completes with the same result as when the executable is present

### Requirement: Responsiveness for large plans
Validation SHALL remain responsive for plans that contain hundreds of items.

#### Scenario: Five hundred items
- **WHEN** a valid plan with 500 items, each depending on its predecessor, is validated including its digest and collision checks
- **THEN** validation completes in under two seconds and reports 500 items in order

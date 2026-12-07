# Spec Delta

## MODIFIED Requirements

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

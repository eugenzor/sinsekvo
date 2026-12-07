# Spec Delta

## ADDED Requirements

### Requirement: Approval never starts over existing runtime records
When `state.json` of a plan is missing while the plan's runtime directory holds an event log, evidence or intent records, `sinsekvo plan approve` MUST NOT create a new state. It SHALL exit with code 3 and the code `state.missing`, name `sinsekvo run recover <plan-id>` as the resolution, and write nothing.

#### Scenario: State file lost after work began
- **WHEN** an approved plan has an event log with later revisions, its `state.json` is deleted, and `plan approve` is run with the plan's current digest
- **THEN** the command exits with code 3 and the code `state.missing`, no `state.json` is created, no event is appended and the runtime directory is byte for byte unchanged

#### Scenario: Approval after recovery
- **WHEN** `sinsekvo run recover` has rebuilt the state from the evidence and `plan approve` is run with the same digest
- **THEN** the command exits with code 0 and reports that the approval is unchanged, and the state revision continues from the rebuilt state

#### Scenario: Plan without any runtime record
- **WHEN** a plan that was never approved has no runtime directory, or an empty one, and `plan approve` is run with its digest
- **THEN** the approval is recorded as the first approval at state revision 1

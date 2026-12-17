# Spec Delta

## ADDED Requirements

### Requirement: A Stages section that differs from the records is reported
When the state records an item as completed and the item's `Stages` section in `plan.md` differs in any byte from the section rendered from the records, reconciliation SHALL report `plan.stages_mismatch` for that item with the action `repair`. A completed item without the section yields no finding.

#### Scenario: Cell edited by hand
- **WHEN** a cell of the table of completed item `001` is changed by hand
- **THEN** `status` and `run reconcile` report `plan.stages_mismatch` for item `001` with the action `repair`, and write nothing

#### Scenario: Text added to the section
- **WHEN** a paragraph is added below the table of completed item `001`
- **THEN** the finding `plan.stages_mismatch` is reported for item `001`

#### Scenario: Section removed by hand
- **WHEN** the `Stages` section of a completed item is deleted
- **THEN** no finding concerns the section and nothing writes it again

### Requirement: The repair restores the rendered section
The commands that repair `plan.checkbox_missing` SHALL repair `plan.stages_mismatch` by replacing the recorded byte range of the section with the rendered bytes, under the lock, in one atomic replacement that is refused when the file changed on disk. The finding SHALL NOT stop a run from starting or continuing.

#### Scenario: Repair
- **WHEN** `run recover` runs for a plan with that finding
- **THEN** the section of item `001` equals the rendered bytes again, every byte outside it is preserved, the approval still matches, and the finding is gone

#### Scenario: The finding does not stop a run
- **WHEN** `run start` continues a plan with that finding and no other
- **THEN** the section is restored and the run starts

#### Scenario: Unchecked completed item gains its section
- **WHEN** `plan.checkbox_missing` is repaired for an item of a plan approved under digest version 2
- **THEN** the marker and the `Stages` section are written in one replacement of `plan.md`

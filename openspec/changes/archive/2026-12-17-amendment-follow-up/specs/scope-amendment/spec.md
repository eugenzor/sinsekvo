# Spec Delta

## MODIFIED Requirements

### Requirement: Propose continues the owned change of an amended item
For an item that an approval returned to Propose, `run next` SHALL offer the `propose` stage with a new attempt, starting it SHALL NOT report the existing owned change as a collision, and `run context` SHALL hold `amended` as `true` from that approval until a Propose attempt of the item passes, also when further approvals are recorded in between. For every other item `amended` is `false`, among them an item whose definition was changed before its first Propose attempt passed.

#### Scenario: Propose after an amendment
- **WHEN** item `033` was returned to Propose, has the active change it owns, and Propose is started
- **THEN** a Propose attempt opens, the context holds `amended` `true`, and no diagnostic names a change ID collision

#### Scenario: Back to Apply with the new tasks
- **WHEN** the propose worker added tasks to the change, strict validation reports it valid, and Propose is closed as passed
- **THEN** the item is `running` at `apply` in a new round, and `amended` is `false`

#### Scenario: Item that was never amended
- **WHEN** the Propose context of a newly started item is requested
- **THEN** `amended` is `false`

#### Scenario: Further approval before Propose passed
- **WHEN** item `033` was returned to Propose by revision 4, no Propose attempt has passed since, and revision 5 is approved with a change of a pending item only
- **THEN** revision 5 names no amended item, and the context of item `033` still holds `amended` `true`

#### Scenario: Propose passes under the later approval
- **WHEN** a Propose attempt of item `033` then passes under revision 5
- **THEN** `amended` is `false`

#### Scenario: Amended a second time
- **WHEN** item `033` passed Propose after its first amendment, stands at `apply`, and a further revision changes its prompt again
- **THEN** the item returns to Propose and `amended` is `true` again

#### Scenario: Item amended before its first Propose passed
- **WHEN** the prompt of an item whose Explore attempt is open is changed and the plan is approved
- **THEN** the approval names the item in `amendedItems`, and its context holds `amended` `false`, at Explore and at its first Propose attempt

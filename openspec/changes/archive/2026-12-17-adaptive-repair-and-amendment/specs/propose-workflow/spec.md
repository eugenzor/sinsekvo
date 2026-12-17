# Spec Delta

## ADDED Requirements

### Requirement: A started item is changed only on the developer's request
When revising a plan, the skill SHALL have the agent change the title, criteria or prompt of a started, unfinished item only when the developer asked for that change of that item. It SHALL state that such an item returns to its Propose stage when the plan is applied, where its OpenSpec change is brought in line with the new definition.

#### Scenario: Developer widens a started item
- **WHEN** the developer asks to add a repair to the prompt of an item that is blocked at Verify
- **THEN** the skill directs the agent to change that item's prompt, to raise the revision, and to tell the developer that the item's OpenSpec change is revised in its Propose stage when the plan is applied

#### Scenario: Started item without a request
- **WHEN** the developer asks for further work and names no started item
- **THEN** the skill directs the agent to leave every started item's title, criteria and prompt unchanged

#### Scenario: Completed item
- **WHEN** the developer asks to change a completed item
- **THEN** the skill directs the agent to add a corrective item instead, as before

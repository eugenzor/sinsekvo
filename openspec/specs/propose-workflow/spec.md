# propose-workflow Specification

## Purpose

Defines how the bundled `sinsekvo-propose` skill turns an exploration or a clear request into a reviewable proposal and a validated canonical plan, without creating OpenSpec changes or editing application code.

## Requirements

### Requirement: Proposal and plan documents
The `sinsekvo-propose` skill SHALL have the agent write `proposal.md` (why, scope, non-goals, approach, architecture decisions, risks and initiative acceptance criteria) and the canonical `plan.md` in `sinsekvo/plans/<plan-id>/`. It SHALL NOT produce a JSON plan or separate prompt files.

#### Scenario: Documents of a proposed plan
- **WHEN** an agent proposes a three-item initiative in a real session
- **THEN** the plan directory holds `proposal.md` and `plan.md`, and no `plan.json` and no prompt file

#### Scenario: Proposal content is named
- **WHEN** the skill is read
- **THEN** it names the seven parts of `proposal.md` as required content

### Requirement: Plan follows the canonical grammar
The skill SHALL state the plan grammar the CLI validates: the title, the three metadata entries, `Goal`, `Acceptance criteria` and `Items`, and for each item its heading, one completion line, `Change ID`, `Depends on`, its acceptance criteria and one fenced `text` prompt. Every item of a newly proposed plan SHALL start with `- [ ] Complete`.

#### Scenario: Unchecked items with inline prompts
- **WHEN** an agent proposes a three-item initiative in a real session
- **THEN** `plan.md` has three items, each with exactly one unchecked completion line and one prompt fenced with three backticks and `text`

#### Scenario: Example in the skill is valid
- **WHEN** the plan example of the skill is written as the `plan.md` of a plan directory named after its plan ID
- **THEN** `sinsekvo plan validate` reports it as valid

### Requirement: Plan is validated before it is presented
The skill SHALL have the agent run `sinsekvo plan validate <plan-id> --json` after writing the plan, repair every reported error and validate again, and present the plan as ready only when it is valid. It SHALL then record the activity with `sinsekvo plan record <plan-id> --activity proposal` and report the revision, the item count and the approval digest.

#### Scenario: Proposed plan is valid
- **WHEN** the proposal of a real session has finished
- **THEN** `sinsekvo plan validate <plan-id>` exits with code 0 and reports three items

#### Scenario: Invalid plan is not presented as ready
- **WHEN** validation still reports an error the agent cannot repair
- **THEN** the skill has the agent report the diagnostics and state that the plan is not ready to apply

### Requirement: Discovery without an exploration
When the plan directory holds no `exploration.md`, the skill SHALL have the agent perform the initiative-level discovery itself before drafting: the same investigation of source, tests, specifications and active changes that exploration performs. When an exploration exists, the plan SHALL build on it and on the developer's decisions.

#### Scenario: Propose first
- **WHEN** the developer invokes propose for an initiative that was never explored
- **THEN** the skill directs the agent to investigate the repository before it writes the plan

#### Scenario: Propose after explore
- **WHEN** `exploration.md` exists
- **THEN** the skill directs the agent to read it and to carry its decisions and open questions into the proposal

### Requirement: Proposing changes nothing but the plan documents
The skill MUST NOT have the agent change application code or tests, create or change an OpenSpec change or specification, approve the plan or start a run. Approval and execution belong to the apply workflow.

#### Scenario: Repository after propose
- **WHEN** an agent has explored and proposed an initiative in a real session
- **THEN** no file outside `sinsekvo/plans/<plan-id>/` differs from the commit before, OpenSpec lists no active change, and the plan has no approval and no runtime state

### Requirement: Items are cohesive and independently verifiable
The skill SHALL require each item to be cohesive, small enough to verify on its own, ordered after its dependencies, able to complete its own OpenSpec lifecycle, and to carry measurable acceptance criteria and a prompt that states what must change, why and within which boundaries. It SHALL require migration, compatibility, security and integration risks to be named in the proposal.

#### Scenario: Item rules are stated
- **WHEN** the skill is read
- **THEN** it states these item rules and that tightly coupled work is not split artificially

#### Scenario: Dependencies precede dependents
- **WHEN** an agent proposes a three-item initiative in which later items build on earlier ones
- **THEN** every `Depends on` entry names an item that comes earlier in the document

### Requirement: Revising an existing plan
When a plan already exists the skill SHALL have the agent revise it instead of replacing it: completed items and the change IDs of started items stay as they are, new work is added as new items after every started item, and a changed plan gets a higher revision. The skill SHALL state that a revised plan needs approval again when it is applied.

#### Scenario: Corrective item
- **WHEN** a plan has completed items and the developer asks for further work
- **THEN** the skill directs the agent to append a new unchecked item and to leave the completed items byte for byte unchanged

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

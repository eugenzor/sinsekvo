# explore-workflow Specification

## Purpose

Defines what the bundled `sinsekvo-explore` skill makes an agent do when a developer asks to investigate an initiative, which single document it produces and what it must leave untouched.

## Requirements

### Requirement: Exploration investigates the initiative in the repository
The `sinsekvo-explore` skill SHALL direct the agent to examine the relevant source, tests, architecture, existing OpenSpec specifications and active changes before it writes anything, and to identify current behavior, target outcomes, dependencies, alternatives, constraints, risks and gaps in the requirements.

#### Scenario: Skill names what to examine
- **WHEN** the skill is read
- **THEN** it names source, tests, existing specifications and active OpenSpec changes as inputs of the investigation

#### Scenario: Findings come from the repository
- **WHEN** an agent explores an initiative in a repository with an application and tests
- **THEN** the exploration document refers to files of that repository as evidence

### Requirement: Exploration writes only the exploration document
The skill SHALL have the agent write its findings to `sinsekvo/plans/<plan-id>/exploration.md` and nothing else of its own. It MUST NOT change application code or tests, create or change an OpenSpec change or specification, or write `plan.md` or `proposal.md`.

#### Scenario: Only the plan directory changes
- **WHEN** an agent explores an initiative in a real session
- **THEN** every file created or changed lies in `sinsekvo/plans/<plan-id>/`, and the directory holds `exploration.md` and no `plan.md`

#### Scenario: No OpenSpec change
- **WHEN** the exploration has finished
- **THEN** OpenSpec lists no active change and `openspec/specs/` is unchanged

### Requirement: Exploration document content
The skill SHALL require `exploration.md` to contain a problem statement, the current state, the target state, options, constraints, affected capabilities, decisions, open questions and evidence references.

#### Scenario: Sections are named
- **WHEN** the skill is read
- **THEN** it names each of the nine parts as required content of `exploration.md`

### Requirement: Plan identity of an exploration
The skill SHALL use the plan ID the developer gave, or derive a short kebab-case ID from the initiative when none was given, and state the ID it used. When the plan directory already holds a `plan.md`, it SHALL leave `plan.md` and `proposal.md` unchanged.

#### Scenario: Derived identifier
- **WHEN** the developer describes an initiative without a plan ID
- **THEN** the agent creates `sinsekvo/plans/<derived-id>/exploration.md` and reports the derived ID

#### Scenario: Existing plan
- **WHEN** the named plan directory already holds a `plan.md`
- **THEN** the skill tells the agent not to rewrite that plan or its proposal

### Requirement: Questions only for material decisions
The skill SHALL have the agent ask the developer only when a decision materially changes the plan, and record low-risk assumptions as decisions in `exploration.md` instead of asking.

#### Scenario: Unattended exploration
- **WHEN** an agent explores a clearly described initiative in a session without a developer to answer
- **THEN** it finishes without waiting for an answer and the document lists the assumptions it made

### Requirement: Exploration activity is recorded
After writing `exploration.md` the skill SHALL have the agent record the activity with `sinsekvo plan record <plan-id> --activity exploration`, so that the plan is listed as an exploration draft.

#### Scenario: Draft is listed
- **WHEN** an exploration has finished and `sinsekvo list` is run
- **THEN** the plan appears as an exploration draft without an item total

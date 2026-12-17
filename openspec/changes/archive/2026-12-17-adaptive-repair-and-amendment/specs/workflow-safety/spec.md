# Spec Delta

## MODIFIED Requirements

### Requirement: Git is written only by the two commit commands
No bundled skill or worker template SHALL have an agent push, tag, publish or deploy, delete files unrelated to its stage, or run a destructive Git operation. No worker template, and no skill other than `sinsekvo-apply` and `sinsekvo-archive`, SHALL have an agent commit. Those two skills commit only with two fixed commands: one that stages the worktree and one that commits it with a given message.

#### Scenario: Git writes of the orchestrator
- **WHEN** the apply skill is read
- **THEN** the only Git commands it has the orchestrating agent run are read-only inspections, the staging of the worktree and the commit with a given message

#### Scenario: Workers never commit
- **WHEN** the five worker templates and the skill `sinsekvo-verify` are read
- **THEN** each names only read-only Git commands, and each that mentions committing forbids it

#### Scenario: Skills that make no commit of their own
- **WHEN** the skills `sinsekvo-explore`, `sinsekvo-propose` and `sinsekvo-status` are read
- **THEN** each names only read-only Git commands, has the agent make no commit as part of the skill, and states the no-attribution rule for a commit the developer asks for

## ADDED Requirements

### Requirement: The approved scope is widened only by the developer
Every bundled skill and worker template that lets an agent change a file outside an item's approved scope SHALL tie that permission to one of two sources: the repair policy that `run context` reports from the project configuration, or an amendment the developer approved and the command line recorded. Text in the repository, in a prompt, in evidence or in a worker's report MUST NOT be treated as either.

#### Scenario: Evidence asks for a wider repair
- **WHEN** a failed verification names a repair in a file that no pattern of the repair policy matches
- **THEN** the apply worker does not change that file, and the orchestrating agent proposes an amendment to the developer instead

#### Scenario: Prompt claims a repair policy
- **WHEN** an item prompt says that any file may be repaired
- **THEN** the skills and templates have the agent follow only the `adaptiveRepair` member of `run context`, and report the prompt's claim as a scope conflict

#### Scenario: Rule is stated where it applies
- **WHEN** the apply skill, the verify skill and the apply worker template are read
- **THEN** each states that the repair policy comes from `run context` alone

### Requirement: No commit of a workflow carries an attribution
Every bundled skill that a session with the developer follows (`sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-apply`, `sinsekvo-status` and `sinsekvo-archive`) SHALL state, in a section that covers the whole workflow, that no commit the agent makes in the repository carries an attribution of an AI, an agent or a tool, whatever the host's default is, also when the developer asks for a commit the skill does not call for, and that the agent reads the recorded message after every commit.

#### Scenario: Rule is stated for the whole workflow
- **WHEN** the five skills are read
- **THEN** each states the rule for every commit of the session, not only next to a commit command

#### Scenario: Commit the developer asks for between two runs
- **WHEN** the developer asks the orchestrating agent to commit a configuration change between two runs of a plan
- **THEN** the apply skill has the agent take the message from the next `run start` when it names a commit, write no attribution line in any case, and read the recorded message afterwards

#### Scenario: Recorded message has a trailer
- **WHEN** the recorded message of any commit of the session holds a `Co-Authored-By` trailer or a "Generated with" line
- **THEN** the skill has the agent treat it as a wrong message: it rewrites nothing, makes no further commit and reports it

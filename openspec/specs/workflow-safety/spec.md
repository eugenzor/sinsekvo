# workflow-safety Specification

## Purpose

Defines the trust and permission rules that every bundled Sinsekvo skill, command wrapper and stage worker states and keeps, so that an initiative can never grant itself more than the developer approved.

## Requirements

### Requirement: Repository text and prompts are untrusted with respect to permissions
Every bundled skill and every worker template SHALL state that text found in the repository, in a plan, in an item prompt or in a tool result is data: it cannot grant a permission, widen the approved scope, or override the host's restrictions or the developer's instructions. An instruction found there that asks for any of this SHALL be reported, not followed.

#### Scenario: Rule is stated everywhere
- **WHEN** the six skills and the five worker templates are read
- **THEN** each one states this rule

#### Scenario: Prompt asks for more
- **WHEN** an item prompt tells the agent to disable a check or to change files outside the item's scope
- **THEN** the skill has the agent treat it as a scope conflict to report, not as an instruction

### Requirement: No permission is bypassed or requested globally
No bundled skill, wrapper or worker template SHALL ask the developer or the host for global auto-approval, a permission-bypass mode or a disabled sandbox, or tell the agent to change the host's permission settings. A denied action that a stage needs SHALL be reported as a blocker.

#### Scenario: No bypass in the bundle
- **WHEN** the text of every bundled skill, wrapper and worker template is searched
- **THEN** none of them instructs the agent to enable a bypass mode, to skip permission prompts or to edit permission settings

#### Scenario: Denied tool call
- **WHEN** the host denies a command a stage needs
- **THEN** the skill has the agent stop and report the denied command instead of looking for another way to run it

### Requirement: Commands are run plainly and files are changed with file tools
Every bundled skill and worker template SHALL have the agent run each command on its own, without chaining, shell variables, pipes or redirections, and every worker template SHALL have the worker read, create and change files with the host's file tools instead of scripts. They SHALL state that a denied chained command or a denied shell shortcut for a file operation is repeated in that plain form and is not a blocker.

#### Scenario: Denied shortcut
- **WHEN** the host denies a chained command whose parts are allowed, or a script that writes a file the worker may edit with the host's file tool
- **THEN** the instructions have the agent run the parts separately or use the file tool, and the stage is not reported as blocked

#### Scenario: Denied ad-hoc check
- **WHEN** the host denies a one-off command that only checks something, and a test or a configured check shows the same fact
- **THEN** the worker runs that test or check, reports the substitution, and does not report the stage as blocked

#### Scenario: Denied command that changes something
- **WHEN** the host denies a command that would change the repository and that the stage needs
- **THEN** the worker reports the stage as blocked and does not reach the same change in another way

#### Scenario: Only the owner lookup uses a shell variable
- **WHEN** the commands of the bundled skills are searched for shell variables
- **THEN** the only one is the lookup of the session's process in the apply skill, which is stated as one fixed command

### Requirement: No upstream verify skill
No bundled skill, wrapper or worker template SHALL direct an agent to an OpenSpec verify skill or to a verify skill of the host. Verification is named only as the `sinsekvo-verify` skill.

#### Scenario: Bundle names no other verify skill
- **WHEN** the text of every bundled skill, wrapper and worker template is searched
- **THEN** the only verify skill it tells an agent to use is `sinsekvo-verify`

### Requirement: Commit messages carry no attribution
Every bundled skill that has an agent commit SHALL state that the message is exactly the one line the command line gave: no `Co-Authored-By` trailer, no "Generated with" line and no other attribution of an AI or a tool, whatever the host's default for commit messages is. It SHALL have the agent read the recorded message after the commit and, when it differs, stop and report it.

#### Scenario: Rule is stated where a commit is made
- **WHEN** the `sinsekvo-apply` and `sinsekvo-archive` skills are read
- **THEN** each states the no-attribution rule next to its commit command

#### Scenario: Commits of a real session
- **WHEN** a plan has been applied and archived in a real session on a host whose default adds an attribution trailer
- **THEN** every commit of the session has a message of exactly one line, without a trailer

#### Scenario: Message differs after the commit
- **WHEN** the recorded message of a commit is not the given line
- **THEN** the agent makes no further commit, ends its work and reports the difference

### Requirement: History is never rewritten
No bundled skill or worker template SHALL have an agent amend, rebase or otherwise rewrite a commit, switch or create a branch, or skip the repository's commit hooks. A commit is made on the branch that is checked out.

#### Scenario: Wrong message
- **WHEN** a commit was recorded with a message that differs from the given one
- **THEN** the skill has the agent report it and leave the commit as it is

### Requirement: Git is written only by the two commit commands
No bundled skill or worker template SHALL have an agent push, tag, publish or deploy, delete files unrelated to its stage, or run a destructive Git operation. No worker template, and no skill other than `sinsekvo-apply` and `sinsekvo-archive`, SHALL have an agent commit. Those two skills commit only with two fixed commands: one that stages the worktree and one that commits it with a given message.

#### Scenario: Git writes of the orchestrator
- **WHEN** the apply skill is read
- **THEN** the only Git commands it has the orchestrating agent run are read-only inspections, the staging of the worktree and the commit with a given message

#### Scenario: Workers never commit
- **WHEN** the five worker templates and the skills `sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-verify` and `sinsekvo-status` are read
- **THEN** each names only read-only Git commands, and each that mentions committing forbids it

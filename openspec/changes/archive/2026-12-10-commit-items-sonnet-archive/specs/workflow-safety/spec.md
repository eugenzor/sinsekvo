# Spec Delta

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: Nothing is pushed, published or destroyed
**Reason**: It forbade every commit and required Git to stay read-only for the orchestrating agent, which automatic commits end. Its other prohibitions continue unchanged in "Git is written only by the two commit commands".
**Migration**: None for users. Rules and tests that cited this requirement cite "Git is written only by the two commit commands".

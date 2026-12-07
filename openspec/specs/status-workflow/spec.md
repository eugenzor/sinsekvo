# status-workflow Specification

## Purpose

Defines how the bundled `sinsekvo-status` skill explains where a plan stands from the output of the command line, without changing any file or starting any work.

## Requirements

### Requirement: Status is explained from the command line's report
The `sinsekvo-status` skill SHALL have the agent run `sinsekvo status <plan-id> --json` and explain its result: the plan revision and the approved revision, the completed items, the current stage, blockers, the archived OpenSpec changes and the next action. Without a plan ID it SHALL have the agent run `sinsekvo list` and ask which plan is meant only when more than one exists.

#### Scenario: Interrupted plan
- **WHEN** status is invoked for a plan whose run was interrupted after its first item
- **THEN** the explanation names the completed item, the stage the second item stopped in and the next action the command line reports

#### Scenario: Finished plan
- **WHEN** status is invoked for a completed plan
- **THEN** the explanation states that the plan is completed, when, and that it can be archived

### Requirement: Persisted state and drift are distinguished
The skill SHALL have the agent present what the records state separately from the drift the command line found in the repository, and SHALL have it name each drift finding with its code.

#### Scenario: Drift is reported as drift
- **WHEN** the status report lists a drift finding
- **THEN** the explanation presents it as a difference between the records and the repository, not as progress

### Requirement: Status never changes anything
The skill MUST NOT have the agent start, recover, reconcile with repairs, approve or archive anything, or edit a plan, a checkbox or runtime state. It runs only read-only commands.

#### Scenario: Repository after status
- **WHEN** status has been explained in a real session
- **THEN** no file of the repository changed and no repository lock was taken

# stage-workers Specification

## Purpose

Defines the instructions of the five stage subagents that the apply workflow delegates to: the installed skill each one follows, what it may change, how it acts without a developer in the loop, and the report it returns to the orchestrating agent.

## Requirements

### Requirement: Each worker follows the installed skill of its stage
Each worker's instructions SHALL name the one skill of its stage: `openspec-explore`, `openspec-propose`, `openspec-apply-change` and `openspec-archive-change` for the four OpenSpec stages and `sinsekvo-verify` for verification. They SHALL have the worker load that skill through the host's skill mechanism or, where that is unavailable, read the installed skill file and follow it. When the skill cannot be found, the worker SHALL do none of the stage's work and report the stage as blocked.

#### Scenario: Skill of each stage
- **WHEN** the five templates are read
- **THEN** each names exactly the skill of its stage and no other workflow skill, except that the propose template also names `openspec-update-change` for an existing change

#### Scenario: Skill is loaded in a real session
- **WHEN** a worker runs a stage in a real session
- **THEN** it loads the skill of its stage before it works on the change

#### Scenario: Skill missing
- **WHEN** the skill of a worker's stage is not installed
- **THEN** the worker reports `blocked` with that reason and changes nothing

### Requirement: Workers stay within their stage
The instructions SHALL bound each worker: explore changes nothing and creates no change; propose writes only the planning artifacts of the change with the exact assigned ID; apply edits source and tests only within the scope of that change, and outside it only the files of an adaptive repair that the delegation's repair policy allows, and marks its tasks; verify changes nothing but its evidence file; archive performs only the archive of that change and the merge of its delta specifications.

#### Scenario: Exact change ID
- **WHEN** the propose worker creates a change in a real session
- **THEN** the change has exactly the change ID of the plan item, and no other change is created

#### Scenario: Existing owned change
- **WHEN** the assigned change already exists when the propose or apply worker starts
- **THEN** the worker continues that change and creates no replacement

#### Scenario: Archive merges the delta and nothing else
- **WHEN** the archive worker has finished in a real session
- **THEN** the change is in `openspec/changes/archive/`, its delta requirements are in the base specifications, and the source files are unchanged

#### Scenario: File outside the item and outside the policy
- **WHEN** the apply worker finds that a failure can only be repaired in a file that belongs to neither the change nor the repair policy
- **THEN** it leaves that file unchanged and reports `blocked` with the file and the repair it would need

### Requirement: Archive never skips validation or specifications
The archive worker's instructions SHALL require the delta specifications to be merged into the base specifications before the change is moved, each added or modified requirement exactly as the delta states it, and MUST forbid `--skip-specs`, `--no-validate`, bulk archiving and archiving any other change.

#### Scenario: Forbidden flags
- **WHEN** the archive template is read
- **THEN** it forbids `--skip-specs`, `--no-validate` and bulk archive, and requires the specification merge

#### Scenario: Merged specifications are confirmed
- **WHEN** an archive stage is closed in a real session
- **THEN** the command line confirms that the base specifications reflect the archived delta

### Requirement: Only material conflicts stop an item
The explore worker's instructions SHALL call a scope conflict only what keeps the item from being delivered as approved in ordinary use and what no recorded assumption can settle. An edge case that the prompt and the criteria do not address SHALL be settled with the most conservative assumption and reported as a minor finding, and the propose worker's instructions SHALL have it read the exploration evidence the delegation names and state such assumptions in the change.

#### Scenario: Edge case nobody decided
- **WHEN** exploration finds that the criteria do not say what happens for a contrived input
- **THEN** the worker reports a minor finding with its assumption and no scope conflict, and the item continues

#### Scenario: Material conflict
- **WHEN** exploration finds that the prompt needs work that it excludes, or contradicts an approved decision
- **THEN** the worker reports a scope conflict and the item stops

### Requirement: Task checks are tests or configured checks
The propose worker's instructions SHALL have a task that needs a check name a test or one of the project's configured checks instead of an ad-hoc command. The apply worker's instructions SHALL have it run a permitted test or configured check in place of a prescribed command that the host denies, mark the task and report the substitution, and leave the task unmarked only when nothing permitted can show the same thing.

#### Scenario: Task with a check
- **WHEN** the propose template is read
- **THEN** it asks for tests or configured checks in tasks and says that the implementation runs under the developer's permission rules

#### Scenario: Prescribed command is denied
- **WHEN** a task prescribes a one-off command, the host denies it, and a passing test shows the same thing
- **THEN** the apply worker marks the task and reports the substitution as a minor finding

### Requirement: Workers act without a developer in the loop
The instructions SHALL state that the delegation is the request that authorizes the stage's work, so the worker does not ask for confirmation of what the delegation already states, and that a question an upstream skill would put to the user about anything else is not answered by guessing: the worker stops and returns it to the orchestrating agent as a blocker or an open question.

#### Scenario: Upstream confirmation
- **WHEN** an upstream skill asks whether to create the named change or to synchronize its specifications before archiving
- **THEN** the worker proceeds as the delegation states, without waiting

#### Scenario: Material ambiguity
- **WHEN** a stage needs a decision that would change the approved scope
- **THEN** the worker stops and reports the question instead of deciding it

### Requirement: Workers report in a fixed form
Each worker SHALL end with a report that states the outcome (`passed`, `failed` or `blocked`), a summary, its findings with severity and file references, the files it changed, the commands it ran with their exit codes, and the model identifier its host context states or `unknown`. The explore worker additionally reports scope conflicts and references; the verify worker reports the path of its evidence file; the apply worker reports its adaptive repairs, each with its file and reason, or `none`.

#### Scenario: Report fields are named
- **WHEN** a template is read
- **THEN** it names these report fields and tells the worker to write `unknown` when its host does not state its model or effort

#### Scenario: Model is reported in a real session
- **WHEN** a worker returns in a real session
- **THEN** its report states a model identifier that the orchestrating agent can pass on as observed

#### Scenario: Apply report with a repair
- **WHEN** the apply worker repaired a test stub of an earlier item
- **THEN** its report lists that file under the adaptive repairs with the failure it repairs, and also among the files changed

### Requirement: Templates stay host-neutral and free of routing
A template SHALL hold a description and instructions only: no model, no effort and no host-specific tool name is required to follow it, so that the same template renders for every adapter.

#### Scenario: Rendered for both hosts
- **WHEN** the templates are rendered for Claude Code and for Codex
- **THEN** both definitions carry the same instructions, and the model and effort come only from the configuration

### Requirement: The propose worker may follow the update workflow
The propose worker's instructions SHALL additionally name `openspec-update-change` and have the worker follow it, in place of `openspec-propose`, for a change that already exists when that skill is installed. When it is not installed, the worker continues the change with `openspec-propose`.

#### Scenario: Update skill installed
- **WHEN** the propose worker is given an existing change and `openspec-update-change` is installed
- **THEN** it follows that skill to revise the change

#### Scenario: Update skill missing
- **WHEN** the propose worker is given an existing change and `openspec-update-change` is not installed
- **THEN** it continues the change with `openspec-propose` and does not report the stage as blocked

### Requirement: The apply worker repairs outside failures only within the policy
The apply worker's instructions SHALL allow it to repair a failing check or a finding with the origin `outside` in a file outside its change only when the file matches a pattern of `adaptiveRepair.paths` and `adaptiveRepair.remaining` is at least 1. They SHALL have it add a task for the repair to the change's tasks, rerun the failing check several times and then all configured checks, and MUST forbid removing, skipping or weakening what a test asserts.

#### Scenario: Flaky stub of an earlier item
- **WHEN** the delegation names a failed verification with a finding of origin `outside` for a test stub that the patterns allow
- **THEN** the worker repairs the stub, adds and marks a task for it in its own change, reruns the test several times and the configured checks, and reports the repair

#### Scenario: Failing check met during implementation
- **WHEN** a configured check fails during Apply on a test that the change did not cause to fail and whose file the patterns allow
- **THEN** the worker may repair it under the same rules and reports it as an adaptive repair

#### Scenario: Policy turned off or used up
- **WHEN** `adaptiveRepair.paths` is empty or `remaining` is 0
- **THEN** the worker changes no file outside its change and reports `blocked` with the repair it would need

#### Scenario: Test would have to be weakened
- **WHEN** the only way to make the failing test pass is to change what it asserts
- **THEN** the worker does not change the test and reports `blocked`

### Requirement: The propose worker brings an amended change in line
When the delegation's context holds `amended` as `true`, the propose worker's instructions SHALL have it revise the artifacts of the existing change so that they match the item's current prompt and criteria, add tasks for every piece of work that is not implemented yet, and leave completed tasks marked unless their work has to be redone. It creates no second change.

#### Scenario: Prompt extended by one repair
- **WHEN** the prompt of an item whose change has 25 completed tasks gained a sentence about repairing a test stub
- **THEN** the worker adds the tasks for that repair to the same change, keeps the 25 tasks marked, and strict validation reports the change valid

#### Scenario: Nothing to add
- **WHEN** the artifacts already cover the amended prompt
- **THEN** the worker changes nothing, says so in its report, and reports `passed`

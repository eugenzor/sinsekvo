# stage-workers Specification

## Purpose

Defines the instructions of the five stage subagents that the apply workflow delegates to: the installed skill each one follows, what it may change, how it acts without a developer in the loop, and the report it returns to the orchestrating agent.

## Requirements

### Requirement: Each worker follows the installed skill of its stage
Each worker's instructions SHALL name the one skill of its stage: `openspec-explore`, `openspec-propose`, `openspec-apply-change` and `openspec-archive-change` for the four OpenSpec stages and `sinsekvo-verify` for verification. They SHALL have the worker load that skill through the host's skill mechanism or, where that is unavailable, read the installed skill file and follow it. When the skill cannot be found, the worker SHALL do none of the stage's work and report the stage as blocked.

#### Scenario: Skill of each stage
- **WHEN** the five templates are read
- **THEN** each names exactly the skill of its stage and no other workflow skill

#### Scenario: Skill is loaded in a real session
- **WHEN** a worker runs a stage in a real session
- **THEN** it loads the skill of its stage before it works on the change

#### Scenario: Skill missing
- **WHEN** the skill of a worker's stage is not installed
- **THEN** the worker reports `blocked` with that reason and changes nothing

### Requirement: Workers stay within their stage
The instructions SHALL bound each worker: explore changes nothing and creates no change; propose writes only the planning artifacts of the change with the exact assigned ID; apply edits source and tests only within the scope of that change and marks its tasks; verify changes nothing but its evidence file; archive performs only the archive of that change and the merge of its delta specifications.

#### Scenario: Exact change ID
- **WHEN** the propose worker creates a change in a real session
- **THEN** the change has exactly the change ID of the plan item, and no other change is created

#### Scenario: Existing owned change
- **WHEN** the assigned change already exists when the propose or apply worker starts
- **THEN** the worker continues that change and creates no replacement

#### Scenario: Archive merges the delta and nothing else
- **WHEN** the archive worker has finished in a real session
- **THEN** the change is in `openspec/changes/archive/`, its delta requirements are in the base specifications, and the source files are unchanged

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
Each worker SHALL end with a report that states the outcome (`passed`, `failed` or `blocked`), a summary, its findings with severity and file references, the files it changed, the commands it ran with their exit codes, and the model identifier its host context states or `unknown`. The explore worker additionally reports scope conflicts and references; the verify worker reports the path of its evidence file.

#### Scenario: Report fields are named
- **WHEN** a template is read
- **THEN** it names these report fields and tells the worker to write `unknown` when its host does not state its model or effort

#### Scenario: Model is reported in a real session
- **WHEN** a worker returns in a real session
- **THEN** its report states a model identifier that the orchestrating agent can pass on as observed

### Requirement: Templates stay host-neutral and free of routing
A template SHALL hold a description and instructions only: no model, no effort and no host-specific tool name is required to follow it, so that the same template renders for every adapter.

#### Scenario: Rendered for both hosts
- **WHEN** the templates are rendered for Claude Code and for Codex
- **THEN** both definitions carry the same instructions, and the model and effort come only from the configuration

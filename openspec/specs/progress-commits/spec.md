# progress-commits Specification

## Purpose

Defines when the progress of a plan is committed to Git and with which message: the setting that controls it, the rule for plans that started on uncommitted work, the message forms, and the members by which the command line announces a commit that the agent then makes.

## Requirements

### Requirement: Automatic commits are a project setting
The configuration SHALL have the boolean setting `execution.auto_commit`, `true` in the bundled defaults. A plan is committed only while the setting is `true` and the baseline recorded at the plan's first start is clean. A plan whose baseline holds uncommitted changes of the developer is never committed, whatever the setting says.

#### Scenario: Default
- **WHEN** a plan starts in a clean worktree with the default configuration
- **THEN** `run start --json` reports `autoCommit` as `true`

#### Scenario: Setting turned off
- **WHEN** `execution.auto_commit` is `false`
- **THEN** `run start --json` reports `autoCommit` as `false`, and no answer of `run transition` or `archive` names a commit

#### Scenario: Approved dirty baseline
- **WHEN** a plan was first started with `--approve-baseline` on a worktree with uncommitted changes
- **THEN** `autoCommit` is `false` for this and every later run of the plan, and no answer names a commit

#### Scenario: No run
- **WHEN** `run start` answers for a completed or archived plan, without a run
- **THEN** `autoCommit` is `null`

### Requirement: A completing transition names the commit
`run transition --json` SHALL report the member `commit`. It is an object with the member `message` when the plan is committed and the transition completed an item or the plan; otherwise it is `null`.

#### Scenario: Item completed
- **WHEN** the archive stage of item `001` is closed as passed and the item is recorded as completed
- **THEN** `commit.message` holds the message for that item

#### Scenario: Final verification accepted
- **WHEN** the final verification is closed as passed and the plan is recorded as completed, or as archived under `execution.archive_plan_automatically`
- **THEN** `commit.message` holds the message for the final result

#### Scenario: Any other transition
- **WHEN** a transition opens an attempt, fails, blocks, is refused, or passes a stage that does not complete its target
- **THEN** `commit` is `null`

### Requirement: The plan archive names the commit
`sinsekvo archive --json` SHALL report the member `commit`: an object with the member `message` when the command moved the plan directory and the plan is committed, otherwise `null`.

#### Scenario: Plan moved
- **WHEN** `sinsekvo archive demo --json` moves a completed plan that is committed
- **THEN** `commit.message` is `Archive plan demo`

#### Scenario: Already archived
- **WHEN** the plan was archived before and the command changes nothing
- **THEN** `commit` is `null`

### Requirement: Commit messages are one safe line
A commit message SHALL be a single line. For an item it is the item's title followed by the change ID in parentheses; for the final result it is `Final report (<plan-id>)`; for the plan archive it is `Archive plan <plan-id>`. The title keeps only letters, digits, spaces and the characters `-`, `_`, `.`, `,`, `:`, `/`, `(`, `)` and `+`, so that the message can be typed into a quoted command argument without a character the shell interprets.

#### Scenario: Plain title
- **WHEN** item `001` has the title `CSV writer` and the change ID `sv-csv-export-001-csv-writer`
- **THEN** the message is `CSV writer (sv-csv-export-001-csv-writer)`

#### Scenario: Title with shell characters
- **WHEN** the title is ``Add `--json` to "list" & $HOME``
- **THEN** every character outside the allowed set becomes a space, runs of spaces become one, and the message is `Add --json to list HOME (<change-id>)`

#### Scenario: Title in another script
- **WHEN** the title consists of Cyrillic letters and digits
- **THEN** the message keeps them unchanged

#### Scenario: Long title
- **WHEN** the reduced title is longer than 60 characters
- **THEN** it is cut to 60 characters without trailing space, and the change ID is never cut

#### Scenario: Nothing left of the title
- **WHEN** the title holds no allowed character
- **THEN** the message is the change ID alone

### Requirement: The command line writes nothing to Git
The command line SHALL only announce a commit. It MUST NOT stage, commit or otherwise change the Git repository, and it records nothing about a commit in the plan's state or events.

#### Scenario: Plan applied with commits
- **WHEN** a plan is applied to completion with automatic commits
- **THEN** every Git command the command line ran is `rev-parse`, `status` or `ls-files`

#### Scenario: Commit not made
- **WHEN** the agent does not make an announced commit
- **THEN** the plan's state, its events and its later stages are what they would be otherwise

### Requirement: Run start names the commit of Sinsekvo's own files
`run start --json` SHALL report the member `commit`. It is an object with the member `message` when a run was started, the plan is committed, the worktree has uncommitted changes, and every one of them is a file of Sinsekvo's own: `sinsekvo/config.yaml`, `sinsekvo/.installation.json`, a file under the plan's directory, or a managed asset that the manifest records. Otherwise it is `null`. A file that Git does not track yet counts as an uncommitted change.

#### Scenario: Attempt limit raised between runs
- **WHEN** `execution.max_attempts_per_stage` was changed in `sinsekvo/config.yaml`, nothing else is uncommitted, and `run start` is invoked with the provenance acknowledgement
- **THEN** `commit.message` is `Update Sinsekvo configuration`

#### Scenario: Plan revised between runs
- **WHEN** only files of the plan's directory are uncommitted
- **THEN** `commit.message` is `Plan <plan-id> revision <n>` with the approved revision

#### Scenario: Configuration and plan together
- **WHEN** `sinsekvo/config.yaml` and the plan's `plan.md` are both uncommitted and nothing else is
- **THEN** `commit.message` is `Update Sinsekvo configuration`

#### Scenario: Item work in progress
- **WHEN** a source file of an unfinished item is uncommitted beside `sinsekvo/config.yaml`
- **THEN** `commit` is `null`, and the files are committed with the item when it completes

#### Scenario: Nothing uncommitted
- **WHEN** the worktree has no uncommitted change
- **THEN** `commit` is `null`

#### Scenario: Plan that is not committed
- **WHEN** `execution.auto_commit` is `false`, or the plan's baseline holds uncommitted changes of the developer
- **THEN** `commit` is `null`

#### Scenario: No run
- **WHEN** `run start` answers for a completed or archived plan, without a run
- **THEN** `commit` is `null`

#### Scenario: Git stays read-only
- **WHEN** `run start` decides whether to name a commit
- **THEN** the only Git commands it ran are `rev-parse`, `status` and `ls-files`

#### Scenario: First start of a plan that was never committed
- **WHEN** the plan's directory holds `plan.md` and `proposal.md` that Git does not track, nothing else is uncommitted, and the first `run start` of the plan is invoked after the approval of revision 1
- **THEN** `commit.message` is `Plan <plan-id> revision 1`, and after that commit the worktree has no uncommitted change

#### Scenario: Amended plan beside the work of the blocked item
- **WHEN** the plan was amended and approved while the OpenSpec change and the source files of the blocked item are uncommitted
- **THEN** `commit` is `null`, and the commit of that item holds the amended `plan.md`

#### Scenario: Configuration uncommitted at the first start
- **WHEN** `sinsekvo/config.yaml` is uncommitted at the first `run start` of a plan and no baseline is approved
- **THEN** the start is refused with `worktree.dirty`, as before, and no run and no commit exist

### Requirement: Messages for Sinsekvo's own files
The message that `run start` names SHALL be one of two fixed lines: `Plan <plan-id> revision <n>`, with the approved revision, when every uncommitted file lies under the plan's directory, and `Update Sinsekvo configuration` in every other case. Both hold only characters that are safe inside a quoted command argument.

#### Scenario: Revised plan
- **WHEN** only `sinsekvo/plans/scholar-radar/plan.md` is uncommitted and revision 6 is approved
- **THEN** the message is `Plan scholar-radar revision 6`

#### Scenario: Regenerated definitions
- **WHEN** `sinsekvo update` rewrote a managed worker definition and `sinsekvo/.installation.json`, and nothing else is uncommitted
- **THEN** the message is `Update Sinsekvo configuration`

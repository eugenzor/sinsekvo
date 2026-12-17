# Spec Delta

## ADDED Requirements

### Requirement: Run start names the commit of Sinsekvo's own files
`run start --json` SHALL report the member `commit`. It is an object with the member `message` when a run was started, the plan is committed, the worktree has uncommitted changes, and every one of them is a file of Sinsekvo's own: `sinsekvo/config.yaml`, `sinsekvo/.installation.json`, a file under the plan's directory, or a managed asset that the manifest records. Otherwise it is `null`.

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

### Requirement: Messages for Sinsekvo's own files
The message that `run start` names SHALL be one of two fixed lines: `Plan <plan-id> revision <n>`, with the approved revision, when every uncommitted file lies under the plan's directory, and `Update Sinsekvo configuration` in every other case. Both hold only characters that are safe inside a quoted command argument.

#### Scenario: Revised plan
- **WHEN** only `sinsekvo/plans/scholar-radar/plan.md` is uncommitted and revision 6 is approved
- **THEN** the message is `Plan scholar-radar revision 6`

#### Scenario: Regenerated definitions
- **WHEN** `sinsekvo update` rewrote a managed worker definition and `sinsekvo/.installation.json`, and nothing else is uncommitted
- **THEN** the message is `Update Sinsekvo configuration`

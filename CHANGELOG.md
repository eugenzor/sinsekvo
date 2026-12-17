# Changelog

All notable changes to Sinsekvo are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - Unreleased

Adaptive repair, amendments, commits of Sinsekvo's own files, and the stages table with
token usage. It has not been published.

### Changed

- **Attempt budget per round.** The Apply budget of an item counts the attempts since its last
  return from a failed verification; the Verify budget still counts across rounds. A blocked
  item continues at the next `run start` when `execution.max_attempts_per_stage` was raised, and
  a refusal with `run.blocked` names its remedies. `run transition --stage verify --outcome
  started` refuses with `verify.tasks_open` and sends an item with open tasks back to Apply.
- **Adaptive repair.** A failure an item did not cause, such as a flaky test of an earlier item,
  is repaired by the apply worker when a pattern of `execution.adaptive_repair.paths` matches the
  file (default `tests/**`, `test/**`, `**/__tests__/**`, `**/*.test.*` and `**/*.spec.*`; never
  a file under `sinsekvo/` or the OpenSpec root), at most `execution.adaptive_repair.max_per_plan`
  times per plan (default 5). The verifier classifies failing checks by origin and reviews every
  repair, `status` lists the repairs, and the final report names them. `paths: []` turns adaptive
  repair off. A repair outside the policy blocks the item with `repair.outside_policy`, one over
  the limit with `repair.limit_reached` (DEV-33).
- **Amendment.** When a stage stops on a remedy outside the item's scope, the apply skill proposes
  the exact text to add to the item's prompt and writes it only after the developer approved it.
  `plan approve --note` records the reason; a started item whose definition changed returns to
  its Propose stage, where the propose worker brings its change in line (with
  `openspec-update-change` when it is installed), and keeps its attempts. `run context` holds
  `amended` as `true` from that approval until a Propose attempt of the item passes, also across
  later approvals that change other items.
- **Commits of Sinsekvo's own files.** `run start --json` names a `commit` (`Plan <plan-id>
  revision <n>` or `Update Sinsekvo configuration`) when the only uncommitted files of a committed
  plan are the plan's directory, the configuration or the managed assets: at the first start of a
  plan whose directory was never committed, and after a pause between items. An amended plan or a
  raised limit beside the uncommitted work of a blocked item is committed with that item. Every
  developer-facing skill states that no commit of the session carries an attribution, also one
  the developer asks for, and reads the recorded message after every commit.
- **Stages table.** When an item completes, `plan.md` gains a `#### Stages` section below the
  item, written with its checkbox in one replacement: a table of the item's stages with the
  number of attempts, models, effort, tokens, price, start and duration (DEV-34). The approval
  digest is version 2, which leaves these sections out; a plan approved under version 1 keeps
  its digest and completes its items with the checkbox alone. A section that differs from the
  records is reported as `plan.stages_mismatch` and restored by `run recover` and `run start`.
  `plan validate` reports a `Stages` section of an item whose box is unchecked as
  `plan.item.stages_unchecked`.
  `status --json` holds the same figures under `stages` of every item and of `final`, and the
  text form of `status` shows the stages of the work in progress.
- **Token usage.** `run transition --worker-id <id>`, repeatable, names the workers of the
  closing attempt; on Claude Code the command line reads their transcripts once and records
  `usage` on the attempt (tokens per model and the number of model calls). The new configuration
  key `pricing` maps a model to its USD prices per million input, output, cache-write and
  cache-read tokens; the attempt stores the cost computed at that moment. `pricing` is not part
  of the configuration digest. A usage that cannot be read is recorded as unknown with a notice
  on stderr and never blocks a transition. The apply skill passes the identifier the host
  returned for each delegation and never invents one.
- **Versions.** `state.json` is written as schema version 3 (`usage` of an attempt; version 2
  added `applyRoundStart`, the `adaptiveRepair` of an attempt, the `note` and `amendedItems` of
  an approval); versions 1 and 2 are still read. A version 3 state is not readable by 0.1.0.
  Evidence is schema version 2 (`origin` of a finding, `adaptiveRepairs` of implementation
  evidence); version 1 is still accepted. The plan approval digest is version 2;
  version 1 is still computed for the approvals that use it. The skills are at versions 2
  (`sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-verify`), 3 (`sinsekvo-archive`,
  `sinsekvo-status`, which explains `stages`) and 5 (`sinsekvo-apply`, which records an amended
  revision with `plan record` and passes `--worker-id`), the apply and propose worker templates
  at version 3.

### Upgrading a plan in progress

A plan started with 0.1.0 continues without conversion:

1. Install the new package and run `sinsekvo update` while no run is active.
2. Invoke Apply again. `run start` asks for `--acknowledge-provenance` because the installed skills
   changed; the skill shows the differences and starts again with the digest after you confirmed.
3. The first command that changes the state writes it as version 3, which 0.1.0 cannot
   read; read-only commands leave a version 1 or 2 state as it is. Completed items get no new
   attempt, earlier evidence keeps its version, and an open attempt is continued. Attempts closed
   before the upgrade have no recorded usage.
4. A plan approved before the upgrade keeps its version 1 digest and completes its items without
   a `Stages` section. Its next approval, after any edit, is recorded under version 2, and items
   completed from then on gain their section.

## [0.1.0] - 2026-12-10

The first version: the MVP of the Sinsekvo specification v0.5. It was not published.

### Added

- **Command line.** `sinsekvo init`, `update`, `doctor`, `status`, `list` and `archive`; the plan
  commands `plan validate`, `plan approve` and `plan record`; the run commands `run start`,
  `run next`, `run context`, `run transition`, `run heartbeat`, `run pause`, `run release`,
  `run reconcile` and `run recover`. Every command that reports something has `--json`, and the
  exit codes 0 to 6 are fixed.
- **Plan format.** `sinsekvo/plans/<plan-id>/plan.md`: a Markdown plan with an approval digest
  over its normative content, one completion line per item that only Sinsekvo ticks, and
  `metadata.json` with the exploration, proposal and completion records.
- **Execution engine.** Approval bound to the plan's digest, a repository lock with a run token,
  the stage sequence Explore, Propose, Apply, Verify, Archive for every item, an attempt budget,
  final verification with configured checks, evidence files validated against their schema,
  fingerprints that tie verification to the implementation, and an event log beside an atomically
  written state.
- **Recovery.** Interrupted runs are continued by invoking Apply again: `status`, `list` and
  `run reconcile` compare the records with the repository without writing, and `run recover`
  repairs what the evidence proves, rebuilds a lost state from its evidence and takes over locks
  from owners that are proven gone, or with `--take-over-lock` when the owner is ambiguous.
- **Installer and adapters.** `init` and `update` install the bundled skills, command wrappers
  and worker definitions for Claude Code, and the skills and agent definitions for Codex, from one
  index, record them in a manifest, never overwrite a file the user changed, and route each stage
  to a model and effort from `sinsekvo/config.yaml`. `doctor` reports the environment, the OpenSpec release, the installed
  assets and host settings that would override the routing.
- **Bundled skills.** `sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-apply`,
  `sinsekvo-verify`, `sinsekvo-status` and `sinsekvo-archive`, the five command wrappers
  `/sinsekvo:explore`, `/sinsekvo:propose`, `/sinsekvo:apply`, `/sinsekvo:status` and
  `/sinsekvo:archive`, and the five worker templates. The apply and archive skills commit each
  completed item, the accepted final result and the archived plan with a one-line message from the
  command line and without attribution (`execution.auto_commit`, on by default).
- **Schemas.** JSON Schema documents for every file Sinsekvo persists, in
  `sinsekvo/resources/schemas/`.
- **Supported environment.** Python 3.12, 3.13 and 3.14 on Linux and macOS; OpenSpec 2.2.0 to
  below 3.0.0 (tested with 2.2.0 and 2.3.0); Claude Code as the supported agent host. Codex assets are
  installed but Codex is not supported yet.

[0.2.0]: https://github.com/eugenzor/sinsekvo/blob/main/CHANGELOG.md
[0.1.0]: https://github.com/eugenzor/sinsekvo/blob/main/CHANGELOG.md

# Changelog

All notable changes to Sinsekvo are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

The first release: the MVP of the Sinsekvo specification v0.5. It has not been published.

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

[0.1.0]: https://github.com/eugenzor/sinsekvo/blob/main/CHANGELOG.md

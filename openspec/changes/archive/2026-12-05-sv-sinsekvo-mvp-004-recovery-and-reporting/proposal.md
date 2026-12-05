# Proposal

## Why

Item 003 persists everything an interrupted execution leaves behind, but refuses to touch it: a run whose agent session died keeps its lock forever, a crash between two writes leaves an event, a checkmark or a completion record missing, and `run start` answers `run.interrupted`. Specification sections 6.3.1, 8.4, 9.3 and 9.4 require the opposite: invoking Apply again is the only continuation path, and it must reconcile what it finds before it selects work. Nothing can yet show progress either (`status`, `list`), and a finished initiative cannot be closed (`archive`). This change is item 004 of `plan.md` and delivers reconciliation, recovery, the two read-only views and the initiative archive.

## What Changes

- Add a reconciliation engine that takes one read-only snapshot of the plan, its approval, `state.json`, the event log, intent records, evidence, the checkboxes, `metadata.json`, the lock and the OpenSpec tree, and classifies every difference by the tables of sections 9.4 and 6.3.1. Every finding has a stable code and one required action: `repair`, `confirm`, `review` or `resolve`. An archive counts for an item only when the expected change, the archived artifacts and the required spec updates are verified; a directory with a matching name alone never does.
- Add `sinsekvo run reconcile <plan-id> [--json]`: read-only, takes no lock, reports the findings and the action each requires.
- Add `sinsekvo run recover <plan-id> [--run-id <id> --run-token <token>] [--take-over-lock <lock-id>] [--json]`: applies the safe repairs under the lock. It regenerates a missing event from the state, ends an interrupted run, finishes the bookkeeping of an archive that happened before its checkpoint, ticks a missing checkmark and restores a removed one, returns a stale verification to Verify, writes a missing completion record, finishes an interrupted initiative archive, and rebuilds a missing `state.json` from evidence. It blocks on a checkmark without evidence, on active and archived copies of one change, on a missing expected change, on unknown or duplicate archive matches and on any other ambiguous evidence.
- Add abandoned-lock recovery per section 9.3. The lock records the process that created it and, for a run, an owner process named with the new `run start --owner-pid`. Ownership is classified as live, inactive or ambiguous from those processes and from the state, never from elapsed time. `run start` and `run recover` take over an inactive lock through an atomic ownership check; an ambiguous one needs the new `--take-over-lock <lock-id>`.
- **BREAKING** (for unreleased behavior): `run start` reconciles before it selects work. It ends an interrupted run and continues instead of failing with `run.interrupted`, applies the safe repairs, and exits with code 3 on findings that need a human. A changed routing configuration or managed asset manifest since the previous run needs the new `--acknowledge-provenance <digest>`; an acknowledged change closes an open attempt as `interrupted` and never rewrites earlier provenance. A completed or archived plan returns its terminal result before preflight. A held lock is reported as `lock.held` only when its owner is proven live; otherwise as `lock.ownership_ambiguous` or `lock.abandoned`.
- Every mutating command now regenerates a missing last event before it changes the state, and an intent record left by a crashed command is adopted when it describes exactly the operation being repeated.
- Add `sinsekvo status <plan-id> [--json]`: read-only; plan revision, approved revision, per-item status and stage, attempts, blockers, next action and archived OpenSpec references, with the persisted state separated from the drift found in the repository. The text form follows the example of section 13.2.
- Add `sinsekvo list [--json]` with every rule of section 10.1: discovery of non-archived plans, verified counts, discrepancy and unknown indicators, relative activity and `D/M/YYYY` completion dates in the local timezone, ordering, dynamic alignment without truncated IDs, an ASCII fallback, exploration drafts, `No plans found.` and the versioned JSON shape. It takes no lock and changes nothing.
- Add `sinsekvo archive <plan-id> [--json]`: under the lock, for a plan whose final acceptance is confirmed, moves the plan directory to `sinsekvo/archive/YYYY-MM-DD-<plan-id>/`, detects collisions, recovers an interrupted move, leaves OpenSpec archives untouched and marks the plan `archived` so that Apply never reopens it. `execution.archive_plan_automatically: true` archives the plan as part of final acceptance.
- Add crash-window tests that end the process before and after each upstream operation and between each pair of writes, and prove that the next `run start` continues without duplicate changes, archives or implementation.

Not part of this change: asset installation, `update` and staleness checks (item 005); the skills and the content of `report.md` (item 006).

## Capabilities

### New Capabilities

- `reconciliation`: the read-only comparison of a plan's records with the repository, the finding codes and actions, archive matching, and the `run reconcile` command.
- `run-recovery`: the `run recover` command, the safe repairs, evidence-backed reconstruction of a missing state, and continuation after a crash in any window.
- `plan-status`: the `status` command and its text and JSON forms.
- `plan-listing`: the `list` command and its text and JSON forms.
- `initiative-archive`: the `archive` command, the archived status, recovery of an interrupted move and the automatic archive policy.

### Modified Capabilities

- `repository-lock`: the lock records its creating and owner processes; ownership is classified as live, inactive or ambiguous; an inactive lock is taken over through an atomic ownership check and an ambiguous one only on explicit request; `run recover` and `archive` join the common lock protocol.
- `run-session`: `run start` reconciles before selecting work, ends and continues an interrupted run, requires acknowledgement of changed provenance, reports archived plans, and gains `--owner-pid`, `--take-over-lock` and `--acknowledge-provenance`.
- `execution-state`: the state gains the status `archived` and an archive record; a missing last event is regenerated before the next change; an identical intent record left by an interrupted command is adopted.
- `run-dispatch`: `run next` reports an archived plan as completed with its archive path.
- `stage-transitions`: an attempt closed as `interrupted` does not count against the attempt budget.
- `plan-approval`: an archived plan cannot be approved again.
- `package-distribution`: the example of an undelivered command changes, because `list` is now delivered.

## Impact

- **Code**: new packages `src/sinsekvo/reconcile/` (findings, observation, archive matching, engine, repairs, state reconstruction, the two commands) and `src/sinsekvo/reporting/` (status, listing, time and terminal formatting); new `execution/plan_archive.py` and `persistence/liveness.py`; changes in `persistence/lock.py`, `state.py`, `events.py` and `intents.py`, in `execution/session.py`, `provenance.py`, `completion.py`, `dispatch.py`, `policy.py`, `transitions.py` and `approval.py`, and in `cli.py` (five new commands, three new `run start` options).
- **Runtime records**: additive, schema versions unchanged because no release exists: lock `createdByPid` and `owner.pid`; state status `archived`, `archive`, run members `assetsDigest` and `acknowledgedProvenance`, attempt result `interrupted`, run end reason `interrupted`; transition types `run.interrupted`, `state.reconstructed` and `plan.archived`; intent operation `archive-plan`.
- **Tests**: unit tests for every new module; integration tests for each row of the two tables, for recovery, status, listing and archive; crash-window tests that run the real CLI in a process that exits at a named write; the simulated agent gains an owner process and interruption behaviors; existing tests that expect `run.interrupted` from `run start` or `lock.held` for an owner of unknown liveness change with the behavior.
- **Dependencies**: none added. Process liveness uses `os.kill(pid, 0)`; the ownership check uses `fcntl.flock` on the runtime directory.
- **External systems**: Sinsekvo still runs only read-only Git and OpenSpec commands. Reconciliation reads the OpenSpec tree from disk; the initiative archive renames one directory inside `sinsekvo/`.
- **Later items**: 005 writes the asset manifest whose digest is part of the provenance snapshot and must keep it byte-stable while assets are unchanged; 006 passes `--owner-pid` from the Apply skill and wraps `status`, `run recover` and `archive`.

# Proposal

## Why

Items 001 and 002 can validate a plan and compute its approval digest, but nothing can yet approve a plan, remember progress or decide what happens next. Specification sections 6.3, 7, 8.4 and 9 make the CLI the deterministic half of the Apply workflow: it records approval, owns the repository lock, persists every stage checkpoint, rejects invalid transitions and ticks an item's checkbox only after verified archival. The agent skills of item 006 and the recovery tooling of item 004 build on these records. This change is item 003 of `plan.md` and delivers that engine.

## What Changes

- Add the runtime store `sinsekvo/.runtime/<plan-id>/`: a versioned `state.json` replaced atomically with a monotonically increasing state revision and the persisted ID of its last transition; an append-only `events.jsonl` whose events carry an event ID, the state revision and the transition ID; an `evidence/` directory; and intent records written before every mutating upstream operation.
- Add the repository lock `sinsekvo/.runtime/repository.lock`: atomic acquisition, a run token that every mutating stage command presents, ownership and heartbeat metadata, and one lock protocol shared by every mutating command. A competing runner exits with code 5. A lock is never taken over because time has passed.
- Add `sinsekvo plan approve <plan-id> --digest <sha256>`: validates the plan, compares the digest (exit 6 on mismatch), records revision, digest, algorithm, digest version and time with an event, and keeps the approval history. Completed item definitions and the change IDs of started items are immutable. Any edit of approved content invalidates the approval, returns the plan to `proposed` and ends the active run.
- Add the `run` command group:
  - `run start <plan-id>`, start-or-continue: doctor preflight (exit 4), approval check (exit 6), the dirty-worktree rule with a new `--approve-baseline` flag, lock acquisition, a run ID and token, and a persisted snapshot of the routing and configuration digest. It never resets state, completed items, attempts or approval history.
  - `run next`: the one next eligible item and stage with worker, requested model and effort, or a terminal or blocked disposition; final verification after the last item.
  - `run context`: the exact prompt, canonical plan path, criteria, approved initiative context, prior outcomes, change identity, the configured checks as argument arrays and, for Verify, the current input fingerprint.
  - `run transition`: the edges and exit gates of sections 7.1 and 9.2. It requires the run token and the expected state revision, validates evidence against a schema inside the runtime directory, enforces the bounded failure policy of section 7.2, records provenance per attempt, and completes an item by persisting intent and evidence first and then ticking its checkbox under the lock.
  - `run heartbeat`, `run pause` and `run release`.
- Add final acceptance: a final verification stage addressed with `--final`, routed to the independent verification settings and `final_checks`; on success the plan becomes `completed`, `completedAt` is set and the completion record referencing the accepted digest and `report.md` is written to `metadata.json`.
- Add the verification evidence schema and the input fingerprint (source files, change artifacts relative to the change directory, base specification files), and confirmation of spec updates after archive by reading the archived delta specification against the base specifications.
- Extend the fake OpenSpec with `new change`, a spec-merging `archive` and the `skip_specs` declaration, and add a simulated-agent driver that plays the Apply skill through the real CLI.
- **BREAKING** (for unreleased behavior): `plan record` now needs an initialized repository, because it takes the repository lock; `plan validate` now states the change ownership recorded in the plan's runtime state; `doctor` gains two checks.

Not part of this change: `run reconcile`, `run recover`, abandoned-lock and crash-window recovery, `status`, `list` and plan archive (item 004); asset staleness and `update` (item 005); skills and the content of `report.md` (item 006).

## Capabilities

### New Capabilities

- `execution-state`: the runtime store of one plan: `state.json` with its revision and transition ID, the event log, the evidence directory and intent records.
- `repository-lock`: the repository-scoped exclusive lock, run tokens, heartbeats and the common lock protocol of every mutating command.
- `plan-approval`: the `plan approve` command, approval history, immutability of started and completed items, and invalidation back to `proposed`.
- `run-session`: `run start`, `run heartbeat`, `run pause` and `run release`: preflight, the dirty-worktree baseline, the routing snapshot and start-or-continue semantics.
- `run-dispatch`: `run next` and `run context`: deterministic selection of the next item and stage and the exact context handed to a stage worker.
- `stage-transitions`: the `run transition` command: permitted edges, stage exit gates, the failure policy, provenance and item completion with the checkbox tick.
- `verification-evidence`: the evidence file schema, its containment, and the fingerprint that decides whether verification is still fresh.
- `final-acceptance`: the final initiative verification stage and the completion record.

### Modified Capabilities

- `environment-diagnostics`: adds the Git work tree and execution policy checks and lets execution preflight treat the Git check as blocking.
- `plan-metadata`: `plan record` takes the repository lock and therefore requires an initialized repository.
- `plan-validation`: `plan validate` states the change ownership recorded in the plan's runtime state.
- `openspec-integration`: adds reading delta specifications and the `skip_specs` declaration, and confirming that the base specifications reflect an archived change.

## Impact

- **Code**: new packages `src/sinsekvo/persistence/` (runtime paths, state, events, intents, lock), `src/sinsekvo/execution/` (approval, session, dispatch, transitions, gates, completion, worktree, provenance) and `src/sinsekvo/verification/` (evidence schema, fingerprint); `src/sinsekvo/openspec/deltas.py`; `cli.py` gains `plan approve` and the `run` group and wraps `plan record` in the lock; `diagnostics/checks.py` gains two checks.
- **Tests**: unit tests for every new module; integration tests through `run_cli`; a simulated-agent driver in `tests/fixtures/`; contract tests that compare the extended fake with the real OpenSpec for change creation, archive and spec merge.
- **Dependencies**: none added. Git is used read-only (`status`, `ls-files`, `rev-parse`); `fcntl` from the standard library serializes state writes on Linux and macOS.
- **External systems**: the CLI reads OpenSpec through the item 001 adapter and never runs a mutating OpenSpec command or a mutating Git command. No network access.
- **Later items**: 004 reconciles the state, events, intents and checkpoints defined here and adds recovery; 005 adds asset staleness to preflight and the skill version to provenance; 006 drives this engine from the Apply skill and writes evidence in this schema.

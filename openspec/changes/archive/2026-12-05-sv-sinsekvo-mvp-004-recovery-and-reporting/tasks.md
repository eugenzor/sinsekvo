# Tasks

## 1. Runtime records and the event log

- [x] 1.1 Add the record members of design D17 to `persistence/state.py`, `events.py` and `intents.py` (status `archived` and `archive`, run members `assetsDigest` and `acknowledgedProvenance`, end reason and attempt result `interrupted`, the three transition types, operation `archive-plan`), set them where records are built (`approval.py`, `session.py`, test fixtures), and verify with unit tests for a round trip of each new member and for the "Archived plan" scenario of "Versioned state document", with the existing suite still passing
- [x] 1.2 Implement `last_event` (backward tail read) and `load_for_update` per design D4, and use it in every mutating path (`plan approve`, `run start`, `run transition`, `run pause`, `run release`); verify with unit tests for a long log, an empty log at revision 1, a log one revision behind, a log ahead, another transition ID and an unparseable last line, and with tests for every scenario of "Missing last event is regenerated" (AC-18), including byte-identical earlier lines and no write by `run next`
- [x] 1.3 Implement intent adoption per design D5 in `write_intent`; verify with unit tests that an identical record is adopted without changing the file, that a different `preOperation`, plan digest or attempt still fails with `intent.exists`, and that `runId` and `recordedAt` are not compared ("Interrupted intent record is adopted")

## 2. Lock ownership and takeover

- [x] 2.1 Add `persistence/liveness.py` and the lock members `createdByPid` and `owner.pid` per design D2, with `acquire` recording the command's own process for `command` locks and the given owner process for run locks; verify with unit tests for a living process, a reaped child and a process of another user (mocked `PermissionError`), and for the three scenarios of "Ownership and heartbeat metadata"
- [x] 2.2 Implement `classify_owner` per the table of design D2; verify with one unit test per row of the table and per scenario of "Ownership classification", including a week-old heartbeat that changes no verdict
- [x] 2.3 Implement `lock_guard`, run `release` and `heartbeat` inside it, and implement `take_over` and `acquire_or_take_over`; verify with tests for every scenario of "Atomic ownership check" (a multiprocess test with exactly one winner, a late `release` and a late `heartbeat` of the former owner leaving the new lock byte-identical, a lock replaced before the takeover) and of "Explicit takeover of an ambiguous lock"
- [x] 2.4 Report a classified conflict (`lock.held`, `lock.ownership_ambiguous`, `lock.abandoned`) from every locking command and update the existing lock, session and end-to-end tests per design D20 without weakening an assertion; verify with tests for every scenario of the modified "Repository-scoped exclusive lock" and "Common lock protocol for every mutating command"

## 3. Test fixtures for sessions and crashes

- [x] 3.1 Extend `tests/fixtures/agent.py` and `tests/fixtures/engine.py` per design D19 (owner process per session, `end_session`, `new_session`, behaviors `interrupt-before` and `interrupt-after`, workers that continue unfinished work, `start` passing an owner process); verify with a self-test that a session ended mid-stage leaves its lock and open attempt, and that the existing agent-driven tests still pass
- [x] 3.2 Add the crash launcher `tests/fixtures/crash.py` and a helper that runs a CLI command through it per design D19; verify with a self-test that killing `run transition` after its state write leaves `state.json` one revision ahead of `events.jsonl`, exit status 137 and the lock in place
- [x] 3.3 Add a repository snapshot helper that records content and `st_mtime_ns` of every file; verify with a self-test that it detects a rewritten file with identical content

## 4. Reconciliation engine

- [x] 4.1 Create `reconcile/findings.py` (the `Finding` model, the four actions, every code of design D7, `ALL_CODES`); verify with unit tests that the codes are unique and that a finding with an unlisted code cannot be built
- [x] 4.2 Implement `reconcile/observe.py` per design D6 (plan location, validation with the state's ownership, state or its error, traces, last event, classified lock, metadata, OpenSpec tree from disk, intent names, provenance snapshot); verify with tests that observing writes nothing, works without the OpenSpec executable, and reports an empty runtime directory as no trace
- [x] 4.3 Implement `reconcile/archives.py` per design D8, giving `archive_exit` its `active` parameter; verify with tests for every scenario of "Archive matching verifies the change, its artifacts and the spec updates" and that the existing Archive gate tests still pass
- [x] 4.4 Implement `reconcile/engine.py` per designs D6 and D7 (item classification in the stated order, plan-level findings, light and full depth, verified completion, derived status); verify with tests for every scenario of the `reconciliation` requirements from "Work in progress is not drift" to "Verified completion"
- [x] 4.5 Implement `run reconcile` in `reconcile/commands.py` and register it in `cli.py` per design D13; verify with `run_cli` tests for every scenario of "Run reconcile command" and "Read-only comparison of records and repository", using the snapshot helper during an active run

## 5. Recovery

- [x] 5.1 Extract the item completion, the stale-verification transition and the plan acceptance from `execution/transitions.py` into functions that a transition and a repair both call (design D9); verify that the existing transition, completion and end-to-end tests pass unchanged
- [x] 5.2 Implement `reconcile/repairs.py` per design D9 (order, each repair, re-reconciliation, blocking findings left untouched); verify with tests for every scenario of "Blocking findings are never repaired", "Bookkeeping after an archive is finished without repeating work" (AC-09), "Bookkeeping after final acceptance is finished without repeating verification", "Missing and removed checkmarks are restored" (AC-45, AC-46), "Interrupted run is ended", "Stale verification and missing completion record" and "Changed approved content stops recovery"
- [x] 5.3 Implement `reconcile/rebuild.py` per design D10; verify with tests for every scenario of "Missing state is rebuilt only from evidence", including that a later `run start` offers the started item without repeating the completed one and that nothing is written when a condition fails
- [x] 5.4 Implement `run recover` in `reconcile/commands.py` and `cli.py` per design D13 (command lock or run credentials, `--take-over-lock`, report with exit 3 on blocking findings); verify with `run_cli` tests for every scenario of "Run recover command" and "Recovery runs under the lock", and that recovering a never-approved plan clears a `command` lock left by a dead process

## 6. Run start

- [x] 6.1 Reorder `start_run` per design D11 steps 1 to 3 (terminal results from records before preflight, archived plans by their directory, pending bookkeeping of a terminal plan under a `command` lock); verify with tests for the "Completed plan", "Archived plan" and "Repeated start of a completed plan" scenarios of "Terminal and blocked plans" (AC-16, AC-34), comparing state and metadata timestamps before and after
- [x] 6.2 Add `--owner-pid` and `--take-over-lock`, use `acquire_or_take_over`, call `apply_repairs` and extend `StartResult` per designs D2, D3 and D11; verify with `run_cli` tests for every scenario of "Owner process of a run", "Abandoned lock recovery", "Reconciliation before work is selected", "Interrupted run is continued" and the modified "Run start command" (AC-10)
- [x] 6.3 Implement the provenance snapshot, its digest and `--acknowledge-provenance` per design D12, including the `interrupted` attempt and its exclusion from the budget in `execution/policy.py`; verify with tests for every scenario of "Changed provenance needs acknowledgement", "Acknowledged change closes an open attempt", the modified "Routing snapshot" and the "Interrupted attempt" scenario of "Bounded failure policy", and that earlier run records and attempt provenance are byte-identical in the state
- [x] 6.4 Add `tests/integration/test_apply_table.py` with one named test per row of specification section 6.3.1 and `tests/integration/test_recovery_table.py` with one named test per row of section 9.4, each driving `run start` to the behavior the row requires (design D7); verify that both files pass and that each test's name states its row

## 7. Initiative archive

- [x] 7.1 Implement `execution/plan_archive.py` and the `archive` command per design D16 steps 1 to 7; verify with `run_cli` tests for every scenario of "Archive command", "Only confirmed final acceptance is archived", "Archive preserves the plan and leaves OpenSpec untouched" (AC-15), "Archive runs under the lock" and "Collision detection", with `TZ` set to check the local date
- [x] 7.2 Implement the recovery of an interrupted move (`archive.pending` in the engine and the repairs) and the archive without runtime state; verify with crash-launcher tests for every scenario of "Recovery from an interrupted move" and a test for "Archive without runtime state"
- [x] 7.3 Implement the archived status across commands (`run start` terminal result from the state, `plan approve` with `plan.archived`, `run transition` refusal, `run next` disposition with `archivePath`) and the automatic policy in the acceptance path; verify with tests for every scenario of "Archived status", "Automatic archive policy", "Archived plan disposition" and the modified "Completed plans are final"

## 8. Status

- [x] 8.1 Implement `reporting/terminal.py` and the status view of `reporting/status.py` per design D14 (JSON members, persisted values apart from drift, derived status, next action); verify with tests for every scenario of "Status command", "Persisted state is separated from drift", "Derived run status", "Next action" and "Status explains plans that cannot be measured"
- [x] 8.2 Implement the text form and register `status` in `cli.py`; verify with `run_cli` tests for both scenarios of "Text form follows the specification example" (the example's lines in order, and the ASCII title line under `PYTHONIOENCODING=ascii`) and of "Status is read-only" with the snapshot helper during an active run (AC-31, AC-46)

## 9. List

- [x] 9.1 Implement `reporting/timefmt.py` per design D15; verify with unit tests for every step boundary of the relative form, a time in the future, and `D/M/YYYY` in timezones on both sides of the date line
- [x] 9.2 Implement discovery, rows, notes and ordering in `reporting/listing.py` with light-depth reconciliation, and the shared collision-reading cache in `plans/service.py` and `plans/collisions.py`; verify with tests for every scenario of "List command and discovery", "Verified item counts", "Complete only after final acceptance", "Ordering" and "Drafts, invalid and unknown plans" (AC-29, AC-30), and a test that listing 30 plans reads each `plan.md` at most twice
- [x] 9.3 Implement the text and JSON forms and register `list` in `cli.py`; verify with `run_cli` tests for every scenario of "Activity time and local dates", "Aligned text without truncation", "ASCII fallback", "Empty result", "JSON form" and "Listing never locks or writes" (AC-31), and update the unknown-command test to `sinsekvo update` per the modified "Only delivered commands are exposed"

## 10. Crash windows and end-to-end runs

- [x] 10.1 Add `tests/integration/test_interruptions.py`: for Propose, Apply and Archive, end the session before and after the worker's operation, start a new session and drive to completion; verify the assertions of design D19 for every case and for both scenarios "Interrupted before an upstream operation" and "Interrupted after an upstream operation" (AC-08, AC-09), and "Owned uncommitted changes" (AC-32)
- [x] 10.2 Add `tests/integration/test_crash_windows.py` covering every kill point of the matrix in design D19 through the crash launcher; verify that each case ends with a completed plan, each change created and archived once, no new attempt on a completed item and exactly one event per revision (AC-18, AC-45)
- [x] 10.3 Extend `tests/integration/test_end_to_end.py` with runs through `run_cli` and the Git wrapper: two concurrent runs with a live, an inactive and an ambiguous owner (AC-10); a plan interrupted, continued, completed, listed and archived while Sinsekvo's own Git and OpenSpec invocations stay read-only (AC-15, AC-29); the final stage pending after the last archive (AC-33); a repeated start of a completed and of an archived plan (AC-16, AC-34); a manually checked unfinished item and a manually unchecked completed item seen by `status` and `list` without a write and resolved by `run start` (AC-46)

## 11. Guidance and integration checks

- [x] 11.1 Extend `CLAUDE.md` per design D21 (the recovery conventions and the corrected execution conventions) and verify each statement against the delivered code
- [x] 11.2 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and, with nvm loaded, `SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest`, and verify all four gates pass with no skipped contract test
- [x] 11.3 Map each acceptance criterion of item 004 in `plan.md`, each of AC-08, AC-09, AC-10, AC-15, AC-16, AC-18, AC-29 to AC-34, AC-45 and AC-46, and each requirement of this change to a named test or command result, and verify `openspec validate sv-sinsekvo-mvp-004-recovery-and-reporting --type change --strict` passes

## Workflow follow-up

- Verify the implementation with a fresh reviewer against the item's prompt and acceptance criteria, and fix what it finds.
- Archive the change with the openspec-archive-change workflow, choosing "Sync now".
- Tick item 004 in `plan.md` and create the commit `feat: recovery and reporting (sv-sinsekvo-mvp-004-recovery-and-reporting)` without AI attribution.

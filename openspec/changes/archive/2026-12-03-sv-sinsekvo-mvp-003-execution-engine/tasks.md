# Tasks

## 1. Runtime store

- [x] 1.1 Create `src/sinsekvo/persistence/runtime.py` with `RuntimePaths` per design D1 (plan runtime directory, `state.json`, `events.jsonl`, `evidence/`, `intents/`, `state.mutex`, repository lock path) built only from validated plan IDs through `core/paths.py`, with unit tests for every path and for rejection of an unsafe plan ID before any path is derived
- [x] 1.2 Implement the state models, `load_state` and `save_state` in `persistence/state.py` per design D2 (member order, strict validation, `extra="forbid"`, canonical timestamps, `state.unsupported_schema_version` checked before full validation, `state.invalid` naming the member, `planId` matching the directory), with unit tests for a round trip, each rejection scenario of "Versioned state document", and a file left byte-identical after every failed load
- [x] 1.3 Implement the transition builder of design D2 (copy of the state with `stateRevision + 1`, a new transition ID, `lastTransition`, `updatedAt` advanced but never moved back) and `persistence/events.py` (one complete line per event with a single write, flush and fsync; reading for tests), with unit tests that consecutive transitions give revisions n+1 and n+2 with distinct IDs, that the appended event equals `lastTransition` and the revision, and that earlier event lines stay byte-identical
- [x] 1.4 Implement write-once intent records in `persistence/intents.py` per design D3 (file names, members, refusal with `intent.exists`), with unit tests for the content of each operation's record and for refusing to overwrite

## 2. Repository lock and state mutex

- [x] 2.1 Implement the repository lock in `persistence/lock.py` per design D4 (link-based acquisition of complete JSON, `lock.held` naming the holder, unreadable lock treated as held, `project.not_initialized` when `sinsekvo/.runtime/` is absent without creating it, command locks released only when their `lockId` matches, run locks with a token digest compared in constant time, `lock.not_owner`), with unit tests for each scenario of "Repository-scoped exclusive lock", "Ownership and heartbeat metadata", "Run token" and "No takeover by elapsed time" (a day-old heartbeat still conflicts), and a multiprocess test where exactly one of several concurrent acquisitions succeeds
- [x] 2.2 Implement heartbeat (atomic rewrite of `heartbeatAt`, lock continuously present) and run-lock release, with unit tests that a heartbeat changes only `heartbeatAt` and that a wrong token neither heartbeats nor releases
- [x] 2.3 Implement the `fcntl` state mutex of design D4 (polling `LOCK_NB`, 30-second limit, `lock.busy`), with a test that a second process waits for the first and a test that the mutex is free again after the holding process exits
- [x] 2.4 Wrap `plan record` in a command lock in `cli.py` per the modified "Plan record command" requirement; move `tests/integration/test_plan_record_cli.py` to an initialized repository without weakening any assertion; add `run_cli` tests that it exits with 5 while a run lock exists and with 4 and `project.not_initialized` without `sinsekvo/.runtime/`, creating nothing, and that no lock file remains after success or failure

## 3. Diagnostics

- [x] 3.1 Add `purpose` to `DoctorContext` and `run_doctor`, and append the checks `repository.git` and `execution.policy` to `default_checks()` per design D18; update the check lists and counts in the existing doctor tests, and add tests for a Git work tree (passed), a non-Git repository under `doctor` (warning, exit 0) and under the execution purpose (error), and `stop_on_failure: false` (error with remediation, exit 4)
- [x] 3.2 Implement `execution/worktree.py` per design D8 (`rev-parse --is-inside-work-tree`, `status --porcelain=v1 -z` with the two exclusions, `ls-files -z --cached --others --exclude-standard`, `GIT_OPTIONAL_LOCKS=0`, porcelain parsing including renames), with integration tests in temporary Git repositories for clean, modified, untracked, ignored, renamed and excluded paths, and a unit test that the module constructs no other Git argument lists

## 4. OpenSpec deltas and the extended fake

- [x] 4.1 Implement `openspec/deltas.py` per design D14 (fence-aware line scanner for the four delta sections and RENAMED lines, body normalization, `skip_specs` from `.openspec.yaml`, confirmation result listing unconfirmed capability and requirement), with unit tests for every scenario of "Reading delta specifications", "Spec-free declaration" and "Spec update confirmation"
- [x] 4.2 Extend `tests/fixtures/fake_openspec.py` per design D19 (`new change`, spec-merging `archive` with the upstream `--json` shape and skeleton, four-header delta detection and `skip_specs` in `validate` and `status`, `FAKE_OPENSPEC_ACTOR` logged per invocation) and `FakeOpenSpec` helpers, with integration tests for each new command behavior
- [x] 4.3 Extend `tests/contract/test_fake_parity.py` so the real and fake executables create, archive and confirm a change with ADDED, MODIFIED, REMOVED and RENAMED requirements, a change whose delta was synced before archive, and a `skip_specs` change, comparing confirmation results and the parsed base requirements; and add a contract test that a base spec edited after a real archive is reported unconfirmed; verify with `SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest -m contract`

## 5. Evidence and fingerprint

- [x] 5.1 Implement `verification/fingerprint.py` per design D13 (framing, kinds, the three parts, exclusions, comparison by part), with a known-answer test that rebuilds the byte stream independently, and tests for every scenario of "Input fingerprint" including an archive-only move with the fake OpenSpec giving the same `change` part
- [x] 5.2 Implement `verification/evidence.py` per design D14 (common and kind-specific models, containment through resolved paths, 1 MiB limit, `evidence.outside_runtime`, `evidence.invalid`, `evidence.mismatch`, digest of the accepted file), with tests for every scenario of "Evidence location and containment", "Common evidence schema", "Exploration evidence" and "Verification evidence", including a link inside the evidence directory pointing outside

## 6. Approval

- [x] 6.1 Implement plan loading for execution in `execution/plan_access.py` (validation with the owned change IDs from the state, digest comparison) and make `plan validate` pass the ownership recorded in the runtime state per the modified collision requirement, with tests for an owned active and archived change reported without collision, an unrelated one still colliding, and a malformed `state.json` failing with `state.invalid` while writing nothing
- [x] 6.2 Implement `plan approve` in `execution/approval.py` and `cli.py` per design D6 (digest argument forms, first approval creating the runtime store, no-op on the same digest, history, item synchronization, item definition digest, `approval.completed_item_changed`, `approval.started_item_changed`, `approval.revision_regressed`, `plan.completed`), with `run_cli` tests for every scenario of the `plan-approval` requirements except invalidation, including byte-identical runtime files after a repeated approval and after a wrong digest (AC-06)
- [x] 6.3 Implement the shared invalidation of design D6 (event, status `proposed`, approval cleared with history kept, run ended, lock removed, exit 6), with tests that progress and attempts are preserved and that approval of the new digest makes the plan startable again

## 7. Run session

- [x] 7.1 Implement `run start` in `execution/session.py` and `cli.py` per design D7 (order of steps, preflight with the execution purpose, run ID and token, routing snapshot and configuration digest, `resumed`, completed and interrupted plans), with `run_cli` tests for every scenario of "Run start command", "Preflight through the doctor registry", "Approval is required to run", "Routing snapshot" (snapshot recorded) and "Start never resets progress"
- [x] 7.2 Implement the dirty-worktree rule and `--approve-baseline` per design D8, with `run_cli` tests for every scenario of "Dirty-worktree rule at initial start": blocked by default naming the path with no lock left, recorded baseline with the flag, the configured permission, a clean tree, and no rule on a later start with owned changes (AC-17)
- [x] 7.3 Implement the resumption of blocked targets per design D11 and `run.blocked`, with tests for "Terminal and blocked plans" (completed plan byte-identical, budget left resumes, budget exhausted refuses without a lock) and "Interrupted run without lock"
- [x] 7.4 Implement `run heartbeat`, `run pause` and `run release`, with `run_cli` tests for every scenario of "Heartbeat" and "Pause and release", including that pausing mid-item leaves the box unchecked and that a later `run start` continues (AC-10 for wrong tokens)

## 8. Dispatch

- [x] 8.1 Implement `run next` in `execution/dispatch.py` and `cli.py` per design D9, with tests for every scenario of "Run next command", "One item at a time, in order", "Completed items are checked before the next item" and "Final verification after the last item", and a test that the command leaves every runtime file byte-identical
- [x] 8.2 Implement `run context` per design D10, with `run_cli` tests for every scenario of "Run context command" and "Verification context", including the byte-exact prompt with tabs, trailing spaces, `$HOME` and `- [ ] Complete`, the absence of `exploration.md`, and code 6 after an approved byte changed

## 9. Transitions

- [x] 9.1 Implement the transition core in `execution/transitions.py` per design D11 (mutex, ownership, stale revision, approval, `--final` or item, permitted edges, attempt opening with intent, closing outcomes, budgets under the current approval, failure rule, gate failures persisted before the error), with tests for every scenario of "Transition command", "Permitted edges", "Stage order", "Evidence required to pass" and "Bounded failure policy" (AC-07, AC-44) and the concurrent-transition scenario of "Serialized state changes" (AC-10)
- [x] 9.2 Implement provenance per design D11 (`--observed-model`, `--observed-effort`, literal `unknown`, alias matching, `provenance.mismatch` blocking regardless of outcome) and the `config.changed_during_run` refusal, with tests for every scenario of "Attempt provenance" and "Provenance mismatch blocks" (AC-23, AC-24)
- [x] 9.3 Implement the Explore, Propose, Apply and Verify gates of design D12 in `execution/gates.py`, with tests against the fake OpenSpec for every scenario of "Explore gate", "Propose gate" (including an unrelated change with the item's ID never being modified, AC-11), "Apply gate" and "Verify gate"
- [x] 9.4 Implement the Verify repair loop and the Archive freshness entry gate per design D11 and D12, with tests for every scenario of "Repair after failed verification" (AC-38) and "Fresh verification before archive", and for verification evidence edited after Verify passed being stale
- [x] 9.5 Implement the Archive exit gate and item completion in `execution/completion.py` per design D15, with tests for every scenario of "Archive gate" and "Item completion": exactly one marker byte changed with digest and revision unchanged (AC-43), `plan.changed_on_disk` leaving the foreign content, an approval mismatch invalidating, and no marker change without an archive
- [x] 9.6 Implement the final stage and acceptance per design D16 (`--final`, independent routing and `final_checks`, plan criteria, `report.md`, completion intent, state, event, `metadata.json` completion record through a public `open_metadata`), with tests for every scenario of the `final-acceptance` requirements (AC-12, AC-41, AC-48)
- [x] 9.7 Register `run transition` in `cli.py` with the options of design D11 and D16, and add `run_cli` tests for JSON output, exit codes 2, 3, 5 and 6, the run token from `SINSEKVO_RUN_TOKEN`, and diagnostics on stderr only

## 10. Simulated agent and end-to-end runs

- [x] 10.1 Add the simulated Apply driver `tests/fixtures/agent.py` and the logging Git wrapper per design D19, with a self-test that drives one item through every stage
- [x] 10.2 Add an end-to-end test that drives an approved three-item plan to completion through the real CLI: at most one plan-owned change active at any time, archives in item order, boxes ticked one by one, final acceptance with `completedAt` and the metadata completion record, routing per stage as configured, observed values recorded, and only read-only Git and OpenSpec invocations by Sinsekvo (AC-03, AC-23)
- [x] 10.3 Add end-to-end failure scenarios through the driver: a failed check in Verify with repair and exhaustion (AC-07, AC-38, AC-44), a prompt edited mid-run requiring re-approval while a checkbox change does not (AC-06, AC-47), a competing runner and a wrong token (AC-10), an unrelated active change left untouched (AC-11), a dirty worktree with baseline approval (AC-17), a reported model mismatch (AC-24), and a failed final verification with every box checked followed by an approved corrective item (AC-12, AC-41, AC-48)

## 11. Guidance and integration checks

- [x] 11.1 Extend `CLAUDE.md` with the execution conventions (runtime state changes only through the transition builder; every mutating command uses the lock protocol; the CLI runs only read-only Git and OpenSpec commands; evidence and fingerprint versions change only with a new version number), and verify each statement against the delivered code
- [x] 11.2 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and, with nvm loaded, `SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest`, and verify all four gates pass with no skipped contract test
- [x] 11.3 Map each acceptance criterion of item 003 in `plan.md` and each requirement of this change to a named test or command result, and verify `openspec validate sv-sinsekvo-mvp-003-execution-engine --type change --strict` passes

## Workflow follow-up

- Verify the implementation with a fresh reviewer against the item's prompt and acceptance criteria, and fix what it finds.
- Archive the change with the openspec-archive-change workflow, choosing "Sync now".
- Tick item 003 in `plan.md` and create the commit `feat: execution engine (sv-sinsekvo-mvp-003-execution-engine)` without AI attribution.

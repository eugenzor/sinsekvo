# Design

## Context

See `proposal.md` for motivation. The governing document is `docs/sinsekvo-specification-v0.5.md` (below: "the specification"); this change is item 004 of `plan.md`. The requirements are in this change's `specs/`; this document explains how they are met and records every decision the specification leaves open.

What item 003 delivered and this change builds on:

- `persistence/state.py`: `next_state` and `persist` (state, then event); `lastTransition` holds everything an event holds. `persistence/events.py`: `event_for`, `append_event`, `read_events`. `persistence/intents.py`: write-once records, `intent.exists` on a second write.
- `persistence/lock.py`: `acquire` (hard link), `release`, `heartbeat`, `command_lock`, `verify_run_owner`, `state_mutex`. The lock records host and user but no process.
- `execution/session.py`: `start_run` refuses `state.run is not None` with `run.interrupted`. `execution/completion.py`: `archive_exit` (the six Archive checks), `write_completion_intent`, `tick_checkbox`, `record_plan_completion`. `execution/transitions.py`: `_complete_item`, `_accept_plan`, `_require_fresh_verification`.
- `execution/dispatch.py`: `run next` blocks on `plan.checkbox_missing` and reports `plan.checkbox_without_completion` as drift.
- `openspec/inspect.py` reads active changes and archives from disk; `openspec/deltas.py::confirm_spec_updates` compares an archived delta with the base specifications.
- Crash windows item 003 left on purpose (its design, D15 and Risks): an intent without its state change, a state without its event, `completed` without its checkmark, `plan.completed` without its completion record, a lock without a live owner.

Facts checked on 2026-12-05:

| Probe | Observation |
| --- | --- |
| Process ancestry of a Claude Code Bash call | the shell's parent is the long-lived `claude` process, so `$PPID` in a tool call names the agent session |
| `fcntl.flock` on a descriptor of a directory (Linux) | a second exclusive lock on the same directory blocks until the first descriptor is closed |
| OpenSpec 2.2.0 `dist/core/archive.js` | archive directories are named `${formatLocalDate()}-<change>`: the local date |
| `sys.stdout.encoding` under `PYTHONIOENCODING=ascii` | `ascii`; this is how tests force the ASCII fallback |

## Goals / Non-Goals

**Goals:**

- One reconciliation function decides what differs and what each difference requires; `run reconcile`, `run recover`, `run start`, `status`, `list` and `archive` all use it, so they can never disagree.
- Every repair is one existing engine operation applied again from records (the event from `lastTransition`, completion through the same gate and write order), not a second implementation.
- A lock is taken over only on facts that cannot be wrong in the unsafe direction, inside one critical section.
- Read-only views never write, lock or start a program.

**Non-Goals:**

- Replaying the event log into a full state. The state stays authoritative; reconstruction restores only what evidence proves (D10).
- Detecting a reused process ID through process start times (see Risks).
- Installing or checking managed assets (item 005) and writing `report.md` (item 006).

## Decisions

### D1. Module layout

```
src/sinsekvo/
  persistence/
    liveness.py      process_exists(pid)
    lock.py          + createdByPid, owner.pid, lock_guard, classify_owner, take_over, acquire_or_take_over
    events.py        + last_event (tail read), new transition types
    state.py         + ArchiveRecord, status archived, run and attempt additions, load_for_update
    intents.py       + adoption of an identical record, operation archive-plan
  reconcile/
    findings.py      Finding, Action, every code constant, ALL_CODES
    observe.py       Observation: one read-only snapshot of a plan and its surroundings
    archives.py      archive matching for one item
    engine.py        reconcile(observation, depth) -> Report
    rebuild.py       evidence-backed reconstruction of a missing state
    repairs.py       apply the repairs of a report under the lock
    commands.py      run reconcile, run recover
  execution/
    session.py       run start: lock recovery, reconciliation, provenance, terminal results
    provenance.py    + snapshot, digest and difference of two snapshots
    plan_archive.py  sinsekvo archive: checks, intent, state, move, recovery
  reporting/
    status.py        status view, JSON and text
    listing.py       discovery, rows, order, JSON and text
    timefmt.py       relative time and local D/M/YYYY
    terminal.py      text that stdout can encode
```

`reconcile/` is a package of its own because every other package uses it and it uses `execution/completion.py` only through `repairs.py`. `cli.py` stays a thin layer.

- *Alternative: put reconciliation into `execution/`.* Rejected: `reporting/` would then import the execution engine to read a plan, and the read-only guarantee would be harder to see and to test.

### D2. Lock ownership, classification and takeover

**Record.** `LockRecord` gains `createdByPid` (the process that created the lock; null only for a record that cannot know it) and `owner.pid`. For a `command` lock both are the command's own process, because that process holds the lock for its whole life. For a run lock `owner.pid` is the value of `run start --owner-pid` (Typer `envvar="SINSEKVO_OWNER_PID"`) or null. Both members are required in the file, like every member of the runtime records.

Sinsekvo never derives the owner of a run from its own process tree. The parent of a CLI process is often a short-lived shell (`uv run`, `bash -c`); recording it would later "prove" a live run dead. Only the caller knows which process outlives the run, so it names it. In Claude Code that is `$PPID` of the tool call (probe above); item 006's Apply skill passes it. `--owner-pid` must name an existing process (`owner.pid_not_found`, exit 2).

**Liveness.** `persistence/liveness.py::process_exists(pid)` calls `os.kill(pid, 0)`: `ProcessLookupError` means gone, success or `PermissionError` means it exists. A process that is gone never comes back, so "gone" is conclusive. "Exists" may be a reused ID; that errs towards keeping the lock.

**Classification.** `classify_owner(layout, lock_state) -> Ownership(verdict, reason)`, with the state of the lock's plan read without writing:

| Lock | Facts | Verdict |
| --- | --- | --- |
| unreadable, or `owner.host` is not this host | — | ambiguous |
| `command` | `owner.pid` gone / exists / null | inactive / live / ambiguous |
| `run`, state records the run with `endedAt` | — | inactive (the crash was between the state write and the lock removal of `run pause`, `run release` or invalidation) |
| `run`, state does not record the run at all | `createdByPid` gone / exists / null | inactive (the token was never printed) / live (`run start` is still working) / ambiguous |
| `run`, state records the run as active | `owner.pid` gone / exists / null | inactive / live / ambiguous |
| `run`, state of its plan unreadable | `owner.pid` gone / otherwise | inactive / ambiguous |

Heartbeat and acquisition times are not inputs (section 9.3: never on elapsed time alone).

**Critical section.** `lock_guard(layout)` holds `fcntl.flock` on a read-only descriptor of `sinsekvo/.runtime/`, polling like `state_mutex` (30 seconds, then `lock.busy`). No file is created for it and the kernel releases it when its process dies. `release`, `heartbeat` and `take_over` run inside it. `acquire` does not need it: its hard link is atomic by itself.

**Takeover.** `take_over(layout, judged_lock_id, new_record, *, confirmed)` inside the guard: read the lock again; its `lockId` must equal `judged_lock_id`; classify again (`inactive`, or `ambiguous` with `confirmed`); unlink; create the new lock with the same hard-link primitive. If another process acquired in between, the link fails and the caller reports `lock.held`. Because the former owner's `release` and `heartbeat` also run inside the guard and compare `lockId`, a late release or heartbeat can neither remove nor overwrite the new lock.

`acquire_or_take_over(...)` is what `run start` and `run recover` call: try `acquire`; on conflict classify; `live` → `lock.held`; `inactive` → take over; `ambiguous` → take over only when `--take-over-lock` equals the lock's ID, else `lock.ownership_ambiguous`. It returns the new record and the record it replaced, if any. Every other locking command keeps `acquire` and reports the classified conflict: `lock.held`, `lock.ownership_ambiguous` (remediation: `sinsekvo run recover <plan> --take-over-lock <id>`) or `lock.abandoned` (remediation: `sinsekvo run recover <plan>` or invoke Apply).

**Flag for confirming ambiguous recovery: `--take-over-lock <lock-id>`** (section 10 names none). It names the exact object that is removed, so a confirmation given for one lock cannot remove another, and it is the value the atomic check compares. It is refused for a `live` owner: a human who knows better removes the file by hand, which is the only resolution for an unreadable lock as well.

- *Alternative: a boolean `--force`.* Rejected: it would confirm whatever lock exists at the moment of the retry.
- *Alternative: treat a missing heartbeat as inactivity.* Rejected by section 9.3.
- *Alternative: compare-and-swap by renaming the lock file.* Rejected: a rename of the path moves whatever lock is there, including one acquired a moment before.

### D3. Interrupted run

When `run start` or `run recover` holds the lock and `state.run` is still set, the recorded run cannot hold a lock any more: either its lock was just taken over, or there is none. A lock is removed only after the state records the run's end (`end_run`, `invalidate`), so "active run without a lock" arises only when a human deleted the lock file, which is itself the explicit resolution. The run is ended with a transition `run.interrupted` (`endReason` `interrupted`); a `running` plan becomes `paused`. This replaces item 003's `run.interrupted` refusal in `run start`. `plan approve` keeps refusing a state with an active run and now names `sinsekvo run recover`.

Open attempts stay open (specification 6.3.1: continue from the last checkpoint, attempts are not reset): `run next` offers the same attempt with `attemptOpen` true and the worker continues unfinished work.

### D4. Regenerating a missing event

`persistence/events.py::last_event(path)` reads the last line by seeking backwards from the end of the file, so a long log is not read whole. `persistence/state.py::load_for_update(paths)` loads the state and then:

- last event has the state's revision and transition ID → nothing;
- the log ends one revision earlier, or is empty at revision 1 → append `event_for(planId, stateRevision, lastTransition)`;
- anything else, including a last line that does not parse → `BlockedError` `events.inconsistent`.

Every mutating path calls `load_for_update` instead of `load_state` once it holds the lock or the mutex: `plan approve`, `run start`, `run transition`, `run pause` and `run release`, `run recover`, `archive`. A gap can therefore never grow beyond one event, which is why one regeneration is always enough (specification 9.3). Read-only commands keep `load_state`.

- *Alternative: heal inside `persist`.* Rejected: `persist` receives only the new state; the missing event belongs to the previous one.

### D5. Adopting an interrupted intent record

`write_intent` compares an existing file with the record it is about to write: `operation`, `planId`, `planDigest`, `itemId`, `changeId`, `stage`, `attempt` and `preOperation`. Equal → return its path and write nothing. Different → `intent.exists` as before. `intentId`, `runId` and `recordedAt` are not compared: a new run repeats the operation at a later time.

An intent without its state change means the command died before the caller was told to proceed, so no worker was dispatched on it and repeating the same operation is safe. Equality of the pre-operation evidence proves that the repository still looks as it did. A record that no longer matches needs a human (inspect, then remove the file); this needs a second fault after the crash and is accepted as a manual case.

### D6. Observation and engine

`reconcile/observe.py::observe(workspace, plan_id) -> Observation` reads everything once: where the plan lives (`plans/`, `archive/`, nowhere), the validation result with the ownership of the state, the state or the reason it cannot be read, whether the runtime directory holds traces, the last event, the lock with its classification, the metadata or its error, the active changes and all archives from disk, the names in `intents/`, the current provenance snapshot. It writes nothing and starts no program except Git for one fingerprint (below).

Traces of execution are: a non-empty `events.jsonl`, any file in `evidence/` or `intents/`, a checked box, or a completion record. Empty directories and the mutex file are not traces, so a `plan approve` that died before its first state write leaves a plan that is simply not approved.

`reconcile/engine.py::reconcile(observation, depth) -> Report`. `depth` is `"light"` for `list` and `"full"` everywhere else. Light skips what costs file reads per item: fingerprints, evidence digests, archive content comparison and spec confirmation. A completed item is then verified by its recorded archive being the single archive directory of its change, no active change, and its box.

Reconciliation reads the OpenSpec tree from disk (`active_changes`, `archived_changes`), not through the executable. `plans/collisions.py` already does so, the contract tests keep the fake and the real tree alike, and `status` and `list` must work without the executable and during a run. Git is used only at full depth for an item that waits at Archive or has an unrecorded archive (one `ls-files`).

`Report` holds the derived status, the approval comparison (`matches`, `differs`, `missing`, `none`), one `ItemReport` per item (persisted status and stage, checked, active change, archive paths, classification), the findings, the verified count and whether completion is confirmed.

Derived status (also the `status` of `list --json`): `exploring`, `invalid`, `unknown`, `proposed`, `approved`, `paused`, `blocked`, `completed`, `archived` as recorded or observed; `running` when the state is `running` and its run holds a lock that is live or ambiguous; `interrupted` when the state is `running` and its run holds no lock or an inactive one.

### D7. Findings: the two tables

`Action` is `repair`, `confirm`, `review` or `resolve`. Codes live in `reconcile/findings.py` and are listed in `ALL_CODES`; a `Finding` with a code that is not listed cannot be built, and a test checks that the codes are unique.

Specification 9.4:

| Row | Classification or finding | Action |
| --- | --- | --- |
| No change exists; proposal not started | item `pending` | — (continue Explore or Propose) |
| Plan-owned active change exists | item `in_progress` | — (same change ID, persisted stage) |
| Implementation partially applied | item `in_progress`, open attempt offered again | — |
| Verified archive exists; active change absent | `item.archived_unrecorded` when D8 holds, else `item.archive_unverified` | repair / resolve |
| Both active and archived copies exist | `item.active_and_archived` | resolve |
| Expected change missing after creation | `item.change_missing` | resolve |
| Unknown or duplicate archive matches | `item.archive_unverified` / `item.archive_ambiguous` | resolve |
| Approved content changed | `approval.digest_mismatch` (invalidated by `run start` and `run recover`, exit 6) | review |
| Completed checkpoint and valid archive, checkbox unchecked | `plan.checkbox_missing` | repair |
| Checkbox checked without completion evidence | `plan.checkbox_without_completion`, unless the item is `item.archived_unrecorded` | resolve |
| Runtime state missing | `state.missing` | repair when D10 holds, else resolve |
| Verification failed or stale | failed: already handled by item 003's failure rule; stale: `verification.stale` | repair (back to Verify) |

Specification 6.3.1:

| Observed plan state | What `run start` does |
| --- | --- |
| Proposed / not started | exit 6 `approval.missing` naming the digest; after `plan approve` the first item is offered |
| Approved / paused / interrupted | D11: end the interrupted run, reuse the approval, repair, continue |
| Partially implemented | the open attempt and the owned change are kept; the baseline exists, so owned uncommitted changes are not checked |
| Blocked | item 003's `_resume_blocked`: resume within the budget, else `run.blocked` |
| Running with a live owner | `lock.held`, nothing written |
| All items completed, final pending | a run starts; `run next` offers only the final stage |
| Completed | terminal result before preflight, nothing written |
| Archived | terminal result `archived`, nothing written |

Further findings: `plan.invalid` (resolve), `approval.missing` (review), `state.invalid` (resolve), `events.missing` (repair), `events.inconsistent` (resolve), `run.interrupted` (repair), `lock.abandoned` (repair), `lock.ownership_ambiguous` (confirm), `provenance.changed` (confirm), `item.completion_contradicted` (resolve), `plan.acceptance_unrecorded` (repair), `metadata.completion_missing` (repair), `metadata.completion_mismatch` (resolve), `metadata.invalid` (resolve), `archive.pending` (repair), `archive.policy_pending` (repair).

Item classification, in this order, with `active` and `archives` from disk and `created` meaning a Propose checkpoint or a stage of Apply, Verify or Archive:

```
not completed:  active and archives      -> item.active_and_archived
                more than one archive    -> item.archive_ambiguous
                one archive, not active  -> D8: item.archived_unrecorded or item.archive_unverified
                active                   -> in_progress
                created                  -> item.change_missing
                otherwise                -> pending
completed:      active and archives      -> item.active_and_archived
                more than one archive    -> item.archive_ambiguous
                recorded archive missing, or (full depth) content or evidence differs
                                         -> item.completion_contradicted
                otherwise                -> completed; unchecked box -> plan.checkbox_missing
```

Findings are not persisted as blockers. They are computed from the repository each time, so resolving the cause is enough and nothing stale has to be cleared. `status` shows persisted blockers and findings in separate sections.

`run next` keeps item 003's behavior: a checked unfinished item is reported as drift and its work is still offered, so a run in progress never skips work. The block happens where reconciliation is mandatory: `run start` and `run recover`.

### D8. Archive matching

`reconcile/archives.py::match_archive(...)` for an item that is not completed and has exactly one archive directory and no active change. It is a match only if all hold:

1. the item's stage is `archive` with an open attempt whose `archive-change` intent exists for this plan, item and change (ownership and the proof that Sinsekvo sanctioned the archive);
2. the state holds the passed verification, and its evidence file still has the recorded digest;
3. `archive_exit` holds: the directory is new relative to the intent, its content equals the verified `change` part, no unrelated change was created, archived or removed, the base specifications reflect the delta, and source and untouched specifications equal the verified fingerprint.

`archive_exit` gains an `active` parameter: the transition passes the adapter's list as before, reconciliation passes the names from disk. The check itself is the single implementation of specification 9.4's "expected change, archived artifacts and required spec updates"; `find_archives` already accepts only `YYYY-MM-DD-<exact id>`.

For a completed item spec confirmation is not repeated: a later item may legitimately modify or remove the same requirement. Its archive is verified by path, uniqueness, content against the recorded verification fingerprint and the unchanged evidence file.

### D9. Repairs and their order

`reconcile/repairs.py::apply_repairs(workspace, paths, lock, at) -> list[Repair]`, called with the lock or the run's mutex held. Order:

1. `events.missing`: by `load_for_update` (D4).
2. `state.missing`: reconstruction (D10).
3. `run.interrupted`: D3. Skipped when the caller is the active run.
4. Validate the plan and compare the approval. A mismatch calls item 003's `invalidate` (exit 6) before any plan-dependent repair.
5. Per item in document order: `item.archived_unrecorded` → adopt or write the completion intent, transition `item.completed` with `recovered: true`, the Archive attempt closed as `passed` (evidence null when the worker wrote none), checkpoint, then `tick_checkbox`: the code path of `_complete_item`, extracted so that the transition and the repair share it. `plan.checkbox_missing` → `tick_checkbox`. `verification.stale` → the `verification.stale` transition of the Archive entry gate, extracted likewise.
6. `plan.acceptance_unrecorded`: the final attempt is open, `final-complete.json` exists for the approved digest, the evidence file and `report.md` still have the recorded digests and the final gate still holds → the code path of `_accept_plan` with that evidence. Without this repair a re-run verification would write new evidence and stop on `intent.exists`.
7. `metadata.completion_missing`: `record_plan_completion` at the state's `completedAt`.
8. `archive.pending` and `archive.policy_pending`: D16.

Each repair is idempotent and re-reads what it changes. After the repairs the caller reconciles again; findings with the action `resolve` raise `BlockedError` with the first finding's code and list all of them on stderr (`run start`), or are printed in the report with exit 3 (`run recover`). Safe repairs are applied even when another item blocks: they are independent bookkeeping (specification 8.4: finish pending bookkeeping before dispatching another item).

Ticking and restoring a checkmark write no state and no event: the state already records the completion and the box is its projection, so `updatedAt` does not move.

### D10. Reconstructing a missing state

Only when `state.json` is absent and `events.jsonl` exists. Otherwise `state.missing` has the action `resolve`.

- Events: every line parses, names the plan and has a higher revision than the one before.
- Approval: the last `plan.approved` event with no later `approval.invalidated`, whose digest equals the current digest. `approvals` is rebuilt from every `plan.approved` event. No such event → not reconstructible.
- Baseline: the `baseline` of the first `run.started` event that holds one. Runs: from `run.started` events (`routing`, `configDigest`), ended by their `run.paused`, `run.released`, `run.interrupted` or `approval.invalidated` event; a run without one is ended as `interrupted` at the reconstruction time. `run` is null.
- Each item must be exactly one of:
  - *completed*: `item-<id>-complete.json` for this plan, item and change; its `archivePath` is the single archive of the change and no active change exists; the verification evidence it names has the recorded digest, is passed verification evidence of that item and its `change` fingerprint equals the archive. Result: `completed`/`done`, owned, `archivePath`, `verification`, `completedAt` from the intent, the current definition digest, no attempts.
  - *untouched*: no intent record, no active change, no archive, unchecked. Result: `pending`/`explore`.
  - *started*: a `create-change` intent for this plan, item and change, no completion intent, no archive. Result: `pending`/`explore` with `changeOwned` true. Apply runs the stages again against the existing artifacts; the gates decide. Starting at Explore is the conservative reading of "resume the appropriate stage" when no checkpoint can be proven.
  - For an untouched or started item, every attempt that a `stage.started` event names is restored as an attempt with the result `interrupted` and the reason `state.reconstructed` (stage, number, run, the approval in force, the intent path and the run's route; no evidence). Found during implementation: with no attempts, the next Propose would be attempt 1 again and collide with the existing `item-<id>-propose-1.json`, whose pre-operation evidence no longer matches, so `intent.exists` would stop the plan. Interrupted attempts keep numbers and intent names unique and count against no budget (D12).
- Final: `completed` when `final-complete.json`, the evidence it names and a matching completion record exist and every item is completed; else pending.
- The new state has revision `last event revision + 1`, the transition `state.reconstructed` (data: the last event revision, the completed and the started items), `createdAt` of the first event, status `completed`, `paused` (runs existed) or `approved`.

The outcomes and budgets of unfinished items' attempts are not proven, so their attempts are restored only as `interrupted`; the transition data says so. This is the second place besides first approval that builds a state from scratch.

- *Alternative: replay every event.* Rejected: events do not carry provenance or evidence digests, and a second implementation of the transition rules would have to stay equal to the first.

### D11. `run start`

1. Terminal results, from records alone and before preflight: the plan directory is absent and `sinsekvo/archive/*-<plan-id>` exists, or the state is `archived` → status `archived` with the archive path. State `completed` → the completion. If a light reconciliation shows repairs pending for a terminal plan, take a `command` lock, `apply_repairs`, release, then answer. Nothing else is written, so no timestamp moves.
2. Preflight (unchanged).
3. No state and no traces → `approval.missing` (6), nothing locked.
4. `acquire_or_take_over` with a new run ID and token (D2). Every failure from here releases the lock it took.
5. `apply_repairs` (D9), which includes ending the interrupted run and the approval comparison. Blocking findings → exit 3.
6. A plan that became `completed` or `archived` through the repairs → release the lock and answer as in step 1.
7. Provenance (D12).
8. Baseline on the first start, resumption of blocked targets, transition `run.started` (unchanged, plus D12's members).

`StartResult` gains `provenanceDigest`, `acknowledgedProvenance`, `repairs`, `interruptedRun`, `lockTakenOver` (lock ID, kind, plan, run ID) and `archivePath`.

Terminal results move before preflight because a completed or archived plan answers from its own records and needs no OpenSpec (specification 6.3.1: "return the existing completion result").

### D12. Provenance snapshot and acknowledgement

`execution/provenance.py`: a snapshot is the configuration digest, the routing of the five stages and `assetsDigest`, the SHA-256 of the bytes of `sinsekvo/.installation.json` when it is a regular file inside the repository, else null. Its digest is SHA-256 over `b"sinsekvo provenance v1\n"` and the canonical JSON of the three members. `RunRecord` gains `assetsDigest` and `acknowledgedProvenance`; the digest itself is computed from the record, so earlier records need no migration.

The asset manifest is item 005's. Hashing its bytes is the whole coupling: when the installed skills or agent definitions change, the manifest changes and so does the digest. Item 005 must write it byte-stable while the assets are unchanged (no timestamp of the run), or change this input together with the header version.

At `run start` with at least one earlier run, the snapshot of the last entry of `runs` is compared with the current one. A difference raises `provenance.changed` (exit 3) listing each changed stage with old and new worker, model and effort, the configuration digest, the asset digest, and the current provenance digest.

**Flag for the acknowledgement: `--acknowledge-provenance <digest>`** (section 10 names none). It takes the current provenance digest, like `plan approve --digest`: the acknowledgement is bound to the configuration the human looked at, so a further edit before the retry is refused again. A value that is not the current digest is `provenance.changed` too.

With a valid acknowledgement the new run record stores the previous digest in `acknowledgedProvenance` (also in the `run.started` data). Earlier `runs` entries and attempts are never touched. An attempt that is still open was requested under the old routing; reporting the new model for it would look like a mismatch and continuing it would misattribute the work. It is closed in the same transition with the new result `interrupted` and the reason `provenance.changed`, and the stage gets a new attempt under the new routing. `used_budget` does not count `interrupted` attempts; `next_attempt_number` does, so numbers and intent names stay unique. Without a provenance change an open attempt is never closed.

The refusal inside a run (`config.changed_during_run`) stays as it is.

- *Alternative: a boolean `--acknowledge-config-change`.* Rejected: it would also acknowledge an edit made after the review.
- *Alternative: keep the open attempt and compare the reported model with the new routing.* Rejected: the attempt's recorded request would no longer describe what ran.

### D13. `run reconcile` and `run recover`

`run reconcile <plan-id> [--json]`: `observe`, `reconcile` at full depth, print. JSON members: `planId`, `planPath`, `status`, `persistedStatus`, `stateRevision`, `approval`, `items` (`itemId`, `status`, `stage`, `checked`, `changeId`, `changeActive`, `archives`, `classification`), `findings` (`code`, `action`, `itemId`, `message`, `remediation`, `details`), `summary` (`completedItems`, `totalItems`, `completion`, `blocked`, `repairable`). Text: a header line and one line per finding. Exit 0 whenever a report exists; an invalid plan is a finding, not an error, because the command exists to explain such states.

`run recover <plan-id>`: without credentials `acquire_or_take_over` as a `command` lock, `apply_repairs`, release; with `--run-id` and `--run-token` `verify_run_owner` and `state_mutex`, `apply_repairs` without the run and lock repairs. It needs no preflight and works for a plan without state, which is how a `command` lock left by a dead `plan approve` is cleared. Output: `planId`, `status`, `stateRevision`, `repairs` (`code`, `itemId`, `message`), `findings`, `blocked`. With a remaining `resolve` finding it prints the same report and exits 3 through `typer.Exit`, like `doctor` and `plan validate`. `review` and `confirm` findings are listed and do not change the exit code: approving the plan and acknowledging provenance are steps of `plan approve` and `run start`, not of recovery.

### D14. `status`

`reporting/status.py` builds one view from the observation and the full-depth report. JSON: `planId`, `title`, `status` (derived), `planRevision`, `approvedRevision`, `approvedDigest`, `currentDigest`, `progress` (`completedItems`, `totalItems`), `persisted` (`status`, `stateRevision`, `createdAt`, `updatedAt`, `completedAt`, `run`, `items`, `final`, `archive`), `drift` (the findings), `blockers` (persisted), `archivedChanges` (`itemId`, `changeId`, `path`), `nextAction` (`code`, `message`), `diagnostics` (plan validation, when invalid).

Text, following section 13.2:

```
<title> — revision <n>
Progress: <completed>/<total> items archived
Approved: revision <n> | none
Status: <DERIVED STATUS>

<id> <title padded>  <STATUS>[ / <STAGE>]
...
Final verification  <STATUS>

Attempts:            (items with attempts, current stage only)
Blockers:
Archived OpenSpec changes:
Drift (found in the repository, not recorded in the state):

Next action: <text>
```

The title column is padded to `max(23, longest title)` characters and followed by two spaces, which reproduces the example's rows exactly. The `Final verification` row and the four sections appear only when they have content. The em dash becomes `-` when stdout cannot encode it (`reporting/terminal.py`); other characters that cannot be encoded are replaced.

Next action, first match: a `resolve` finding; no matching approval (`sinsekvo plan approve <id> --digest <digest>`); a `confirm` finding (the option to pass); a `repair` finding or an interrupted run (invoke Apply again; `sinsekvo run recover <id>` repairs without starting); a persisted blocker; the stage in progress (`explore`: explore the item; `propose`: create the owned OpenSpec change; `apply`: `finish the owned OpenSpec change and verify acceptance.`; `verify`: verify the implementation against the acceptance criteria; `archive`: archive the verified OpenSpec change); final verification; `sinsekvo archive <id>`; none.

`status` exits 0 for invalid, exploring and unreadable plans and shows what is known, because section 10.1 sends the reader of `list` here for the explanation.

### D15. `list`

`reporting/listing.py`: every directory entry of `sinsekvo/plans/` that is a directory and does not start with a dot, in one pass. A name that is not a valid plan ID, or a directory that leads outside the repository, is a row with the status `invalid`.

Per row: `observe` and `reconcile` at light depth, inside a `try` that turns an `OSError` or a directory that vanished mid-read into the status `unknown` with the diagnostic `list.changed_during_read` (section 10.1: report uncertainty on concurrent archival).

| Case | Text progress | JSON `status`, counts |
| --- | --- | --- |
| no `plan.md`, `exploration.md` or `metadata.json` present | `Exploring` | `exploring`, null, null |
| plan invalid, or empty directory | `invalid` | `invalid`, null, null |
| state unreadable, or `state.missing` | `?/<total> items` | `unknown`, null, total |
| completion confirmed | `✓ Complete` | `completed`, total, total |
| otherwise | `<verified>/<total> items` | derived status, verified, total |

Notes after the time column, first match: `discrepancy` (any finding about checkboxes, items or the completion record; its code and message become `diagnostic`), `archive pending`, `blocked`, `interrupted`, `verification pending` (every item verified, not accepted). A state that is `archived` whose directory is still in `plans/` is listed as completed with `archive pending`; once the directory is moved, discovery no longer finds it.

Times: `createdAt` is the earlier of metadata and state, `updatedAt` the later, each null when neither exists. `completedAt` is the state's (or, without runtime state, the completion record's) only when completion is confirmed. `timefmt.relative(now, then)`: under 60 seconds `just now` (also for a time in the future), then minutes, hours, days, rounded down. `timefmt.local_date(then)`: `astimezone()` and `f"{day}/{month}/{year}"`.

Text: `Plans:`, then rows of two spaces, the ID padded to the longest ID plus six spaces, the progress cell, four spaces, the time. Fractions are right-aligned among themselves, words are left-aligned, and the cell is padded to the widest progress cell. This is true alignment; the completed row of the specification's illustrative example has one space less before the date because its progress cell is one character shorter than the fractions.

Order: not confirmed first by `updatedAt` descending, null last; then confirmed by `completedAt` descending; ties by ID.

ASCII fallback: `[x] Complete` when `"✓"` cannot be encoded with `sys.stdout.encoding`. The notation is the plan's own checkbox, so it needs no explanation.

Cost: `validate_plan` reads every other plan for change ID collisions. `plans/service.py` gains an optional per-invocation cache of those readings (keyed by resolved file), which `list` shares across its rows, so each plan file is parsed once as "other plan".

### D16. Initiative archive

`execution/plan_archive.py::archive_plan(workspace, plan_id, at, *, lock_held_by)`; the `archive` command wraps it in `acquire` (`command` lock; it does not take locks over).

1. Already archived (state `archived` and the directory at the recorded path, or no plan directory and one `archive/*-<plan-id>`) → `changed` false.
2. `apply_repairs`, then full reconciliation: completion must be confirmed and no finding may remain, else `archive.not_completed` naming the reasons.
3. Destination: the destination of an existing `plan-archive.json` intent, else `sinsekvo/archive/<local date of at>-<plan-id>`. The local date matches OpenSpec's own archive names (probe) and the dates `list` shows.
4. Checks before anything is written: the plan directory is not a symbolic link; `sinsekvo/archive/` exists (created if absent) on the same device as `plans/`; the destination does not exist; no other `archive/*-<plan-id>` exists (`archive.collision`). With these, the later rename can fail only through a crash.
5. Intent `intents/plan-archive.json` (operation `archive-plan`; `preOperation`: source, destination, and the SHA-256 of every file of the plan directory), adopted when it already exists with the same file digests.
6. Transition `plan.archived`: status `archived`, `archive` = path and time. State, then event.
7. `os.rename(source, destination)`: atomic on one filesystem, so the directory is never half moved. Then compare the destination with the intent's file digests.

Order follows the repository's convention: intent, state, event, then the file change. Recovery (`archive.pending`): intent or archived state, source present, destination absent → continue at the first missing step; destination present, source absent → finish the state if needed; both present → `archive.collision`.

Without runtime state (a clone): steps 2 to 4 with the durable evidence of "Verified completion", then the rename alone. There is no state to mark; the plan is archived by its location.

Automatic policy: `_accept_plan` calls `archive_plan` after `record_plan_completion` when `execution.archive_plan_automatically` is true; it runs under the run's lock and mutex. `run next` loads the state first and answers `completed` with `archivePath` for an archived plan without validating the moved directory. `run release` needs only the state. A completed plan under an enabled policy that is not archived (a crash, or the policy enabled later) is `archive.policy_pending` and is archived by the next recovery or `run start`.

"Apply never reopens it": `run start` answers terminally, `plan approve` refuses with `plan.archived`, `run transition` refuses like a completed plan.

- *Alternative: move first, then record.* Rejected: the repository's order is intent, state, event, file; with the intent either order recovers.
- *Alternative: copy and delete across filesystems.* Rejected: it is not atomic and could leave two partial copies.
- *Alternative: UTC date in the directory name.* Rejected: upstream uses the local date, and a plan archived in the evening would carry tomorrow's date in the listing's terms.

### D17. Additions to the runtime records

All additive; schema versions stay 1 because no release exists and no repository holds runtime state. New members are required in the file, like the existing ones.

| Record | Addition |
| --- | --- |
| lock | `createdByPid`, `owner.pid` |
| state | status `archived`; `archive` (`path`, `archivedAt`) or null |
| run record | `assetsDigest`, `acknowledgedProvenance`; end reason `interrupted` |
| attempt | result `interrupted` |
| transition and event types | `run.interrupted`, `state.reconstructed`, `plan.archived` |
| intent | operation `archive-plan`, file `plan-archive.json` |

### D18. Exit and error codes

| Exit | New codes |
| --- | --- |
| 2 | `owner.pid_not_found`, `run.token_missing`, `plan.not_found` for `status`, `run reconcile`, `run recover`, `run start` and `archive` |
| 3 | every `resolve` finding raised by `run start` (first finding's code), `events.inconsistent`, `provenance.changed`, `archive.not_completed`, `archive.collision`, `archive.content_changed`, `plan.archived` |
| 5 | `lock.ownership_ambiguous`, `lock.abandoned`; `lock.held` now means a live owner |
| 6 | unchanged; `run recover` invalidates like the other commands |

`run reconcile`, `status` and `list` exit 0 with findings.

### D19. Tests

- **Owner process.** `SimulatedAgent` starts a sleeping child process as its session, passes it as `--owner-pid`, and `end_session()` kills and reaps it; `new_session()` gives an agent with a new owner. `tests/fixtures/engine.py::start` passes the test process's own ID, so existing scenarios keep a live owner and their `lock.held` assertions stay true.
- **Interruption around upstream operations.** Behaviors `interrupt-before` and `interrupt-after` end the session after the `started` transition, before or after the worker's operation. The simulated workers continue unfinished work like real ones: Propose reuses an existing change, Apply does nothing when every task is checked.
- **Crashes between writes.** `tests/fixtures/crash.py` is a launcher run in a subprocess: it wraps one named function (`module:attribute`), calls `os._exit(137)` before or after its n-th call, and then runs the real CLI. Nothing is cleaned up, as after `SIGKILL`, and the production code holds no test hook. Matrix (each case followed by a new session's `run start` and a drive to completion):

| Command | Writes in order | Kill points |
| --- | --- | --- |
| `run start` | lock, state, event | after each |
| `started` of Propose, Apply, Archive | intent, state, event | after each |
| `passed` of a stage | state, event | after state |
| item completion | completion intent, state, event, checkbox | after each |
| final acceptance | final intent, state, event, completion record (, archive) | after each |
| `run pause` / `run release` | state, event, lock removal | after state, after event |
| approval invalidation | state, event, lock removal | after state, after event |
| `archive` | intent, state, event, rename | after each |

Assertions after each: the plan completes; the agent's own OpenSpec log shows each change created once and archived once; no completed item has a new attempt; `events.jsonl` has exactly the revisions 1..n once each; every box is checked.

- **Tables.** `tests/integration/test_recovery_table.py` and `test_apply_table.py` hold one named test per row of sections 9.4 and 6.3.1.
- **Read-only views.** A helper snapshots content and `st_mtime_ns` of every file under the repository; `status`, `list`, `list --json` and `run reconcile` are run during an active run and the snapshots must be equal.
- **Listing.** `timefmt` and the row formatter are unit-tested with an injected clock and timezone; CLI tests set `TZ` and `PYTHONIOENCODING` for the subprocess and write timestamps relative to the real clock.
- **Locks.** A multiprocess test starts several takeovers of one inactive lock and expects exactly one winner.

### D20. Existing behavior and tests that change

- `run start` with an active run and no lock now continues; the tests of "Interrupted run without lock" are replaced by those of "Interrupted run is continued".
- A competing start against a lock without an owner process now gets `lock.ownership_ambiguous`. Tests that mean a live competitor get an owner process (D19); tests of the ambiguous case are new.
- `run start` on a completed plan no longer runs preflight.
- `sinsekvo list` is no longer the example of an unknown command; the test uses `sinsekvo update`.
- Constructions of `LockRecord`, `PlanState` and `RunRecord` in fixtures gain the new members.

### D21. `CLAUDE.md`

A section "Recovery conventions": reconciliation is the only place that compares records with the repository, and `status`, `list` and `run reconcile` never write; a new finding needs a code in `reconcile/findings.py` and a test; a repair reuses the engine's own operation; mutating paths load the state with `load_for_update`; the lock file is changed or removed only inside `lock_guard`, and a lock is taken over only through `take_over`; the owner process of a run is named by the caller, never guessed. The execution conventions are corrected where this change widens them (reconstruction also builds a state; `execution/plan_archive.py` renames the plan directory).

### D22. Decisions made during implementation

- **Ownership without a state.** Validation needs the plan's owned change IDs, or its own archived changes look like collisions. When `state.json` is missing, `observe` takes them from evidence: the change IDs named by the plan's intent records, and every change ID of the plan when `metadata.json` holds a completion record. A plan without either owns nothing, so a collision of a never-approved plan is still reported.
- **Blocked items.** A persisted `blocked` item is classified `blocked`; its blocker already explains the state of its change, so only `item.active_and_archived` and `item.archive_ambiguous` are reported for it. This keeps item 003's `run.blocked` answer for an Archive gate failure after the archive took place.
- **Light archive matching.** At light depth (`list`) archive matching checks ownership, the sanctioned intent and the verification evidence file, but not the Archive gate, which hashes files and starts Git.
- **A plan moved without its state.** When the plan directory is already in `sinsekvo/archive/` and the state is not `archived`, the finding is `archive.pending` with the action `repair`; the repair records `plan.archived` with the recorded or found path.
- **`--take-over-lock` naming another lock** is refused with the conflict code of the current lock's verdict (`lock.held`, `lock.abandoned` or `lock.ownership_ambiguous`), and the message names both IDs.
- **`run recover --run-id` without a token** exits 2 with `run.token_missing`.
- **Archive content check.** After the rename the destination is compared with the intent's file digests; a difference (a file edited between the intent and the move) is reported as `archive.content_changed` (exit 3). The move has happened by then, so nothing is rolled back.
- **Accepted content edited after completion** (found in review). A completed or archived plan whose plan digest differs from its approval is never invalidated: the finding `approval.digest_mismatch` gets the action `resolve`, recovery skips the invalidation, `archive` refuses, and `run start` still answers the terminal result.
- **State mutex after a takeover** (found in review). `run start`, `run recover` and the terminal repairs of `run start` hold the plan's state mutex (`plan_mutex`) while they repair and write, so a `run transition` of the former run that passed its ownership check before the takeover finishes first; afterwards it fails its own check.
- **Same session after a killed `run start`** (found in review). A run lock owned by the caller's own `--owner-pid` whose creating `run start` has exited is `ambiguous` to that caller (its token may never have been printed), so `--take-over-lock` resolves it; the lock stays `live` to every other caller.
- **What blocks an archive.** Only findings with the action `resolve` or `review` and the discrepancies of items, checkboxes and the completion record block `archive`; lock, run and provenance findings do not, so the automatic policy also works for a run without an owner process.
- **Crash launcher targets.** Kill points are named by the attribute a module looks up at call time: `persistence.state:save_state` and `:append_event` (every state and event write), `persistence.intents:create_exclusive_bytes`, `persistence.lock:create_exclusive_bytes`, `plans.completion:atomic_write_bytes`, `plans.metadata:atomic_write_bytes` and `os:rename`, which `Path.rename` calls.

## Risks / Trade-offs

- **[A reused process ID keeps an abandoned lock "live"]** → the lock stays and the caller is told who holds it; removing the file by hand resolves it, after which D3 continues. Comparing process start times needs `ps` or `/proc` and is left for later; the error never runs in the unsafe direction.
- **[A run without `--owner-pid` needs `--take-over-lock` after every interruption]** → correct by design: liveness is not guessed. Item 006's skill passes `$PPID`; the probe shows that it names the session.
- **[Containers sharing one repository and one host name]** → process IDs of another PID namespace look gone. Out of MVP scope (specification 2.2: local, single repository); noted for documentation in item 007.
- **[An intent record that no longer matches blocks until a human removes it]** → needs a crash in the few instructions between intent and state plus a change of the repository before the retry; the error names the file.
- **[Reconstruction loses attempts and budgets of unfinished items]** → stated in the transition data; the gates still protect every stage, and completed items are never repeated.
- **[The asset digest depends on item 005 keeping the manifest byte-stable]** → recorded in the proposal's impact for item 005; a moving manifest would only ask for acknowledgements, never skip one.
- **[`list` cost grows with the number of plans, including archived ones, through collision checks]** → the shared cache makes it linear; light depth reads no evidence.
- **[A plan ID reused after its plan was archived in another clone]** → not detected by validation; `archive` then stops with `archive.collision`.
- **[State-first archive leaves `archived` recorded while the directory is still in `plans/` after a crash]** → every failure that is not a crash is checked before the state is written; the pending move is a `repair` finding and `list` shows the plan with `archive pending`.

## Migration Plan

No released version exists and no repository holds runtime state. Rolling back is reverting the commit; runtime files are machine-local and ignored by Git.

## Open Questions

None.

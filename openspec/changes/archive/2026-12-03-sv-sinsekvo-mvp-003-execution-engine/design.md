# Design

## Context

See `proposal.md` for motivation. The governing document is `docs/sinsekvo-specification-v0.5.md` (below: "the specification"); this change is item 003 of `plan.md`. The requirements are in this change's `specs/`; this document explains how they are met and records every decision the specification leaves open.

What items 001 and 002 delivered and this change builds on:

- `errors.py`: `BlockedError` (3), `IncompatibleEnvironmentError` (4), `LockConflictError` (5) and `ApprovalMismatchError` (6) exist but have no raisers yet. `output.py`: `emit_json`, `diagnostic`, `@command_errors`.
- `core/`: `atomic_write_bytes`, `utc_now`/`format_timestamp`, `sha256_digest`, `run_command` (argument arrays only), `ProjectLayout` (`runtime_dir` is `sinsekvo/.runtime`), identifier and path validation.
- `config.py`: `LoadedConfig` with `digest`; `execution.max_attempts_per_stage` (default 2), `stop_on_failure`, `allow_dirty_worktree`, `archive_plan_automatically`; `verification.item_checks` and `final_checks` as argument arrays. `agents/router.py`: `resolve_routes` gives worker, model and effort per `Stage`.
- `diagnostics/`: `run_checks(context, default_checks())`, findings with severity; `doctor` exits 4 on errors.
- `openspec/adapter.py`: read-only `list_changes`, `change_status` (`applyRequires`, artifact states), `apply_progress` (task counts), `validate_change` (strict). `openspec/inspect.py`: `active_changes`, `archived_changes`, `find_archives`, `base_capabilities`, all from disk.
- `plans/`: `validate_plan(layout, plan_id, openspec_dir=, owned_change_ids=)` returns a `PlanDocument` and an `ApprovalDigest`; `write_marker` changes one byte and refuses when the file changed since validation; `metadata.py` has `record_completion` (write-once). Item 002 left two hooks for this item: `owned_change_ids` and wrapping `plan record` in the lock.

Facts about the real OpenSpec 2.2.0, probed on 2026-12-03 in a scratch repository:

| Probe | Observation |
| --- | --- |
| `openspec new change <id>` | creates `openspec/changes/<id>/.openspec.yaml` with `schema: spec-driven` and `created: <date>` and nothing else |
| `openspec archive <id> --yes --json` | moves the change directory byte for byte to `archive/YYYY-MM-DD-<id>/`; prints `{"archive": {"change", "archivedAs", "path", "specsUpdated", "totals": {"added", "modified", "removed", "renamed"}}, "root"}` |
| archive with unchecked tasks | succeeds without complaint under `--yes`: Sinsekvo's own gates are the only protection |
| merge result | a new capability gets `# <cap> Specification`, a `TBD` Purpose and `## Requirements`; ADDED blocks are appended, MODIFIED blocks replaced in place, REMOVED blocks deleted, RENAMED headers changed in place; requirement bodies, including trailing whitespace, are copied verbatim |
| delta already merged by sync | archive does not add the requirement a second time (`added: 0`) |
| `skip_specs: true` in `.openspec.yaml` | status reports `specs` as `skipped` and `isComplete` true; strict validation is valid with one `INFO` issue; archive prints `specsUpdated: false` |
| design not written | status reports `design` as `ready` and `isComplete` false, while `applyRequires` is `["tasks"]` and `tasks` is `done` |
| archive of a missing change with `--json` | exit code 1 with `"archive": null` and a `status` error entry `archive_change_not_found` |

## Goals / Non-Goals

**Goals:**

- Every persisted record is designed for item 004 to reconcile: state is authoritative, each event can be regenerated from the state, and every mutating upstream step has an intent record written before it.
- The CLI decides deterministically and only from files and read-only OpenSpec and Git queries; it never calls a model, never runs a mutating OpenSpec or Git command, and never rolls anything back.
- One code path per rule: approval comparison, ownership, budgets and gates each live in one function that every command calls.

**Non-Goals:**

- Recovery of anything a crash leaves behind (interrupted runs, a missing event, a missing checkmark, an abandoned lock): item 004. This change refuses or blocks in those situations and leaves the records 004 needs.
- Acknowledging a changed routing configuration across runs, staleness of generated agent definitions and the skill version in provenance: items 004 and 005.
- Running verification checks. The Verify worker runs them; the CLI checks the evidence.

## Decisions

### D1. Module layout

```
src/sinsekvo/
  persistence/
    runtime.py      RuntimePaths: plan runtime dir, state, events, evidence, intents, mutex, lock
    state.py        Pydantic models of state.json, load (strict, versioned), save (atomic)
    events.py       event model, append (one write + fsync), read
    intents.py      intent record model, write-once
    lock.py         repository lock (acquire, verify, heartbeat, release), state mutex
  execution/
    approval.py     plan approve, item definition digest, immutability, invalidation
    session.py      run start, heartbeat, pause, release
    dispatch.py     run next selection, run context
    transitions.py  edges, budgets, failure policy, provenance, persistence of a transition
    gates.py        entry and exit gate of every stage
    completion.py   item completion and final acceptance
    worktree.py     read-only Git: work tree test, status, file listing
    provenance.py   observed-versus-requested comparison
    plan_access.py  load + validate plan with owned change IDs, compare approval
  verification/
    evidence.py     evidence schema, containment, loading
    fingerprint.py  fingerprint v1, comparison by part
  openspec/
    deltas.py       delta spec parsing, skip_specs, spec update confirmation
```

`cli.py` registers `plan approve` and the `run` group and stays a thin layer: parse options, call one service function, print. The section 15 layout names `execution/`, `persistence/` and `verification/`; the split above follows it. The rule of `CLAUDE.md` that all OpenSpec knowledge lives in `src/sinsekvo/openspec/` holds: the delta format is OpenSpec knowledge, so its parser is there.

- *Alternative: one `engine.py`.* Rejected: locking, state, gates and evidence change for different reasons and are tested separately.

### D2. State document

`state.json` (members in this order; camelCase like the section 9.2 example and `metadata.json`):

```json
{
  "schemaVersion": 1,
  "planId": "demo",
  "stateRevision": 12,
  "lastTransition": {"id": "<uuid>", "type": "stage.passed", "at": "...", "runId": "<uuid>", "itemId": "001", "data": {}},
  "status": "running",
  "createdAt": "...", "updatedAt": "...", "completedAt": null,
  "approval": {"planRevision": 1, "digest": "sha256:...", "algorithm": "sha256", "digestVersion": 1, "approvedAt": "..."},
  "approvals": [ {"planRevision": 1, "digest": "...", "algorithm": "sha256", "digestVersion": 1, "approvedAt": "..."} ],
  "baseline": {"recordedAt": "...", "clean": false, "approvedBy": "flag", "entries": [{"status": " M", "path": "src/app.py"}]},
  "run": {"runId": "<uuid>", "startedAt": "...", "configDigest": "sha256:...", "routing": {"explore": {"worker": "...", "model": "fable", "effort": "high"}, "...": {}}},
  "runs": [ {"runId": "...", "startedAt": "...", "endedAt": null, "endReason": null, "configDigest": "...", "routing": {}} ],
  "items": {
    "001": {
      "status": "running", "stage": "verify", "changeId": "sv-demo-001-step", "changeOwned": true,
      "attempts": [ {"stage": "explore", "number": 1, "runId": "...", "approvalDigest": "...", "startedAt": "...", "finishedAt": "...",
                     "result": "passed", "reason": null, "evidence": {"path": "...", "digest": "sha256:..."}, "intent": null,
                     "provenance": {"worker": "...", "requestedModel": "fable", "requestedEffort": "high",
                                    "observedModel": "unknown", "observedEffort": "unknown", "configDigest": "sha256:..."}} ],
      "checkpoints": {"explore": {"attempt": 1, "at": "...", "evidence": {"path": "...", "digest": "..."}}},
      "verification": null,
      "blocker": null,
      "archivePath": null, "completedAt": null, "definitionDigest": null
    }
  },
  "final": {"status": "pending", "stage": "verify", "attempts": [], "checkpoints": {}, "blocker": null}
}
```

- `items` is keyed by item ID; order comes from the plan, never from the JSON object.
- `verification` is `{"attempt", "evidence": {"path", "digest"}, "fingerprint"}` of the current passed Verify; it is null whenever no fresh verification exists.
- `blocker` is `{"stage", "code", "message", "at", "approvalDigest"}`.
- `runs` holds every run; `run` is the active one or null. Ending a run fills `endedAt` and `endReason` (`paused`, `released`, `approval-invalidated`).
- Models are strict Pydantic v2 with `extra="forbid"`, like `metadata.py`; loading rejects an unknown `schemaVersion` before full validation so the message is specific.

Every state change is one *transition*: build the new state from the old one with `stateRevision + 1`, a new transition ID and `lastTransition`, write it with `atomic_write_bytes`, then append the event. A command that writes several things orders them as intent record, state, event, then any plan or metadata file. The state comes first because it is authoritative (section 9.3); `lastTransition` lets item 004 regenerate an event that a crash lost.

- *Alternative: event sourcing (state derived from the log).* Rejected: the specification makes the state authoritative and the log reconcilable, and replaying a log on every read slows plans with hundreds of items.

### D3. Events and intents

`events.jsonl`: one line per transition, written with a single `write` of the complete line, then `flush` and `fsync`. Members: `schemaVersion`, `eventId` (UUID4), `type`, `planId`, `stateRevision`, `transitionId`, `at`, `runId`, `itemId` (null for plan-level and final-stage events), `data`. Event types:

| Type | Recorded by |
| --- | --- |
| `plan.approved` | `plan approve` (data: previous digest, plan revision, items added and removed) |
| `approval.invalidated` | `run start` or `run transition` finding a digest mismatch |
| `run.started`, `run.paused`, `run.released` | session commands (`run.started` data: routing, configuration digest, baseline, resumed targets) |
| `stage.started`, `stage.passed`, `stage.failed`, `stage.blocked` | `run transition` (data: target, stage, attempt, reason, next stage) |
| `verification.stale` | Archive start with a stale fingerprint |
| `item.completed` | Archive passed |
| `plan.completed` | final stage passed |

Intent records: `intents/item-<item-id>-<stage>-<attempt>.json` for stage intents, `intents/item-<item-id>-complete.json` and `intents/final-complete.json`. Item files carry the `item-` prefix because `final` is itself a valid item ID; without it an item named `final` and the final stage would share file names. Content: `schemaVersion`, `intentId`, `operation`, `planId`, `planDigest`, `itemId`, `changeId`, `stage`, `attempt`, `runId`, `recordedAt`, `preOperation`. Written exclusively (complete content in a temporary file, then `os.link`, like the lock), refused when present with code `intent.exists` (exit 3), so an intent is never overwritten.

| Operation | Written at | `preOperation` |
| --- | --- | --- |
| `create-change` | Propose `started` | whether the change is active, its existing archives |
| `implement-change` | Apply `started` | task counts of the change |
| `archive-change` | Archive `started` | active change names, all archive directory names, verified fingerprint, verification evidence |
| `complete-item` | Archive `passed`, before the state | archive path, verification evidence, marker offset, whether the box was already checked |
| `record-completion` | final `passed`, before the state | final evidence, digest of `report.md` |

Explore and Verify do not mutate the repository or OpenSpec (Verify writes only evidence), so they get no intent. That follows "intent before a mutating upstream operation" literally and keeps the intent directory meaningful for reconciliation.

### D4. The repository lock and the state mutex

Two mechanisms make up the common lock protocol:

1. **Repository lock** `sinsekvo/.runtime/repository.lock`: proves ownership across processes. Acquisition writes the complete JSON to a temporary file in `.runtime/`, `fsync`s it and calls `os.link(temporary, lock)`; `FileExistsError` means held. `link` is atomic on Linux and macOS and the lock never exists half-written. The temporary file is always removed. Content: `schemaVersion`, `lockId`, `kind` (`run` or `command`), `planId`, `command`, `runId` and `tokenDigest` (run locks only), `owner` (`host`, `user`), `acquiredAt`, `heartbeatAt`. An unreadable or malformed lock counts as held by an unknown owner and is never removed.
2. **State mutex** `sinsekvo/.runtime/<plan-id>/state.mutex`: an `fcntl.flock` on a persistent empty file, taken by `run transition`, `run heartbeat`, `run pause` and `run release` for their whole duration, polling with `LOCK_NB` every 50 ms for up to 30 seconds before failing with `lock.busy` (exit 5). It serializes the commands of one run, which all present the same token. The kernel releases it when a process dies, so it can never be left behind. The file is created with the runtime store at first approval, so taking the mutex never writes anything and a refused transition leaves the runtime directory byte-identical.

`plan approve`, `plan record` and `run start` take the repository lock exclusively, so they never race with each other or with a run and do not need the mutex. Command locks are released in a `finally` block after checking that the file still carries their `lockId`. Run locks persist until `run pause`, `run release` or approval invalidation removes them.

Run token: `secrets.token_urlsafe(32)`, returned once by `run start`; the lock stores only `sha256:<hex>` of it, compared with `hmac.compare_digest`. Every run command takes `--run-id` and `--run-token` (Typer `envvar="SINSEKVO_RUN_TOKEN"`). A mismatch of either, or no lock, is `lock.not_owner` (exit 5), checked before anything else is read.

Heartbeat rewrites the lock with `atomic_write_bytes` (rename over the existing file), so the path exists continuously and a competing `link` keeps failing. Heartbeats change no state and no event (section 10.1: heartbeats do not move activity time).

Initialization: the lock needs `sinsekvo/.runtime/`. A command never creates that directory; without it the command fails with `project.not_initialized` (exit 4). This is why `plan record` now needs `sinsekvo init`; its existing tests move to an initialized repository.

- *Alternative: `fcntl` lock as the repository lock.* Rejected: a run spans many short CLI processes, so ownership must outlive each process (section 9.3).
- *Alternative: `O_CREAT | O_EXCL` on the lock path.* Rejected: a reader could see the file empty before its content is written; `link` publishes complete content.
- *Alternative: store the token in clear text.* Rejected: anything that reads the runtime directory could then act as the run; a digest costs nothing.
- *Alternative: a repository-wide mutex file.* Rejected: it would be created on first use by `plan record`, which must create no file besides `metadata.json`; plan runtime directories exist only for approved plans, so the mutex lives there.

### D5. Status model

Plan `status` in the state: `approved` (approval recorded, no active run), `running` (a run holds the lock), `paused` (run ended cooperatively), `blocked` (an item or the final stage is blocked), `completed`, `proposed` (approval invalidated). `exploring` and `archived` belong to plans without runtime state and to item 004.

| From | Event | To |
| --- | --- | --- |
| none / `proposed` / `paused` / `approved` / `blocked` | `plan approve` with a new digest | `approved` (a blocked item stays blocked at item level) |
| `approved` / `paused` / `blocked` (resumable) | `run start` | `running` |
| `running` | a target becomes blocked | `blocked` (run stays active until released) |
| `running` | `run pause` / `run release` | `paused` |
| `blocked` / `completed` / `proposed` | `run pause` / `run release` | unchanged |
| any but `completed` | digest mismatch in `run start` / `run transition` | `proposed`, run ended, lock removed |
| `running` | final stage passed | `completed` |

Item `status`/`stage`: `pending/explore` until the first attempt; `running/<stage>` while working; `blocked/<stage>` keeps the failing stage; `completed/done`.

### D6. Approval

`plan approve` sequence: validate plan ID, require `.runtime/`, take the command lock, load the state (may be absent), refuse a `completed` plan, validate the plan with the owned change IDs, compare `--digest` (normalized to `sha256:<hex>`), check immutability, then either do nothing (same digest as the current approval) or write the state and the event and create `evidence/`, `intents/` and `state.mutex` on first approval. A state that records an active run (`run` set) while the command lock could be taken is an interrupted run; approval refuses it with `run.interrupted` (3) rather than approving over an ambiguous owner.

Immutability uses an item definition digest: SHA-256 over `b"sinsekvo item definition v1\n"` followed by the canonical JSON (sorted keys, no whitespace, UTF-8) of `id`, `title`, `changeId`, `dependsOn`, `criteria` and `prompt`. It is stored on completion. At approval every completed item must exist with an equal definition digest (`approval.completed_item_changed`), and every item with at least one attempt must exist with the same change ID (`approval.started_item_changed`). The title is included because section 9.1 makes completed items "and their identity" immutable.

Item records are synchronized with the approved plan: new items are added as `pending/explore`, items without attempts that left the plan are dropped. Items with attempts can never leave (previous rule). New items must come after every item that has an attempt or is completed (`approval.item_before_started`, 2): otherwise `run next`, which offers the first open item in document order, would start the new item while the earlier one is still in progress and two owned changes would be active at once.

Invalidation (`execution/approval.py::invalidate`) is one function used by `run start` and `run transition`: transition `approval.invalidated`, `approval` null, `approvals` kept, status `proposed`, `run` ended with `approval-invalidated`, then the run lock is removed and `ApprovalMismatchError` raised (exit 6). It ends the run because otherwise the held lock would make the required re-approval impossible. `run next` and `run context` only read; they refuse with 6 and write nothing.

A plan that is invalid (exit 2) is not invalidated: the author may restore the approved bytes. A digest can only be compared for a valid plan.

- *Alternative: bind approval to the plan revision number.* Rejected: item 002 decided that the digest, not the revision, is what an approval binds to; the revision only must not decrease (`approval.revision_regressed`).

### D7. Run start

Order (each failure after step 3 releases the lock it took):

1. Locate the plan directory; require `.runtime/`.
2. Preflight: `run_checks` with `DoctorContext(purpose="execution")` over `default_checks()`; any error finding → `preflight.failed` (exit 4), findings on stderr. Nothing is locked yet, so a broken environment never leaves a lock.
3. Acquire the run lock with a new run ID and token.
4. Load the state. Absent → `approval.missing` (6). `completed` → print the completion (`resumed` false, nothing written). Both are also checked once before step 3, read-only, so a never-approved or completed plan never even creates a lock file. `run` set → `run.interrupted` (3), because the lock of that run is gone and ownership is ambiguous (section 9.3); item 004 resolves it.
5. Validate the plan with owned change IDs (exit 2 on errors), compare the digest with the approval (invalidate, exit 6).
6. First start only (`baseline` null): dirty-worktree rule (D8).
7. Blocked plan: resume each blocked target whose budget allows (D11); none → `run.blocked` (3).
8. Transition `run.started`: `run` and `runs` entry with routing snapshot and configuration digest, status `running`.

The routing snapshot is `resolve_routes(loaded)` of the configuration at start, with its digest. `run next` reports workers and models from it, attempts record it, and `started` refuses with `config.changed_during_run` (3, nothing written) when the configuration digest no longer equals the snapshot. A changed configuration therefore needs a new run, and item 004 adds the explicit acknowledgement for continuing under changed routing. Each `runs` entry keeps its own snapshot, so earlier provenance is never rewritten.

### D8. Dirty worktree and Git

`execution/worktree.py` runs only:

- `git rev-parse --is-inside-work-tree` (work tree test),
- `git status --porcelain=v1 -z --untracked-files=all -- . ':(exclude)sinsekvo/plans/<plan-id>' ':(exclude)sinsekvo/.runtime'` (from the repository root, so pathspecs are relative to it),
- `git ls-files -z --cached --others --exclude-standard` (fingerprint, D13),

each through `run_command` with `GIT_OPTIONAL_LOCKS=0`, so `git status` does not refresh and write the index. A test asserts these are the only Git argument lists the package constructs, and the end-to-end test logs every Git invocation through a wrapper on `PATH` (D19).

The plan's own directory is excluded because the reviewed plan files are approved input that is often not committed yet, and the runtime directory because it is Sinsekvo's own (normally ignored). Porcelain v1 with `-z` gives `XY path` entries, with a second path for renames; the baseline stores status and path.

Flag: `--approve-baseline` (section 10 names none). Rationale: section 12 says "explicitly approved after recording a baseline"; the flag names exactly that act, and the recorded `approvedBy` (`flag` or `config`) shows which permission applied. `execution.allow_dirty_worktree: true` is the standing permission and records `config`. The rule applies only while `baseline` is null, that is at the first start; afterwards owned changes are expected (section 12) and item 004 reconciles them.

Execution requires Git: the dirty-worktree rule and the fingerprint are defined on Git's view of the tree. The new doctor check `repository.git` (D18) reports it.

### D9. `run next`

Read-only; no mutex, no lock. Checks: run ID equals the lock's run (`lock.not_owner`, 5) and the approval matches (6). Selection:

1. Checkbox reconciliation: each completed item must be checked in the current `plan.md`, otherwise `blocked` with `plan.checkbox_missing` (item 004 restores it). Checked items that are not completed are reported in `drift` and do not change selection.
2. The first item in document order that is not completed. If it is blocked: `blocked` disposition. If a dependency is not completed (impossible for a valid plan processed in order, kept as a guard): `blocked` with `dependency.incomplete`.
3. All items completed: the final stage, unless it is completed (`completed` disposition) or blocked (`blocked`).

A `stage` disposition carries `target`, `itemId`, `changeId`, `stage`, `attempt` (the open attempt's number, or the next number), `attemptOpen`, `worker`, `model`, `effort` and `stateRevision`. Exit code 0 for every disposition: the JSON is the answer, and exit code 3 is kept for refusals.

### D10. `run context`

Read-only, no lock (section 10 gives it no run ID). It requires a matching approval, because the context is approved content. Members: `planId`, `target`, `itemId`, `title`, `changeId`, `dependsOn`, `stage`, `attempt`, `planPath`, `prompt` (exact; null for final), `criteria` (item criteria; plan criteria for final), `initiative` (`title`, `goal`, `criteria`, `revision`, `approvedDigest`, `proposalPath` or null), `priorOutcomes` (completed items in order with change ID, archive path, verification evidence path), `checks` (`item_checks` or `final_checks` as arrays), `evidencePath` (`sinsekvo/.runtime/<plan-id>/evidence/item-<item-id>-<stage>-<attempt>.json`, or `final-verify-<attempt>.json`; the prefix as for intents, D3), `fingerprint` (Verify and final only, D13), `failedVerification` (path of the last failed Verify evidence when the item is back in Apply), and `reportPath` (final only).

Only digest inputs are presented as approved context (item 002 D11): `proposal.md` is named, `exploration.md` is not.

### D11. Transitions, budgets and the failure policy

`--outcome` takes `started`, `passed`, `failed` or `blocked`. Opening an attempt is its own transition because:

- intent must be recorded before a worker's upstream operation (section 9.3), and the CLI does not run those operations itself; `started` is the moment before delegation;
- `status` (item 004) must be able to show `RUNNING / APPLY` and reconcile a crash inside a stage;
- the attempt's start time and routing are known only then.

`run next` is kept read-only so that it can be repeated freely.

Command sequence: take the mutex, check ownership (5), expected revision (`state.stale_revision`, 5), load and validate the plan with owned changes (2), compare the approval (invalidate, 6), validate `--final`/item and the edge (`transition.invalid`, 2), load evidence (2), then run the stage logic.

Edges:

| Outcome | Precondition | Effect when the gate holds | Effect when the gate fails |
| --- | --- | --- | --- |
| `started` | stage equals current stage; no open attempt; target is what `run next` would offer; budget left; configuration unchanged | intent (Propose, Apply, Archive), attempt opened, item `running` | entry gates block the item (`gate.change_missing`) or, for Archive freshness, move it back to `verify` (D12); exit 3 |
| `passed` | open attempt; evidence valid | attempt `passed`, checkpoint, next stage; Archive → completion (D15); final → acceptance (D16) | attempt `failed` with the gate code, then the failure rule; exit 3 |
| `failed` | open attempt | attempt `failed`, failure rule | — |
| `blocked` | open attempt | attempt `blocked`, target `blocked` | — |

Budget: the attempts of a target's stage whose `approvalDigest` equals the current approval digest. `started` needs fewer than `max_attempts_per_stage`. Failure rule after a failed attempt: if the budget still allows another attempt, the target stays `running` at the same stage; otherwise it is blocked with `attempts.exhausted`. Exceptions:

- A `failed` Verify outcome (repairable findings) moves the item back to `apply`, invalidating `verification`, when both the Verify and the Apply budgets allow another attempt; otherwise it blocks at `verify` with `attempts.exhausted`.
- A failed Verify gate (insufficient evidence for the claimed pass) keeps the item at `verify`: the defect is in the evidence, not the implementation.
- An Archive gate failure blocks at once: the upstream archive has happened and cannot be retried.
- A final-stage failure blocks at once (section 13.2: "remains blocked if final checks fail").

Counting budgets under the current approval answers how blocked work can ever continue. Re-invoking Apply never resets anything (section 6.3.1), but a revised and re-approved plan is a human decision on the blocker and opens a new budget. The attempt records themselves are never removed. `run start` resumes a blocked target when its stage has budget left and, for a Verify block with `attempts.exhausted`, Apply has budget too. Two kinds of blocker are never resumed under the approval they occurred under, because retrying cannot resolve them and section 4.3 requires a mismatch to block until resolved: `provenance.mismatch`, and Archive gate failures after the upstream archive took place (`gate.archive_ambiguous`, `gate.archive_content_changed`, `gate.unrelated_change_touched`, `gate.specs_unconfirmed`, `gate.inputs_changed`). A revised and re-approved plan is the recorded human decision that lets them continue. A `started` transition takes no evidence (`transition.invalid`).

Provenance (`execution/provenance.py`): the closing transition takes `--observed-model` and `--observed-effort`; an omitted value is recorded as the literal `unknown`. A known observed value must equal the requested one; for the model, `claude-<alias>-<anything>` also matches the requested alias `<alias>`, because Claude Code resolves aliases to dated identifiers and a host that exposes the resolved ID would otherwise always mismatch. A mismatch blocks the target with `provenance.mismatch` regardless of the outcome (section 4.3: "a detected mismatch blocks further execution").

Gate failures raise a `BlockedError` subclass after the state is persisted, so the JSON error carries the gate code; the caller reads the new revision from `run next`.

### D12. Stage gates

All gates run in `execution/gates.py` against the adapter and the disk, with the item's exact change ID.

| Stage | Entry (`started`) | Exit (`passed`) |
| --- | --- | --- |
| Explore | — | evidence kind `exploration`, `scopeConflicts` empty, no `critical`/`major` finding |
| Propose | change absent or owned; marks `changeOwned` (an unowned existing change already made the plan invalid) | change in `openspec list`; every artifact in `applyRequires` `done` or `skipped`; `validate --strict` valid; evidence kind `proposal` without blocking findings |
| Apply | owned change active, else blocked `gate.change_missing` | `instructions apply`: total ≥ 1 and remaining 0; evidence kind `implementation` without blocking findings |
| Verify | owned change active | evidence kind `verification`: no `critical`/`major` finding; D14 rules for checks, criteria and fingerprint; change still valid strictly and all tasks done |
| Archive | change active; `verification` present, made under the current approval (plan edits are outside the fingerprint, so a re-approved plan with new criteria or prompt needs a new verification); its evidence file digest unchanged; current fingerprint equals the verified one (else `verification.stale`: back to `verify`, no attempt, exit 3) | D15 |

`applyRequires` rather than `isComplete` decides Propose readiness: upstream lets the proposer skip `design.md` (status `ready`), and `applyRequires` is the upstream statement of what implementation needs. Strict validation still guards the deltas.

### D13. Fingerprint, version 1

Computed by `verification/fingerprint.py`:

```
u64(n)    = n as 8 bytes, unsigned, big-endian
entry     = u64(len(path)) + path + kind + u64(len(content)) + content
part(tag) = sha256(b"sinsekvo fingerprint v1 " + tag + b"\n" + u64(count) + entries sorted by path bytes)
kind      = b"f" regular file, b"x" executable file, b"l" symbolic link (content: target),
            b"m" missing (listed by Git but absent), b"s" directory (submodule; no content)
```

- `source`: paths from `git ls-files -z --cached --others --exclude-standard`, deduplicated, without those under `sinsekvo/` and the OpenSpec root. Tracked and untracked-but-not-ignored files are what a reviewer sees as the implementation. Ignored build output and test caches stay out, and so do the plan (checkbox ticks) and the runtime directory (evidence written after the fingerprint).
- `change`: every file under the change directory, paths relative to it. The archive moves the directory unchanged (probe), so the part computed from `archive/YYYY-MM-DD-<id>/` equals the one computed before; that is how an archive-only move does not invalidate verification.
- `specs`: a map from path under `openspec/specs/` to the file's SHA-256 (link targets hashed with a `link:` prefix). Per-file digests let the Archive gate compare untouched capabilities exactly while letting the touched ones change by the expected merge.

The fingerprint is an object `{"version": 1, "source": "sha256:...", "change": "sha256:..." | null, "specs": {...}}`. `run context` reports it for Verify; the verifier copies it into its evidence; the Verify gate recomputes it and requires equality. Files changed while the verifier worked are thereby caught (`gate.fingerprint_stale`), and the evidence is bound to the exact inputs it judged. Archive start recomputes and compares the whole object (D12). The Archive exit gate compares `source`, the archive's `change`, and the `specs` entries of capabilities outside the delta; touched capabilities go through spec confirmation (D14). Any difference is `gate.inputs_changed`.

- *Alternative: hash the whole tree outside `.git`.* Rejected: build output and dependency directories would make every verification stale.
- *Alternative: Git tree objects (`git write-tree`).* Rejected: it writes objects into the repository and ignores untracked files.

### D14. Evidence schema, version 1, and spec confirmation

Common members (all required, `extra="forbid"`): `schemaVersion` 1, `kind`, `planId`, `itemId` (null for final), `stage`, `attempt`, `outcome` (`passed`, `failed`, `blocked`), `summary` (non-blank), `findings` (`severity`, `message`, optional `file` as a relative path, optional `line` ≥ 1), `recordedAt` (canonical timestamp). Kind per stage: explore `exploration`, propose `proposal`, apply `implementation`, verify and final `verification`, archive `archive`.

```json
{
  "schemaVersion": 1, "kind": "verification", "planId": "demo", "itemId": "001",
  "stage": "verify", "attempt": 1, "outcome": "passed",
  "summary": "All criteria met.", "findings": [], "recordedAt": "2026-12-03T10:00:00Z",
  "checks": [{"argv": ["uv", "run", "pytest"], "exitCode": 0, "result": "passed",
              "startedAt": "...", "finishedAt": "..."}],
  "criteria": [{"criterion": "The item is done.", "result": "met",
                "evidence": ["uv run pytest: tests/test_item.py::test_done passed"]}],
  "fingerprint": {"version": 1, "source": "sha256:...", "change": "sha256:...", "specs": {}},
  "review": "The diff implements the prompt; no regressions found."
}
```

Exploration adds `scopeConflicts` and `references` (lists of texts). Schema rules: `result` is `passed` exactly when `exitCode` is 0; a `failed` verification needs at least one finding. Gate rules (D12), each with its code: no `critical`/`major` finding (`gate.blocking_findings`); at least one check and every configured check's argument array equal to some check's `argv` (`gate.checks_missing`); every check passed (`gate.checks_failed`); the multiset of `criterion` texts equal to the target's criteria (`gate.criteria_unmapped`); all `met` (`gate.criteria_unmet`); fingerprint equal (`gate.fingerprint_stale`). A `failed` outcome of an item's Verify must carry verification evidence (`evidence.invalid` otherwise), because the repairing Apply worker needs its findings; other `failed` and `blocked` outcomes may omit evidence. Checks are matched by exact argument arrays because configured checks are arrays (section 12) and anything looser would let a different command stand in.

Containment: the path (relative paths resolved against the repository root) is resolved and must be inside `sinsekvo/.runtime/<plan-id>/evidence/` (`evidence.outside_runtime`), a regular file of at most 1 MiB (`evidence.invalid`). The limit keeps a runaway log out of the state path; evidence is a summary, and section 13.2 forbids unfiltered command output in reports. The accepted file's digest goes into the attempt, and the Archive entry gate re-hashes the verification evidence so that editing it afterwards makes the verification stale.

Spec update confirmation (`openspec/deltas.py`), decided from the probes:

- Parsing: per `specs/<capability>/spec.md` of the archived change, a line scanner that tracks fenced blocks (``` and `~~~`) and recognizes `## ADDED|MODIFIED|REMOVED|RENAMED Requirements` and `### Requirement: <name>`. A block runs until the next `### ` or `## ` header outside a fence. RENAMED lines have the form ``- FROM: `### Requirement: A` `` and ``- TO: `### Requirement: B` ``. The parser is line-based like upstream's own; markdown-it stays confined to `plans/blocks.py`.
- Normalization of a body: strip trailing whitespace of every line, drop leading and trailing blank lines. The probes showed verbatim copies, so this only tolerates editors that trim whitespace.
- Confirmation: ADDED and MODIFIED: exactly one block with that name in the base spec, with an equal normalized body. REMOVED: no block with that name. RENAMED: no `FROM`, one `TO`. Missing base spec file for a capability with ADDED/MODIFIED/RENAMED: unconfirmed.
- State-based, not count-based: archive's `totals` are not read, so a delta synced before archive (the archive skill's "Sync now") confirms the same way as one merged by archive.
- No deltas: confirmed as not applicable only if the archived `.openspec.yaml` declares `skip_specs: true` (the upstream mechanism, section 7.1: never silently skip required deltas); otherwise unconfirmed.

### D15. Archive gate and item completion

Archive `passed` checks, in order, each with its code:

1. `gate.change_still_active`: the change ID is still in `openspec list`.
2. `gate.archive_missing` / `gate.archive_ambiguous`: `find_archives` must return exactly one directory, absent from the intent's archive list.
3. `gate.archive_content_changed`: the archive's `change` fingerprint part equals the verified one.
4. `gate.unrelated_change_touched`: the active changes other than ours equal those of the intent (none archived, removed or created), and the only new archive directory is ours (AC-11).
5. `gate.specs_unconfirmed`: D14 confirmation of the archive's delta.
6. `gate.inputs_changed`: D13 comparison.

Then completion, in this order: write `intents/<item>-complete.json`; transition `item.completed` (status `completed`, stage `done`, `archivePath`, `verification` kept as the accepted evidence, `definitionDigest`, `completedAt`, attempt closed); re-read and validate `plan.md` with owned changes and compare the approval digest (a mismatch invalidates, exit 6); `write_marker(document, item_id, checked=True)`, which refuses (`plan.changed_on_disk`, exit 3) if the file changed after the re-read. The revision and digest of the plan cannot change because `write_marker` changes one marker byte (item 002).

Crash windows this leaves for item 004, all detectable from the records: intent without state change (the archive happened, the state says Archive open); state `completed` without the checkmark; a missing event for the current revision (`lastTransition`).

- *Alternative: tick first, then persist.* Rejected by section 8.4: "Persist completion intent and evidence before updating the checkbox."

### D16. Final stage and acceptance

Addressing: `run transition <plan-id> --final --stage verify ...` and `run context <plan-id> --final`. Exactly one of an item ID or `--final` is required (exit 2 otherwise).

- *Alternative: a reserved item ID such as `final`.* Rejected: `final` is a valid item ID, so a plan could legitimately contain it; an invalid slug like `@final` would need special cases in identifier validation. A flag cannot collide with any plan.

The final stage has one stage, `verify`, with the routing snapshot's `verify` entry (worker `sinsekvo-verify`, verification model and effort; never Apply's), the checks `final_checks` and the plan-level criteria. Its evidence has `itemId` null and kind `verification`; its fingerprint has `change` null. The gate additionally requires `sinsekvo/plans/<plan-id>/report.md` as a regular file inside the plan directory (`gate.report_missing`); its content is authored by item 006's skill and is not a digest input.

On pass: `intents/final-complete.json`; transition `plan.completed` (final `completed`/`done`, status `completed`, `completedAt`); then `metadata.json` through `record_completion` with the same timestamp, the approval digest and version and `report.md`. Missing metadata is created first with `createdAt` equal to the completion time; item 002's `_open` becomes the public `open_metadata` for that. The state is written first because it is authoritative; metadata is the durable projection item 004 reconciles.

Final acceptance does not end the run: the run lock stays until the caller (item 006's Apply skill) runs `run release`, which keeps the status `completed`. Ending runs is the session commands' job only, so every run ends in the same, explicit way.

On failure: attempt recorded, final and plan `blocked`, nothing else changes; corrective items arrive through `plan approve`, which adds them as pending, and the new approval opens a new final budget (D11).

### D17. Configuration values

- `max_attempts_per_stage`: the budget of D11.
- `allow_dirty_worktree`: D8.
- `stop_on_failure`: execution is sequential and the next item never starts before the current one is archived (section 6.3, AC-07), so the only defined behavior is stopping. A value of `false` would silently mean nothing; the new check `execution.policy` reports it as an error, so doctor and preflight refuse it. This avoids changing item 001's configuration schema.
- `archive_plan_automatically`: plan archive is item 004; this item ignores the value.

### D18. Doctor checks and preflight purpose

`DoctorContext` gains `purpose: Literal["doctor", "execution"] = "doctor"`; `run_doctor` gains the parameter. Two checks are appended to `default_checks()`:

- `repository.git` (requires `repository.root`): runs `git rev-parse --is-inside-work-tree`; a missing executable or a non-work-tree is a `warning` for doctor and an `error` for execution. Doctor stays usable in a fresh OpenSpec repository without Git (item 007 runs `init` and `doctor` there), while execution refuses.
- `execution.policy` (requires `config.valid`): error when `stop_on_failure` is false.

Preflight is the same registry, as item 001 D11 planned.

### D19. Tests: fake OpenSpec, simulated agent, Git log

The fake OpenSpec gains, matching the probes:

- `new change <id>`: creates the directory with `.openspec.yaml` (`schema: spec-driven`, `created: <date>`); refuses an existing change.
- `archive <id> --yes [--json]`: merges ADDED (append, or create the spec with the upstream skeleton), MODIFIED (replace in place), REMOVED (delete), RENAMED (rename in place), skipping ADDED requirements that already exist; `--json` prints the upstream shape; `skip_specs` reports `specsUpdated: false`.
- `validate`: any of the four delta headers counts as a delta; `skip_specs: true` is valid with the upstream `INFO` issue.
- `status`: `specs` is `skipped` under `skip_specs`.
- Every invocation also logs the environment variable `FAKE_OPENSPEC_ACTOR`, which the simulated agent sets, so tests can prove that Sinsekvo itself ran only read commands.

`tests/contract/test_fake_parity.py` extends to these: a change with all four operations and a `skip_specs` change are created, archived and confirmed by both executables, and the confirmation results and parsed base requirements are compared.

The simulated agent (`tests/fixtures/agent.py`) plays the Apply skill through `run_cli` only: `run start`, then a loop of `run next`, `run context`, `run transition --outcome started`, the stage's work, and the closing transition. Workers: Explore writes evidence; Propose runs the fake `openspec new change` and writes proposal, design, a delta for capability `cap-<item>` and tasks; Apply writes `src/item_<item>.txt` and checks the tasks; Verify runs the configured checks as argument arrays with `subprocess.run`, maps the criteria from the context and copies the fingerprint; Archive runs the fake `openspec archive --yes`; final writes `report.md` and evidence. A per-target, per-stage script of behaviors injects outcomes: `failed`, `blocked`, a pass claimed without doing the work, an omitted criterion, a failing check, an observed model mismatch, an archive that does not happen.

A Git wrapper placed first on `PATH` in the end-to-end test logs each invocation and executes the real Git, so the test proves the "no destructive Git" rule.

Engine behavior is mostly tested in process (`tests/integration`, fake OpenSpec on `PATH`) for speed; the command surface, exit codes and the end-to-end scenarios run the real CLI in a subprocess, as the repository's convention requires.

### D20. Exit and error codes

| Exit | Codes |
| --- | --- |
| 2 | `state.invalid`, `state.unsupported_schema_version`, `transition.invalid`, `target.invalid` (`run context` without exactly one of item ID and `--final`), `plan.item.not_found`, `evidence.outside_runtime`, `evidence.invalid`, `evidence.mismatch`, `approval.digest_invalid` (malformed `--digest`), `approval.completed_item_changed`, `approval.started_item_changed`, `approval.revision_regressed`, `approval.item_before_started`, plan diagnostics |
| 3 | `worktree.dirty`, `run.blocked`, `run.interrupted`, `config.changed_during_run`, `plan.completed`, `plan.changed_on_disk`, `verification.stale`, `attempts.exhausted`, `provenance.mismatch`, `intent.exists`, every `gate.*` |
| 4 | `preflight.failed`, `project.not_initialized`, `git.failed`, OpenSpec adapter errors |
| 5 | `lock.held`, `lock.not_owner`, `lock.busy`, `state.stale_revision` |
| 6 | `approval.missing`, `approval.digest_mismatch` |

A stale revision is a concurrency conflict like a held lock; the caller re-reads with `run next` and retries.

Codes that appear only inside the state: blocker codes `stage.blocked` (a `blocked` outcome), `stage.failed` (a failed final stage) and `attempts.exhausted`, besides the gate codes; `run next` dispositions use `plan.checkbox_missing` and `dependency.incomplete` for blocked dispositions and `plan.checkbox_without_completion` for drift entries.

## Risks / Trade-offs

- **[Fingerprint reads every source file]** on each Verify pass and Archive start and pass → acceptable for MVP repository sizes; the parts are computed once per transition. If needed later, Git blob IDs for unchanged tracked files can be used without a format change (a new fingerprint version).
- **[Test runs that create untracked, not ignored files make verification stale]** → the gate names the reason; projects ignore build output as usual. Documented for item 006's verify skill.
- **[Submodule contents are not fingerprinted]** → a submodule counts as one entry; changing its checked-out commit is not detected. Rare in target repositories; noted for later.
- **[Spec confirmation depends on upstream merge formatting]** → bodies are compared after trailing-whitespace normalization only; the contract test archives a four-operation delta with the real release and would fail on a format change.
- **[`fcntl` is POSIX only]** → section 14 supports Linux and macOS; Windows needs its own work anyway.
- **[A crash leaves states this item refuses to touch]** (`run.interrupted`, missing checkmark, lock without live owner) → by design; each case is detectable from the records, and item 004 implements the recovery.
- **[`plan record` now needs `sinsekvo init`]** → the skills that call it are installed by `init`, so real use is unaffected; the error names the remedy.
- **[Budget per approval lets a re-approval retry exhausted work]** → re-approval requires a content change and a fresh digest, so it is an explicit human decision, and all earlier attempts stay recorded.
- **[Observed model alias matching is a heuristic]** → limited to the documented `claude-<alias>-` form; any other difference blocks, which errs on the safe side.

## Migration Plan

No released version exists and no repository holds runtime state. Rolling back is reverting the commit; runtime files are machine-local and ignored by Git.

## Open Questions

None.

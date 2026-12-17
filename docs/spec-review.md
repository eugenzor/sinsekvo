# Specification review

This document compares every numbered section of
[the specification](sinsekvo-specification-v0.5.md) with Sinsekvo 0.2.0. It was written for item
007 of the MVP plan by reading each section again and checking each statement against the code,
the specifications in `openspec/specs/` and the bundled skills. `tests/unit/test_spec_review.py`
fails when a section of the specification has no row here, when a status is outside the
vocabulary below, or when a deviation is unknown, unreferenced or incomplete.

Statuses:

- `implemented`: the section's requirements are implemented as written.
- `implemented with deviation`: implemented, with the deviations named in the row; each is listed
  under [Deviations](#deviations) with its reason.
- `informative`: the section describes, motivates or illustrates; it states no requirement of its
  own beyond those of other sections.
- `not implemented by design`: only sections 2.2 (non-goals) and 18 (future extensions). A row
  of these two sections names a deviation when something the section excludes exists after all.

An example in the specification (the status text of 13.2, the abbreviated state of 9.2, the
configuration of 12) is illustrative; where Sinsekvo's output has more members or lines than the
example, the row says so, but it is not a deviation.

## 1. Vision

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 1 | Vision | informative | The division of work between OpenSpec (one change) and Sinsekvo (the initiative) is the architecture of section 4. | — |
| 1.1 | Example | informative | Illustration of an initiative. | — |
| 1.2 | Design principles | informative | Each principle is realized by a later section: sequential items (6.3, 7), approval (8.2), repository files (5, 9), evidence-backed checkboxes (8.4). | — |

## 2. Scope

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 2 | Scope | informative | Introduces 2.1 and 2.2. | — |
| 2.1 | MVP | implemented | All eight capabilities: `init`, `update`, the six skills and five worker definitions, plan validation and approval, the stage engine, recovery, `list`, `status` and `archive`. The acceptance audit in `docs/acceptance.md` maps AC-01 to AC-48 to their tests. | — |
| 2.2 | Non-goals for MVP | not implemented by design | Apart from automatic Git commits (DEV-31), none of the non-goals exists: no provider API, daemon, web UI, database, parallel execution, deployment or rollback. The command line itself still runs read-only Git commands only (`execution/worktree.py`); the commits are made by the agent, and `execution/commits.py` only names them. | DEV-31 |

## 3. User experience

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 3 | User experience | informative | Introduces 3.1 and 3.2. | — |
| 3.1 | Installation | implemented with deviation | Wheel and sdist with every resource (`pyproject.toml`, `tests/integration/test_packaging.py`, `tests/contract/test_clean_install.py`); OpenSpec is checked, never installed (`openspec/adapter.py`, `openspec/compat.py`); `doctor` (`diagnostics/`) explains how to restore missing workflows. Specs: `package-distribution`, `environment-diagnostics`. | DEV-01, DEV-02 |
| 3.1.1 | Initialization | implemented with deviation | `installer/initialize.py`, `installer/sync.py`, `installer/manifest.py`, `agents/adapters/`; `--tools claude,codex`; all-or-nothing conflict check before writing. Specs: `project-initialization`, `managed-assets`. | DEV-03 |
| 3.1.2 | Updating | implemented with deviation | `installer/update.py`, `installer/sync.py` (`plan_sync`, `apply_plan`), `installer/legacy.py`; `update --check` is read-only; obsolete unmodified files are removed, modified ones reported; definitions are rendered again on every configuration change; `sessionRestart` reports the restart advice. Spec: `project-update`. | DEV-04, DEV-05 |
| 3.2 | Agent commands | implemented with deviation | The five wrappers in `resources/templates/commands/` installed as `/sinsekvo:<workflow>` under `.claude/commands/sinsekvo/`; the six skills in `resources/skills/`. Specs: `explore-workflow`, `propose-workflow`, `apply-workflow`, `status-workflow`, `archive-workflow`, `claude-code-adapter`, `codex-adapter`. | DEV-06 |

## 4. Architecture

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 4 | Architecture | implemented | The components of the table are the packages `cli.py`, `openspec/`, `plans/`, `persistence/`, `agents/`, `installer/`, `verification/` and the bundled skills. | — |
| 4.1 | Agent-owned execution | implemented | `sinsekvo-apply` drives the loop and delegates every stage to its worker; the worker templates load the installed OpenSpec skills or `sinsekvo-verify`; the command line generates no code and calls no model. A missing workflow, model or worker blocks (`sinsekvo-apply`, "blocked case"). Specs: `apply-workflow`, `stage-workers`, `workflow-safety`. | — |
| 4.2 | Proposed technology stack | implemented | Python 3.12 to 3.14, uv with `uv.lock`, Hatchling, Typer, Pydantic v2, PyYAML `safe_load`, markdown-it-py, pytest, Ruff, mypy in strict mode, GitHub Actions; `src/` layout with the entry point `sinsekvo.cli:app`. | — |
| 4.3 | Native subagent routing (MVP) | implemented with deviation | `agents/router.py`, `agents/adapters/claude_code.py` (definitions with `model` and `effort`), `agents/capabilities.py`, `agents/overrides.py`, `execution/provenance.py`; preflight of `run start` compares the installed definitions with the configuration; a reported model that contradicts the request blocks. The Archive stage defaults to `sonnet`/`medium`. The apply worker repairs a file outside its change only under the repair policy (DEV-33). Specs: `stage-workers`, `claude-code-adapter`, `run-session`. | DEV-07, DEV-08, DEV-09, DEV-32, DEV-33 |

## 5. Repository layout

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 5 | Repository layout | implemented with deviation | `core/paths.py` (`ProjectLayout`), `persistence/runtime.py`; `init` adds `sinsekvo/.runtime/` to `.gitignore`. The runtime directory also holds `intents/` and `state.mutex`. Missing state is rebuilt only from evidence (`reconcile/rebuild.py`). | DEV-10 |

## 6. Initiative workflows

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 6 | Initiative workflows | informative | Introduces 6.1 to 6.5. | — |
| 6.1 | Explore | implemented | `sinsekvo-explore` writes `exploration.md` only and records it with `plan record --activity exploration`. Spec: `explore-workflow`. | — |
| 6.2 | Propose | implemented | `sinsekvo-propose` writes `proposal.md` and `plan.md` and must pass `plan validate`; no OpenSpec change is created. Specs: `propose-workflow`, `plan-format`, `plan-validation`. | — |
| 6.3 | Apply | implemented | `sinsekvo-apply` with `run start` (lock, approval check, reconciliation, provenance snapshot in `execution/provenance.py`), `run next` and `run transition`; the next item starts only after the completion transition. Specs: `apply-workflow`, `run-session`, `run-dispatch`, `stage-transitions`. | — |
| 6.3.1 | Apply is the only start/continue workflow | implemented with deviation | `execution/session.py` (`run start` answers every row of the table: terminal results for completed and archived plans, lock conflicts for a live owner, reconciliation first); no resume skill is installed. Specs: `run-session`, `run-recovery`. | DEV-11 |
| 6.4 | Status and list | implemented | `reporting/status.py`, `reporting/listing.py` over `reconcile/engine.py`; neither writes, locks or starts OpenSpec. Specs: `plan-status`, `plan-listing`. | — |
| 6.5 | Archive initiative | implemented | `execution/plan_archive.py` (one rename into `sinsekvo/archive/YYYY-MM-DD-<plan-id>/` after its intent; collisions and interrupted moves recovered). Spec: `initiative-archive`. | — |

## 7. Per-item execution lifecycle

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 7 | Per-item execution lifecycle | implemented | The stage sequence of `execution/policy.py` and `execution/transitions.py`, with the repair edge from Verify back to Apply. | — |
| 7.1 | Stage contracts | implemented | Entry and exit gates in `execution/gates.py` (change existence, strict validation, tasks, fresh verification, unique archive, spec merge in `openspec/deltas.py`); completion in `execution/bookkeeping.py`. Spec-free changes need the upstream `skip_specs` declaration (see 11). Specs: `stage-transitions`, `verification-evidence`. | — |
| 7.2 | Failure policy | implemented with deviation | Attempt budget `max_attempts_per_stage` (`execution/policy.py`): Apply counts per round, from the item's last return out of a failed verification, Verify across rounds; every attempt recorded; no Git reset or rollback. A failure the item did not cause is repaired under the repair policy of `execution/repair_policy.py` and recorded as an adaptive repair; anything wider blocks the item. A new requirement needs a new approval, and an approval that changes a started item's definition sends it back to Propose (`execution/approval.py`). Specs: `stage-transitions`, `adaptive-repair`, `scope-amendment`. | DEV-33 |

## 8. Plan data contract

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 8 | Plan data contract | implemented | `plan.md` is the only plan; JSON is used for runtime records only. Spec: `plan-format`. | — |
| 8.1 | Canonical Markdown example | implemented | The example is a valid plan of the grammar (`tests/fixtures/plans/`, `sinsekvo-propose` example checked by `validate_plan`). | — |
| 8.2 | Parsing and validation requirements | implemented with deviation | `plans/blocks.py` (the only markdown-it-py user), `plans/parser.py`, `plans/rules.py`, `plans/collisions.py`, `plans/directory.py`, `plans/digest.py`. The digest inputs are `plan.md` and `proposal.md`; `exploration.md` is not used to authorize execution and is not an input. Digest version 2 also leaves out the `Stages` sections. Specs: `plan-format`, `plan-validation`, `plan-approval-digest`, `plan-approval`. | DEV-34 |
| 8.3 | Prompt handling | implemented | `run context` returns the verbatim prompt, IDs, dependencies and criteria (`execution/dispatch.py`); no prompt copy is persisted. Spec: `run-dispatch`. | — |
| 8.4 | Completion checkbox lifecycle | implemented with deviation | `plans/completion.py` (`write_marker` changes one byte under the lock, after re-validation; `write_marker_and_stages` also inserts the item's `Stages` section in the same replacement); completion intent before the write; reconciliation of a missing or unsupported checkmark and of a differing `Stages` section in `reconcile/`. Specs: `plan-completion-marker`, `plan-stages-table`, `reconciliation`. | DEV-34 |

## 9. State machine and persistence

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 9 | State machine and persistence | implemented | `persistence/state.py`, `persistence/events.py`, `persistence/intents.py`, `persistence/lock.py`. Spec: `execution-state`. | — |
| 9.1 | Initiative lifecycle | implemented with deviation | Statuses `exploring` to `archived` with `paused`, `blocked` and the derived `interrupted`; completed items are immutable (`execution/approval.py`). | DEV-12 |
| 9.2 | Item state | implemented | `ItemState` with separate `status` and `stage`, attempts and checkpoints; the repair edge invalidates verification. The persisted document has more members than the abbreviated example; `resources/schemas/state.schema.json` describes it. Spec: `execution-state`. | — |
| 9.2.1 | Listing metadata | implemented | `plans/metadata.py` (`metadata.json`: creation, proposal revisions, completion record), excluded from the digest; listing in a clone uses the completion record. Spec: `plan-metadata`. | — |
| 9.3 | Atomicity and locking | implemented | Repository lock with run token stored as a digest, heartbeat, ownership classification without elapsed time (`persistence/lock.py`, `persistence/liveness.py`); atomic writes with `fsync` (`core/atomic.py`); state revision checked by `--expected-revision`; events regenerated from the state; intents before upstream operations. Specs: `repository-lock`, `execution-state`. | — |
| 9.4 | Recovery rules | implemented | Every row of the table is a finding of `reconcile/findings.py` with one action; repairs in `reconcile/repairs.py`; state reconstruction only from evidence in `reconcile/rebuild.py`; archive matching in `reconcile/archives.py`. Specs: `reconciliation`, `run-recovery`. | — |

## 10. CLI contract

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 10 | CLI contract | implemented with deviation | `cli.py` with every listed command; `--json` prints one versioned object (`output.py`); exit codes 0 to 6 (`errors.py`); every mutating command takes the lock. Spec: `cli-conventions`. | DEV-13 |
| 10.1 | Plan listing | implemented | `reporting/listing.py`, `reporting/timefmt.py`, `reporting/terminal.py` (ASCII fallback); order, scope, relative times, `D/M/YYYY` dates and `No plans found.`. Spec: `plan-listing`. A plan whose state is `archived` while its directory is still in `sinsekvo/plans/` (an interrupted plan archive) is listed as completed with `archive pending`, so that it is not hidden before its move is finished. | — |

## 11. OpenSpec integration

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 11 | OpenSpec integration | implemented with deviation | `openspec/adapter.py` (read-only methods only), `openspec/models.py`, `openspec/compat.py` (supported range, tested releases 2.2.0 and 2.3.0, 2.2.0 pinned in CI), `openspec/inspect.py`, `openspec/deltas.py`; the archive runs only through the installed skill; `--no-validate` and `--skip-specs` are never passed. Spec: `openspec-integration`. | DEV-14 |

## 12. Configuration

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 12 | Configuration | implemented with deviation | `config.py` (strict model, defaults only in `resources/templates/config.yaml`, which equals the example apart from the recorded departures of `tests/unit/test_resources.py`: the archive model and the added keys `execution.auto_commit` and `execution.adaptive_repair`), `agents/router.py`, `installer/legacy.py` (legacy verify override), `execution/session.py` (baseline). Verification cannot be disabled; configured checks are stored as argument arrays and the gate compares the evidence's `argv` and exit code with them (`execution/transitions.py`); the verify worker runs them (DEV-30). Spec: `project-configuration`. | DEV-15, DEV-16, DEV-17, DEV-18, DEV-19, DEV-20, DEV-21, DEV-30, DEV-31, DEV-32, DEV-33 |

## 13. Verification and reporting

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 13 | Verification and reporting | implemented | Introduces 13.1 and 13.2. | — |
| 13.1 | Native verification skill | implemented with deviation | `resources/skills/sinsekvo-verify/SKILL.md` and the `sinsekvo-verify` worker; installed, refreshed and checked by `init`, `update` and `doctor`; no upstream verify skill is looked for (`openspec/workflows.py`). Specs: `verify-workflow`, `final-acceptance`. | DEV-22, DEV-23 |
| 13.2 | Evidence and reporting | implemented with deviation | `verification/evidence.py` (five evidence kinds), `verification/fingerprint.py`, `execution/provenance.py`, `execution/completion.py` (final acceptance, `report.md`). The status text adds `Approved` and `Status` lines to the example. Specs: `verification-evidence`, `final-acceptance`, `plan-status`. | DEV-24, DEV-25, DEV-26, DEV-27 |

## 14. Security and non-functional requirements

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 14 | Security and non-functional requirements | implemented with deviation | No network access, no shell, validated identifiers and paths (`core/identifiers.py`, `core/paths.py`, `core/process.py`); untrusted-text and no-bypass rules in every skill; no conflicting file is overwritten (`installer/sync.py`); Linux and macOS in CI. Checked by `tests/unit/test_security_static.py`, `tests/integration/test_no_network.py`, `tests/integration/test_stored_records.py`, `tests/integration/test_entry_points.py` and the dependency audit. Responsiveness: see [Performance](#performance). | DEV-28 |

### Performance

`tests/integration/test_performance.py` runs each command as a subprocess on a plan with 300
items and asserts less than 2.0 seconds of wall-clock time, best of three runs. Measured on the
development machine for this item:

| Command | 0 of 300 completed | 300 of 300 completed |
| --- | --- | --- |
| `sinsekvo status` | 0.56 s | 1.04 s |
| `sinsekvo status --json` | 0.74 s | 0.87 s |
| `sinsekvo list` | 0.69 s | 0.69 s |
| `sinsekvo list --json` | 0.68 s | 0.67 s |
| `sinsekvo run reconcile --json` | 0.66 s | 0.83 s |

## 15. Package source layout

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 15 | Package source layout | implemented with deviation | Every directory and module of the tree exists; resources are read with `importlib.resources` (`resources/__init__.py`); the built wheel is tested in an isolated uv environment (`tests/contract/test_clean_install.py`). `resources/schemas/` holds the JSON Schema of every persisted file. | DEV-29 |

## 16. Test strategy and MVP acceptance

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 16 | Test strategy and MVP acceptance | implemented with deviation | `tests/unit`, `tests/integration` (temporary Git repositories, fake OpenSpec), `tests/contract` (real OpenSpec), the real Claude Code session in `docs/smoke/`; every scenario is mapped in `docs/acceptance.md`. Codex is not advertised as supported (DEV-06). AC-23 is demonstrated with Archive on `sonnet`/`medium`. | DEV-32 |

## 17. Implementation roadmap

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 17 | Implementation roadmap | informative | Delivered as items 001 to 007 of `plan.md`. The release preconditions (name, license, compatibility matrix, security checks) are recorded in `docs/release.md`; nothing is published. | — |

## 18. Future extensions

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 18 | Future extensions | not implemented by design | Per-item commits exist (DEV-31), without Git worktrees; none of the other extensions exists. | DEV-31 |

## 19. Open decisions

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 19 | Open decisions | implemented with deviation | Decided rows are implemented as stated, except the model of the Archive stage; the open ones (name, license, tested OpenSpec releases, host versions) are recorded in `docs/release.md` and `docs/compatibility.md`. | DEV-32 |

## 20. Upstream references

| Section | Title | Status | Implementation | Deviations |
| --- | --- | --- | --- | --- |
| 20 | Upstream references | informative | The OpenSpec behavior Sinsekvo relies on is pinned by the contract tests against the tested releases. | — |

## Deviations

"Decided in" names the change whose design made the decision (`openspec/changes/archive/` once
it is archived), or this change (item 007). A deviation marked as user-visible is
also named among the known limitations of the README.

| ID | Section | Specification | Sinsekvo | Reason | Decided in | User-visible |
| --- | --- | --- | --- | --- | --- | --- |
| DEV-01 | 3.1 | "Python package distributed through PyPI … `uv tool install sinsekvo`" | The package is built and tested but not published; until the owner publishes it, it is installed from a built wheel or a checkout of the repository. | Publishing, the name and the license are the owner's decisions (sections 17 and 19); `docs/release.md` lists them. | this change | yes |
| DEV-02 | 3.1 | "If required workflows are missing, `doctor` explains how to restore them." | The advice always names `openspec update` and `openspec init --tools claude`, whatever the provider. | Claude Code is the only supported host; Codex has no proven workflow to restore. | sv-sinsekvo-mvp-001-foundation | yes |
| DEV-03 | 3.1.1 | "Conflicts or incompatible settings must be reported before replacing any existing files." | An `agent.provider` whose adapter is not installed is not refused by `init`; `doctor` and the preflight of `run start` report it (`assets.manifest`). | The selection of adapters and the provider are changed independently; `init --tools` is the way to fix the selection, so `init` must accept it. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-04 | 3.1.2 | "For legacy JSON-based plans … require an explicit conversion and review" | There is no conversion command. `update` and `plan validate` report a JSON plan or a Markdown plan without completion lines, and such a plan cannot execute; converting it is a manual edit followed by a new approval. | No earlier Sinsekvo release ever wrote those formats, so there is nothing real to convert or to test a converter against. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-05 | 3.1.2 | "Updates must be refused while a plan is actively executing" | "Actively executing" means that the repository lock is held by a live or ambiguous owner. A paused plan or an interrupted run without a lock does not block `update`, and `update` takes over a lock whose owner is proven gone (as every command that takes the lock does); the plan's next `run start` then needs `--acknowledge-provenance`. | A state that says `running` cannot tell a live run from a dead one; the lock's ownership can, and the provenance rule keeps the interrupted run honest. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-06 | 3.2 | "Codex skill (proposed) `$sinsekvo-explore` …" | Codex is not supported: the adapter installs the skills and, with `codex.models`, the definitions, but no Codex session has passed the end-to-end procedure. | Section 16 requires Codex to pass equivalent agent tests before it is advertised; Codex was not available. | sv-sinsekvo-mvp-006-agent-skills | yes |
| DEV-07 | 4.3 | "the CLI checks generated definitions against the active configuration and refuses stale definitions until synchronized" | The preflight of `run start` refuses every difference from a synchronized installation: stale definitions, but also outdated or missing skills and wrappers, local modifications and a changed package version in the manifest. | One invariant keeps `update --check`, `doctor` and the preflight in agreement and keeps the recorded skill versions true. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-08 | 4.3 | "Record requested and, when observable, actual model … A detected mismatch blocks further execution" | A reported model matches the request when it is equal, when it is `unknown`, or when it starts with `claude-<requested>-` (the host's dated ID of a requested alias such as `opus`); any other value blocks. | The host resolves aliases to dated IDs; only that prefix form is accepted, which errs on the side of blocking. | sv-sinsekvo-mvp-003-execution-engine | yes |
| DEV-09 | 4.3 | "If the installed host supports safe per-invocation settings, an adapter may use those instead, but the effective settings must still match" | No per-invocation setting is used. The apply skill forbids choosing or overriding a model when it delegates; that the effort is not overridden either follows from "the worker's model and effort are part of its definition", but is not stated as a prohibition of its own. | The bundled instructions stay the versions the recorded real session ran; a changed skill would be released without a session behind it. The sentence is the first change after the release (`docs/release.md`). | this change | yes |
| DEV-10 | 5 | "`init` updates `.gitignore` … to ignore `sinsekvo/.runtime/`" | Every command that takes the lock (`plan approve`, the `run` commands that change state, `archive`) needs `sinsekvo/.runtime/`, which a fresh clone does not have, so `sinsekvo init` must be run again in a clone. `status` and `list` work without it: they recognize a completed plan from its completion record and report other progress as unknown. | Commands never create the runtime directory implicitly, so a missing one always means "not initialized" and is never mistaken for zero progress. | sv-sinsekvo-mvp-003-execution-engine | yes |
| DEV-11 | 6.3.1 | "Blocked: Reevaluate the blocker; proceed only when it is resolved and retry policy permits" | `run start` resumes a blocked item whose attempt budget allows another attempt; whether the cause is resolved is judged by the apply skill before it starts the run. The budget counts attempts under the current approval, so a new approval opens a new budget; Apply attempts count per round, from the item's last return out of a failed verification. A raised `execution.max_attempts_per_stage` lets an exhausted item continue at the next `run start`. | The command line cannot judge whether a blocker is resolved; a revised and approved plan is a human decision on the blocker. Attempts are never reset or removed. | sv-sinsekvo-mvp-003-execution-engine | yes |
| DEV-12 | 9.1 | "changes to remaining work after approval invalidate approval and return the plan to `PROPOSED`" | The persisted status returns to `proposed` at the next mutating command (`run start`, `run transition`, `run recover`); `status`, `list` and `run reconcile` report the mismatch as `approval.digest_mismatch` without writing. | Read-only views never write (sections 6.4 and 8.4). | sv-sinsekvo-mvp-004-recovery-and-reporting | yes |
| DEV-13 | 10 | The command list of section 10 | The command line has more: `plan record`, `--run-token` on every mutating run command, `--final`, `--observed-model` and `--observed-effort`, `--owner-pid`, `--take-over-lock`, `--acknowledge-provenance`, `--approve-baseline` and `update --migrate-legacy-verify`. A confirmation of an ambiguous recovery is the argument `--take-over-lock <lock-id>`, never an interactive prompt. | Each option is the explicit act another section requires (run token, owner, acknowledgement, baseline approval, legacy migration); arguments keep every command non-interactive. | sv-sinsekvo-mvp-002-plan-documents, sv-sinsekvo-mvp-003-execution-engine, sv-sinsekvo-mvp-004-recovery-and-reporting, sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-14 | 11 | "For a genuinely spec-free change, require an explicit, supported upstream declaration and verification of the reason." | The declaration is required: a change without deltas passes the archive gate only when its `.openspec.yaml` declares `skip_specs: true`. The reason is reported by the propose worker but checked by no gate and by no instruction of `sinsekvo-verify`. | The bundled instructions stay the versions the recorded real session ran (see DEV-09); the verification of the reason is the first change after the release. | this change | yes |
| DEV-15 | 12 | `execution.stop_on_failure: true` | Only `true` is accepted; `false` is reported by `doctor` (`execution.policy`) and refused by the preflight. | Execution is sequential and the next item never starts before the current one is archived, so stopping is the only defined behavior. | sv-sinsekvo-mvp-003-execution-engine | yes |
| DEV-16 | 12 | `openspec.profile: core`, `openspec.schema: spec-driven`, `agent.delegation: native-subagent` | `openspec.profile` is recorded but selects nothing: the workflows are judged by the presence of their skills. `openspec.schema` and `agent.delegation` accept only their default values. | Section 11 limits the MVP to the default schema and native subagents; a profile name does not prove which workflows are installed. | sv-sinsekvo-mvp-001-foundation | yes |
| DEV-17 | 12 | "For Codex, an explicit provider-specific mapping must be supplied" | The mapping is the section `codex.models` (per stage `model` and `effort`), which the example configuration does not show. | One `openspec.models` cannot hold a Claude and a Codex model per stage when both adapters render from one configuration. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-18 | 12 | "Codex requires its own compatible model mappings" | With unmapped Codex stages, `init` warns and installs no Codex definition, while `update` and `update --check` exit with code 3 (`routing.codex_models_missing`). | `init` may select Codex before the mapping is written; `update` promises synchronized assets and cannot deliver them. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-19 | 12 | "migrate it to `verification.model` and `verification.effort` with user acknowledgement" | The acknowledgement is `update --migrate-legacy-verify`, which rewrites `config.yaml` without its comments. | PyYAML does not keep comments; a comment-preserving parser would be a new dependency for one rarely used path. The option's help and report say so. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-20 | 12 | "`doctor --json` exposes resolved stages" | The resolved stages are those of `agent.provider`; the routing of another installed adapter is not listed. | Only the provider's routing executes; the other adapter's definitions are checked as files. | sv-sinsekvo-mvp-001-foundation | yes |
| DEV-21 | 12 | "Repositories with pre-existing work can be explicitly approved after recording a baseline and assessing conflicts." | `run start --approve-baseline` (or `execution.allow_dirty_worktree: true`) records the baseline, the status and path of every pre-existing change, at the first start. Assessing conflicts with that work is the developer's; the command line does not analyze overlaps. | Whether pre-existing work conflicts with a plan is a semantic judgment, not a deterministic decision. | sv-sinsekvo-mvp-003-execution-engine | yes |
| DEV-22 | 13.1 | "The item verifier receives … implementation diff or baseline" | `run context` does not pass a diff or the baseline recorded in `state.json`; the verifier reads the implementation itself (`git status --porcelain`, `git diff HEAD`) as `sinsekvo-verify` instructs. After a start with `--approve-baseline`, that diff also holds the developer's pre-existing work, which the verifier must tell apart from the item's changes on its own. | The command line runs only the read-only Git commands of `execution/worktree.py`, so it cannot compute a diff; passing the recorded baseline needs a new `run context` member and a changed `sinsekvo-verify`, which this release does not change (DEV-09). | sv-sinsekvo-mvp-006-agent-skills | yes |
| DEV-23 | 13.1 | "block and request an explicit alternative when meaningful automated verification is unavailable"; `report.md` lists "any explicitly approved alternative verification evidence" | The verifier reports `blocked` when no meaningful check exists. An alternative the developer approves becomes a configured check (`verification.item_checks` or `final_checks`); `report.md` has the section "Alternative verification evidence". No command records an approval of other evidence. | The bundled instructions stay the versions the recorded real session ran (see DEV-09). | this change | yes |
| DEV-24 | 13.2 | "Per-item evidence records … relevant artifact references" | Verification evidence has no member for artifact references; references are written into each criterion's `evidence` texts and the findings' `file` and `line`. Exploration evidence has `references`. | The evidence schema version 1 is what the recorded real session produced; a new member needs a new `EVIDENCE_SCHEMA_VERSION` and new instructions. | this change | yes |
| DEV-25 | 13.2 | "Each stage attempt records its worker, requested model/effort, observable effective model/effort" | The effective effort is recorded as `unknown` on Claude Code: the host states a worker's model but no effort level. | The specification forbids claiming settings the host does not expose. | sv-sinsekvo-mvp-006-agent-skills | yes |
| DEV-26 | 13.2 | `report.md` "contains no secrets or unfiltered command output" | The content rules of `report.md` and of evidence text are instructions of `sinsekvo-apply` and `sinsekvo-verify`; the command line checks that `report.md` exists and records its digest, and validates evidence against its schema. | Whether text is a secret or unfiltered output cannot be decided deterministically; the agent's text is governed by the skills. | sv-sinsekvo-mvp-006-agent-skills | yes |
| DEV-27 | 13.2 | "Each stage attempt records … skill version" | The managed skill versions are recorded once per run (`runs[].skillVersions`); each attempt names its run. | The skills cannot change during a run: a changed installation refuses the next `run start` until acknowledged (DEV-07). | sv-sinsekvo-mvp-005-installer-and-adapters | no |
| DEV-28 | 14 | "detect local modifications and require confirmation or write a separate replacement" | A locally modified or foreign file is reported as a conflict and left untouched; nothing is written for it and no option overwrites it. The developer restores or removes the file and runs `update` again. | Neither overwriting after a confirmation nor a second copy beside the file is safe for a skill the host would then load twice or in its modified form. | sv-sinsekvo-mvp-005-installer-and-adapters | yes |
| DEV-29 | 15 | The package tree of section 15 | The package has more subpackages and modules than the tree: `core/`, `diagnostics/`, `reconcile/`, `reporting/`, `errors.py`, `output.py`, `agents/overrides.py`, `agents/adapters/base.py`, `installer/bundle.py`, `installer/sync.py`, `installer/legacy.py`, `resources/__init__.py`, `resources/index.json` and `resources/templates/commands/`; the tests add `tests/contract/` and `tests/smoke/`. | Small cohesive modules; read-only reporting is kept apart from the execution engine. | sv-sinsekvo-mvp-001-foundation, sv-sinsekvo-mvp-004-recovery-and-reporting, sv-sinsekvo-mvp-005-installer-and-adapters | no |
| DEV-30 | 12 | "Verification commands are trusted project configuration approved by the developer, executed with explicit argument arrays rather than interpolated shell strings. Commands must not receive secrets from plan prompts or event logs." | The command line never runs a configured check. The verify worker runs each one through the host's shell tool, written as one plain command with exactly the configured elements, quoting an element that contains spaces (`sinsekvo-verify`); the transition gate then requires evidence whose `argv` equals each configured array and whose exit code is 0. That no secret from a prompt or the event log reaches a check is an instruction of the skills; the event log holds no secret (`tests/integration/test_stored_records.py`). | Verification runs in the worker under the host's permissions, as section 4.1 assigns it; Sinsekvo makes no process start on the agent's behalf. A host that runs a shell tool interprets the command line it is given, so the arrays are exact only as far as the worker quotes them. Changing that needs new instructions (DEV-09). | this change | yes |
| DEV-31 | 2.2 | "Parallel execution, automatic deployment, automatic Git commits or destructive rollback." (non-goals); section 18 lists "Git worktrees and per-item commits" as possible later work | A plan's progress is committed: one commit after every completed item, one after the accepted final verification and one for the archived plan. The commits are made by the agent under the developer's permissions, with the two fixed commands of `sinsekvo-apply` and `sinsekvo-archive`; the command line names the moment and a one-line message (`autoCommit` of `run start`, `commit` of `run transition` and `archive`) and still runs only read-only Git commands. They are on by default and switched off with `execution.auto_commit: false`, a key the example of section 12 does not have. A plan that started on an approved dirty baseline is never committed. A message carries no attribution of an AI or a tool. Nothing about a commit is recorded or reconciled: a commit the agent did not make is carried by the next one. | A finished plan was one undivided worktree diff, and a commit the developer then asked the agent for carried the host's attribution trailer, because no instruction said otherwise. Committing per item gives the history the plan's own division, and it leaves the verifier's `git diff HEAD` with the current item only. The agent commits, not the command line, so that the command line stays read-only towards Git and the completion order of `run transition` stays as it is crash-tested. | commit-items-sonnet-archive | yes |
| DEV-32 | 4.3 | "Archive … `opus` … `medium`" (the routing table); also the example of section 12, AC-23 of section 16 ("Apply/Archive to Opus medium") and "Opus/medium for Apply and Archive" in section 19 | The Archive stage defaults to `sonnet` with effort `medium`. The bundled configuration differs from the example of section 12 in that value and in the added key `execution.auto_commit` (DEV-31); a repository whose `sinsekvo/config.yaml` was written earlier keeps the model it names, because `update` never rewrites that file. | The archive stage moves a change directory and merges its delta specifications; it does not need the model that implements the change. The archive gate and the orchestrator's inspection check the merge whatever model made it, and the model is one line of configuration. | commit-items-sonnet-archive | yes |
| DEV-33 | 7.2 | "Stop on unresolved requirements, missing credentials or permissions, major architecture conflicts, unexpected changes to unrelated files, failed checks that cannot be repaired, or scope expansion."; also "Apply edits application source and tests within scope" (section 4.3) and the configuration of section 12 | A failure that the item did not cause, such as a flaky test of an earlier item, may be repaired by the apply worker in a file outside the item when a pattern of `execution.adaptive_repair.paths` matches it (by default the usual test directories and test file names; never a file under `sinsekvo/` or the OpenSpec root), at most `execution.adaptive_repair.max_per_plan` times per plan (default 5). The worker adds a task for the repair to its own change, the implementation evidence lists every repaired file with its reason, the command line refuses a repair outside the policy or over the limit and blocks the item (`repair.outside_policy`, `repair.limit_reached`), and the verifier reviews every recorded repair. `paths: []` switches it off. Both keys are additions to the example of section 12. | A plan stopped on a test of an archived item that failed for a reason of its own, outside the scope of the item that met it; the only remedy was a revised plan for a one-line repair. The policy is project configuration the developer writes, not text an agent reads, so the scope is still widened only by the developer; the repairs are bounded, recorded, verified and reported. | adaptive-repair-and-amendment | yes |
| DEV-34 | 8.2 | "preserve the authored file instead of reformatting it during execution; only the single validated checkbox character may be changed by normal completion updates"; the digest of the same section normalizes "only the validated item completion marker characters" | When an item completes under an approval of digest version 2, the command line sets its marker and, in the same atomic replacement, inserts a `#### Stages` section after the item's last line: a table of the item's stages with their attempts, models, effort, tokens, price, start and duration, rendered from `state.json`. Digest version 2 leaves the byte ranges of these sections out, so the approval still matches. No other authored byte changes. The table is left out, and only the marker is set, when the approval has digest version 1, when the item's last line has no line ending, or when no row can be rendered; the final verification has no table in `plan.md`. Durations are wall-clock time from the start to the end of each attempt. The price comes from the configuration key `pricing`, an addition to the example of section 12. A section edited by hand is reported as `plan.stages_mismatch` and rewritten from the records by `run recover` or `run start`; a removed section is not written again. | The developer reviews and commits `plan.md`; the cost and duration of each stage belong beside the item they were spent on, in the commit that completes it. The records already exist in `state.json`, which is not committed. The section is generated, never authored, and every authored byte keeps its place, so the purpose of the rule, an authored plan that execution does not reformat, holds. | plan-item-stages-table | yes |

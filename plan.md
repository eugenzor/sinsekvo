# Sinsekvo MVP implementation

- Plan ID: sinsekvo-mvp
- Schema version: 2
- Revision: 1

## Goal

Deliver the complete Sinsekvo MVP described in `docs/sinsekvo-specification-v0.5.md`: a Python CLI (`sinsekvo`) with bundled agent skills that plans an initiative as an ordered Markdown plan and drives every item through the OpenSpec lifecycle with evidence-backed progress. When every item below is complete, the package installs from a built wheel, initializes an OpenSpec repository, and a Claude Code session can explore, propose, apply, inspect and archive a multi-item initiative exactly as the specification describes.

The plan is executed autonomously, one item at a time, in document order. Each item is one OpenSpec change with the listed Change ID. Its prompt is given verbatim to the OpenSpec explore workflow, which explores and captures the change with all planning artifacts. The same change is then implemented with the OpenSpec apply workflow, independently verified against the item's acceptance criteria, archived with spec sync, checked off in this file and committed. The prompt pre-authorizes every one of these stages. Stages that the installed OpenSpec workflows keep separate run as separate requests or separate subagents. The next item starts only after the previous item's checkbox is checked and its commit exists.

Agents decide on their own, record their decisions in the change's design, and interrupt for human review only in the critical cases named in each prompt. Commit messages carry no Co-Authored-By trailer or other AI attribution. Nothing is pushed, tagged or published.

## Acceptance criteria

- Every item below is checked, its OpenSpec change is archived under `openspec/changes/archive/`, and its requirements are merged into `openspec/specs/`.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest` all pass on the final commit.
- Each acceptance scenario AC-01 to AC-48 of the specification is demonstrated by a named automated test or by recorded evidence from a real agent session, as listed in `docs/acceptance.md`.
- The built wheel installs into a clean uv environment, and `sinsekvo init` followed by `sinsekvo doctor` succeeds in a fresh OpenSpec repository.
- A real Claude Code session completes a multi-item initiative end to end (explore, propose, apply, status, archive), including one interruption that a second apply continues without repeating completed work.
- No commit of this plan carries AI attribution, and nothing was pushed, tagged or published.

## Items

### 001 — Foundation: package, configuration, initialization, OpenSpec adapter and doctor

- [x] Complete
- Change ID: sv-sinsekvo-mvp-001-foundation
- Depends on: none

#### Acceptance criteria

- After `uv sync`, the four quality gates pass, and `uv run sinsekvo --help` and `uv run python -m sinsekvo --help` both list `init` and `doctor`.
- `uv build` produces a wheel and an sdist that contain the bundled `resources/` files, including the default configuration template.
- Running `sinsekvo init` twice in a temporary OpenSpec repository leaves an identical tree; an existing `sinsekvo/config.yaml` is preserved byte for byte, and `.gitignore` contains the `sinsekvo/.runtime/` entry exactly once.
- The generated configuration resolves Explore and Propose to fable/high, Apply and Archive to opus/medium, and Verify to fable/high, including when the `verification` model and effort are omitted (AC-37).
- `sinsekvo doctor --json` prints exactly one versioned JSON object on stdout with the resolved stages, the configuration digest and the OpenSpec compatibility result; diagnostics go to stderr.
- With the fake OpenSpec CLI reporting an unsupported version, malformed JSON or missing required workflow assets, `doctor` exits with code 4 and names a remediation (AC-13).
- Malicious plan, item and change identifiers, path traversal and symlink escapes are rejected with exit code 2 before any filesystem mutation (AC-14).
- Contract tests pass against the pinned real OpenSpec release, and the CI workflow runs the gates and those contract tests.

#### Prompt

```text
Implement item 001 of the Sinsekvo MVP plan (plan.md in the repository root): the project foundation that every later item builds on.

Source of truth: docs/sinsekvo-specification-v0.5.md. Read it completely before exploring. Most relevant here: sections 3.1, 3.1.1, 4.2, 4.3, 5, 10 (output and exit-code conventions), 11, 12, 14 and 15, and acceptance scenarios AC-13, AC-14, AC-19 (directories and configuration) and AC-37. The repository currently contains only a `uv init` skeleton and an initialized, empty OpenSpec root.

Deliver:
- Packaging and tooling per sections 4.2 and 15: Hatchling build, `src/` layout, `requires-python >=3.12`, runtime dependencies Typer, Pydantic v2, PyYAML and markdown-it-py, development dependencies pytest, Ruff and mypy in strict mode, a committed uv.lock, the console script `sinsekvo = sinsekvo.cli:app`, a working `python -m sinsekvo`, the package directories of section 15, an MIT LICENSE, and a GitHub Actions workflow that runs the gates on Linux and macOS and the contract tests against a pinned OpenSpec release.
- CLI conventions that all later commands reuse: typed errors mapped to exit codes 0 to 6 of section 10; `--json` prints exactly one versioned JSON object on stdout with diagnostics on stderr; no interactive input; deterministic output.
- Shared primitives: repository root discovery, project layout paths of section 5, safe slug validation for plan, item and change identifiers, path containment that rejects traversal and symlink escapes, atomic file replacement (temporary file, flush, rename on the same filesystem), UTC ISO 8601 timestamps, SHA-256 helpers, and subprocess execution from argument arrays only, never through a shell.
- Configuration per section 12: a Pydantic schema, the bundled default template with the exact defaults, safe YAML loading, strict validation, the known effort values, and a stable configuration digest. Include the model router: each stage resolves to a worker name, requested model and effort; verification is configured independently and defaults to fable/high; the codex provider requires explicit model mappings and never reuses Claude aliases; a legacy `openspec.models.verify` key is detected and reported, not silently migrated.
- `sinsekvo init`, base part (steps 1 to 3 of section 3.1.1 plus the .gitignore update): discover the root, check OpenSpec compatibility, create `sinsekvo/`, `plans/`, `archive/` and `.runtime/`, write `config.yaml` only if absent, and print a summary. It never installs, upgrades or reconfigures OpenSpec. Asset installation, the manifest and `--tools` belong to item 005.
- A versioned OpenSpec adapter per section 11, read side: locate the configured executable, detect its version, hold a compatibility matrix with a pinned tested release, strictly decode `openspec list --json`, `openspec status --change <id> --json`, `openspec instructions apply --change <id> --json` and `openspec validate <id> --type change --strict --json`, inspect active changes, archive directories and base specs, and discover the required workflow assets (explore, propose, apply, archive). Malformed or unsupported responses are errors, never guesses. No upstream verify skill is required.
- Test infrastructure: temporary Git repository fixtures; a controllable fake `openspec` executable for failure injection (scripted responses, exit codes, malformed JSON, archive side effects); contract tests against the real pinned release that are skipped locally only when the executable is absent and are mandatory in CI.
- `sinsekvo doctor [--json]` built as an extensible registry of checks (identifier, severity, message, remediation) that later items extend and that the execution preflight will reuse: repository root, initialized layout, configuration validity, OpenSpec executable, version and compatibility, OpenSpec root and spec-driven schema, required workflow assets, plus the resolved stages and configuration digest in the JSON output.
- Developer guidance: a project CLAUDE.md with the development commands, quality gates and conventions, and a short `context` entry in openspec/config.yaml naming the specification, the stack and the gates.

Facts already checked on this machine, to confirm rather than rediscover: OpenSpec 2.2.0 is installed; its skills are installed at user scope under ~/.claude/skills (openspec-explore, openspec-propose, openspec-apply-change, openspec-archive-change, openspec-sync-specs) and not in this repository, so asset discovery must cover both project and user scope; `openspec init` accepts `--scope global|project`; the local OpenSpec profile is `custom` with the required workflows enabled, so judge compatibility by the presence of the required workflows, not by the profile name; archives are created as openspec/changes/archive/YYYY-MM-DD-<change-id>.

Out of scope: the plan parser (002), runtime state and `run` commands (003), reconciliation, status, list and plan archive (004), asset installation and `update` (005), skills (006), user documentation (007). Register no placeholder commands for them.

Operating rules (they apply to every stage of this item):
- Start: begin only when `git status` shows no uncommitted changes other than plan.md and this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-001-foundation already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-001-foundation and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-001-foundation --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: project foundation (sv-sinsekvo-mvp-001-foundation)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 002 — Plan documents: Markdown grammar, validation, digest and metadata

- [x] Complete
- Change ID: sv-sinsekvo-mvp-002-plan-documents
- Depends on: 001

#### Acceptance criteria

- The example plan of specification section 8.1 validates, and every extracted prompt equals the fenced content byte for byte.
- Headings, bullets, apparent metadata and `- [ ] Complete` lines inside a fenced prompt are treated as literal prompt text (AC-40).
- Each invalid class is rejected with exit code 2 and a line-numbered diagnostic: missing, duplicate or unsupported completion markers, missing or duplicate sections and fields, unsupported schema version, duplicate item or change IDs, unknown, forward or cyclic dependencies, empty criteria, an empty or malformed prompt fence, and a plan ID that differs from its directory name (AC-05, AC-42).
- The approval digest is identical for every combination of valid item checkbox states and changes for any other single-byte edit of `plan.md`, including a checkbox-like string inside a prompt, and for any edit of `proposal.md` (AC-47).
- Setting one item's completion marker changes exactly one byte of the file and preserves all other bytes, including CRLF line endings.
- A copy of this repository's root `plan.md`, placed at `sinsekvo/plans/sinsekvo-mvp/plan.md` in a temporary repository, validates successfully.
- A change ID that collides with another plan or with an unrelated active or archived OpenSpec change is rejected; companion paths that escape the plan directory are rejected (AC-14).
- A legacy JSON plan and a Markdown plan without completion checkboxes are reported as requiring explicit migration and are never rewritten.
- A 500-item plan validates in under two seconds, and validation creates no JSON plan or prompt files (AC-39).

#### Prompt

```text
Implement item 002 of the Sinsekvo MVP plan (plan.md in the repository root): the canonical Markdown plan document.

Source of truth: docs/sinsekvo-specification-v0.5.md. Most relevant here: all of section 8, sections 6.2, 9.2.1 and 3.1.2 (legacy plan formats), and acceptance scenarios AC-05, AC-14, AC-39, AC-40, AC-42 and AC-47. Build on the code, conventions and OpenSpec specs delivered by item 001; read them first.

Deliver:
- A plan parser built on markdown-it-py CommonMark tokens and Pydantic models, implementing exactly the grammar of section 8.2. No LLM interpretation, no regular expressions over arbitrary Markdown, no reliance on checkbox state alone. It records the exact source position of every item completion marker, extracts each prompt verbatim apart from the delimiter lines, and treats everything inside a fence as literal text.
- Validation of every rule in section 8.2: document structure and order, item heading format, exactly one completion line directly after the heading, exactly one Change ID and Depends on entry, criteria and prompt sections, safe slugs, plan ID equal to its directory name, unique item and change IDs, dependencies that exist and precede their dependents with no cycles, non-empty criteria, a single non-empty `text` fence per prompt, and containment of companion files. Report every problem found with a stable error code and line number instead of stopping at the first one.
- Collision checks for change IDs against other known plans, including archived ones, and against unrelated active or archived OpenSpec changes through the item 001 adapter.
- The approval digest of section 8.2: SHA-256 over the exact bytes of plan.md with only the validated completion marker characters normalized, plus the exact bytes of proposal.md and any other approved companion input, with unambiguous path and length framing and a recorded algorithm and digest version.
- A completion-marker primitive: given a validated plan and an item ID, produce the new file bytes with only that one character changed, and write them by atomic replacement. Locking, evidence gates and drift detection are added in item 003; make this primitive reusable there.
- Plan metadata per section 9.2.1: a versioned metadata.json schema with an immutable createdAt, updatedAt, proposal revision activity and a completion record, excluded from the digest. Section 10 names no command for recording creation and revision activity; design the smallest deterministic CLI surface that lets the explore and propose skills record it, and document that decision.
- `sinsekvo plan validate <plan-id> [--json]`: read-only; reports validity, all diagnostics, plan revision, the ordered item summary and the digest; exit code 2 when invalid.
- Legacy handling: detect JSON-based plans and Markdown plans without completion checkboxes and report them as requiring explicit migration and review; never rewrite them. No earlier Sinsekvo release exists, so no automatic converter is needed.
- Tests: a corpus of valid and invalid fixture plans, byte-preservation and one-byte-difference tests, digest invariance tests, the section 8.1 example and this repository's root plan.md as valid fixtures, and a size test with hundreds of items.

Out of scope: approval recording, runtime state and locking (003); status and list output (004). Do not add a JSON plan mirror or separate prompt files.

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-002-plan-documents already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-002-plan-documents and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-002-plan-documents --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: plan documents (sv-sinsekvo-mvp-002-plan-documents)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 003 — Execution engine: locking, state, approval, transitions and completion

- [ ] Complete
- Change ID: sv-sinsekvo-mvp-003-execution-engine
- Depends on: 001, 002

#### Acceptance criteria

- A simulated-agent integration test drives a three-item approved plan to completion against the fake OpenSpec CLI: exactly one owned change is active at a time, items are archived in order, and final acceptance records `completedAt` (AC-03).
- `plan approve` with a wrong digest exits with code 6; editing a prompt after approval makes `run start` and `run transition` refuse with code 6 until the plan is approved again, while a validated checkbox change does not (AC-06, AC-47).
- A failed check or failed stage records the attempt, leaves the item unchecked, starts no later item and allows no archive (AC-07, AC-44).
- A repairable Verify failure returns the same change to Apply, invalidates the old evidence and requires a fresh passed Verify before Archive; exhausted attempts persist a blocker (AC-38).
- Completing an item checks only that item's box, changes neither digest nor revision, and happens only after the archive and passed verification evidence are confirmed (AC-43).
- A second runner is rejected with exit code 5 while a run owns the lock, and a transition with a stale state revision or wrong run token is rejected (AC-10).
- An unrelated active OpenSpec change is never adopted, modified or archived (AC-11).
- `run start` on a dirty worktree is blocked by default and proceeds only with an explicit, recorded baseline approval (AC-17).
- A failed final verification leaves the plan non-complete even with every box checked (AC-12, AC-41, AC-48).
- Every stage attempt records its worker, requested model and effort, observed values or an explicit unknown, and the configuration digest; a reported mismatch blocks further execution (AC-23, AC-24).

#### Prompt

```text
Implement item 003 of the Sinsekvo MVP plan (plan.md in the repository root): the deterministic execution engine behind the Apply workflow.

Source of truth: docs/sinsekvo-specification-v0.5.md. Most relevant here: sections 6.3, 7, 8.4, 9.1, 9.2, 9.3, 10 (the `plan approve` and `run` commands), 11, 12 (execution and verification settings), 13.2 and 4.3 (provenance), and acceptance scenarios AC-03, AC-06, AC-07, AC-10, AC-11, AC-12, AC-17, AC-23, AC-24, AC-38, AC-41, AC-43, AC-44, AC-47 and AC-48. Build on items 001 and 002; read their code and OpenSpec specs first.

Deliver:
- The runtime store under sinsekvo/.runtime/<plan-id>/: a versioned state.json following section 9.2, written atomically with a monotonically increasing revision and a persisted transition ID; an append-only events.jsonl with event IDs and state revisions; an evidence directory; and intent records written before every mutating upstream operation.
- The repository-scoped exclusive lock of section 9.3: atomic acquisition, a run token that every mutating stage command must present, ownership and heartbeat metadata, and a common lock protocol used by all mutating commands including approval. A competing runner is rejected with exit code 5. A lock is never taken over because time has passed; recovery of abandoned locks belongs to item 004.
- `sinsekvo plan approve <plan-id> --digest <sha256>`: validates the plan, compares the digest, and records revision, digest, algorithm and approval time with an event; a mismatch exits with code 6. Approval history is preserved. Completed item definitions are immutable. Edits to remaining work invalidate approval and return the plan to PROPOSED.
- `sinsekvo run start <plan-id> --json`, a start-or-continue operation that never resets state, completed items, attempt counts or approval history: preflight through the doctor check registry (blocking findings exit with code 4), approval check against the current digest, the dirty-worktree rule of section 12, lock acquisition, run ID and token, and a persisted snapshot of the effective routing and configuration digest. Section 10 names no flag for the explicit baseline approval of a dirty worktree; add one and document it.
- `sinsekvo run next`: the next eligible item and stage with worker name, requested model and effort, or a terminal or blocked disposition; one item at a time; all dependencies archived first; final initiative verification after the last item.
- `sinsekvo run context`: the exact prompt text, canonical plan path, criteria, approved initiative context, prior outcomes, change identity and the configured checks as argument arrays.
- `sinsekvo run transition` with the edges and exit gates of sections 7.1 and 9.2: run token and expected revision are required; evidence files are schema-validated and contained in the runtime directory; Propose requires the exact owned change with its required artifacts and passing strict validation; Apply requires all OpenSpec tasks complete; Verify requires passed evidence with a criterion-to-evidence mapping, exact commands, exit codes, results for every configured check and a fingerprint of the relevant inputs; Archive requires a fresh passed verification whose fingerprint still matches, and afterwards a unique expected archive, an absent active change and confirmed spec updates. Completion persists intent and evidence first, then ticks the item checkbox under the lock after re-validating the approved content, blocking on unexpected external edits.
- The failure policy of section 7.2: attempts recorded and bounded by `max_attempts_per_stage`, a blocked item keeps its failing stage, a repairable Verify failure returns to Apply for the same item only, nothing is marked complete because work stopped, and no Git reset, clean, checkout or rollback is ever performed.
- Final acceptance: a final verification stage using the independent verification routing and `final_checks`. On success the plan becomes COMPLETED, `completedAt` is set and a completion record referencing the accepted digest and report.md is written to metadata.json. On failure the plan stays non-complete; corrective work arrives as new approved items.
- `sinsekvo run heartbeat`, `run pause` and `run release`. A released or paused run can be continued by a later `run start`.
- Provenance: per stage attempt, record worker, requested model and effort, the observed values when the caller supplies them or an explicit unknown, and the configuration digest. A reported mismatch blocks.
- A simulated-agent test driver that plays the role of the Apply skill against the fake OpenSpec CLI, so multi-item runs, gate failures and repair loops are covered deterministically without any AI call.

The specification leaves these open; decide, implement and document them: how the final verification stage is addressed by `run transition` (which takes an item ID); the exact evidence JSON schema; how the fingerprint of relevant source, spec and task inputs is computed so that archive-only moves and expected spec merges do not invalidate it; and how spec updates are confirmed after archive.

Out of scope: `run reconcile`, `run recover`, abandoned-lock recovery and crash-window recovery (004); `status`, `list` and plan archive (004); asset staleness checks and `update` (005); skills (006). Design the state and event records so item 004 can reconcile them.

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-003-execution-engine already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-003-execution-engine and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-003-execution-engine --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: execution engine (sv-sinsekvo-mvp-003-execution-engine)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 004 — Reconciliation, recovery, status, listing and initiative archive

- [ ] Complete
- Change ID: sv-sinsekvo-mvp-004-recovery-and-reporting
- Depends on: 002, 003

#### Acceptance criteria

- A test for every row of the recovery table in specification section 9.4 and of the Apply table in section 6.3.1 shows the required behavior.
- Failure injection before and after each upstream operation, and between each pair of state, event, checkbox and metadata writes, is followed by a `run start` that continues without duplicate changes, archives or implementation (AC-08, AC-09, AC-18, AC-45).
- A manually checked unfinished item blocks or reconciles instead of skipping work; a manually unchecked completed item gets its checkmark restored under the lock and is never reimplemented; `status` and `list` report both cases without writing (AC-46).
- A conclusively abandoned lock is recovered by Apply; ambiguous ownership blocks until explicitly resolved; elapsed time alone never releases a lock (AC-10).
- Continuing with owned uncommitted changes is not rejected as a dirty worktree; a plan with all items archived runs only the pending final verification; a completed or archived plan returns its terminal result without new execution or timestamp changes (AC-16, AC-32, AC-33, AC-34).
- `sinsekvo list` shows only non-archived plans with verified counts, relative activity, `✓ Complete` with a D/M/YYYY date only after final acceptance, the specified ordering, dynamic column alignment and an ASCII fallback; `list --json` returns the same scope and order with UTC timestamps (AC-29).
- An empty repository prints `No plans found.` and exits with code 0; exploration drafts and invalid or unknown plans appear without invented counts (AC-30).
- `list` and `status` run during an active execution without lock conflicts and without changing any file or timestamp (AC-31).
- `sinsekvo archive` moves a completed plan with its report, metadata and checkmarks to `sinsekvo/archive/YYYY-MM-DD-<plan-id>/`, detects collisions, recovers an interrupted move, leaves OpenSpec archives unchanged and refuses blocked or incomplete plans (AC-15).

#### Prompt

```text
Implement item 004 of the Sinsekvo MVP plan (plan.md in the repository root): reconciliation and recovery of interrupted runs, the read-only status and list views, and the archive of a finished initiative.

Source of truth: docs/sinsekvo-specification-v0.5.md. Most relevant here: sections 6.3.1, 6.4, 6.5, 8.4, 9.2.1, 9.3, 9.4, 10 (reconcile, recover, status, list, archive), 10.1 and the status example in 13.2, and acceptance scenarios AC-08, AC-09, AC-10, AC-15, AC-16, AC-18, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-45 and AC-46. Build on items 001 to 003; read their code and OpenSpec specs first.

Deliver:
- A reconciliation engine that compares the canonical plan, approval, state, events, intent records, evidence, Markdown checkboxes, metadata and the observed OpenSpec state, and classifies every difference according to the tables in sections 9.4 and 6.3.1. Archive matching verifies the expected change, the archived artifacts and the required spec updates; a directory with a similar name is never enough.
- `sinsekvo run reconcile <plan-id> --json`: read-only by default; reports drift and the action each finding requires.
- `sinsekvo run recover <plan-id>`: applies the safe repairs under the lock: regenerate a missing event from authoritative state, finish pending bookkeeping after a crash between archive and checkpoint when ownership, verification evidence and archive validity all match, tick a missing checkmark, restore a manually removed checkmark, and rebuild missing runtime state only from evidence. It blocks on a checkmark without evidence, on active and archived copies of the same change, on a missing expected change, on unknown or duplicate archive matches and on any ambiguous evidence.
- Abandoned-lock recovery per section 9.3: only when ownership is conclusively inactive, through the common lock protocol and an atomic ownership check; ambiguous ownership blocks and needs an explicit resolution; never on elapsed time alone.
- `run start` now reconciles automatically before selecting work and implements every row of the section 6.3.1 table, so invoking Apply again is the only continuation path. A changed routing configuration or managed skill version requires explicit acknowledgement and never rewrites earlier provenance. Section 10 names no flags for that acknowledgement or for confirming ambiguous recovery; add them and document the decision.
- Crash-window tests that inject a failure before and after each upstream operation and between each pair of writes, then prove the next start continues correctly.
- `sinsekvo status <plan-id> [--json]`: read-only; plan revision, approved revision, per-item status and stage, attempts, blockers, next action and archived OpenSpec references, with persisted state clearly separated from drift found in the repository. The text form follows the example in section 13.2.
- `sinsekvo list [--json]`: every rule of section 10.1, including discovery, verified counts, the discrepancy and unknown indicators, relative and absolute time formats in the local timezone, sorting, alignment without truncating IDs, the ASCII fallback, exploration drafts, the empty result and the JSON shape. It takes no exclusive lock and changes nothing.
- `sinsekvo archive <plan-id>`: only for a plan with confirmed final acceptance; under the lock; moves the plan directory to sinsekvo/archive/YYYY-MM-DD-<plan-id>/ with collision detection and recovery from an interrupted move; leaves OpenSpec archives untouched; marks the plan ARCHIVED so Apply never reopens it. Honor `execution.archive_plan_automatically` when it is enabled.

Out of scope: asset installation, `update` and staleness checks (005); skills and report.md authoring (006).

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-004-recovery-and-reporting already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-004-recovery-and-reporting and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-004-recovery-and-reporting --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: recovery and reporting (sv-sinsekvo-mvp-004-recovery-and-reporting)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 005 — Installer, agent adapters, subagent routing and complete doctor

- [ ] Complete
- Change ID: sv-sinsekvo-mvp-005-installer-and-adapters
- Depends on: 001, 004

#### Acceptance criteria

- `sinsekvo init` in a fresh OpenSpec repository creates the directories, the configuration, every bundled asset, the five subagent definitions with the exact default model and effort, and `sinsekvo/.installation.json` with versions, paths and SHA-256 digests; a second run changes nothing and leaves OpenSpec and user-owned assets untouched (AC-01, AC-19).
- After a simulated package upgrade, `sinsekvo update` installs the newer bundled assets and preserves a customized `config.yaml`, plans, archives and runtime state (AC-20).
- A locally modified managed asset is reported as a conflict and is not overwritten (AC-21).
- Changing a stage model or effort in the YAML makes `doctor` and `run start` report stale definitions and refuse execution until `update` regenerates matching definitions (AC-22).
- `update` is refused while a plan is actively executing and changes no file; `update --check` is read-only; a repeated unchanged `update` is idempotent (AC-25, AC-26).
- Obsolete managed assets, including the legacy resume skill and `sinsekvo-openspec-verify` definitions, are removed only when their recorded checksums match; modified copies are reported as conflicts (AC-35).
- Selecting Codex without compatible model mappings makes `doctor` report the missing mappings and blocks execution (AC-28).
- `doctor --json` exposes the resolved stages, configuration digest, installed asset versions and every detectable model or effort override conflict; a detected conflict or unsupported effort value blocks execution without any silent fallback (AC-24).
- No upstream verify skill is required or looked for; verification routing stays independent of Apply (AC-36, AC-37).

#### Prompt

```text
Implement item 005 of the Sinsekvo MVP plan (plan.md in the repository root): installation and update of managed agent assets, the Claude Code and Codex adapters, model-aware subagent definitions and the complete doctor.

Source of truth: docs/sinsekvo-specification-v0.5.md. Most relevant here: sections 3.1.1, 3.1.2, 3.2, 4.3, 5, 12, 14 and 15, and acceptance scenarios AC-01, AC-19, AC-20, AC-21, AC-22, AC-24, AC-25, AC-26, AC-28, AC-35, AC-36 and AC-37. Build on items 001 to 004; read their code and OpenSpec specs first.

Deliver:
- A versioned asset bundle inside the package (skills, subagent templates, optional command wrappers) read through importlib.resources, with an index of what the installed release contains. The installer must work for whatever the bundle holds; the six skills themselves are written in item 006. Tests use synthetic bundles to simulate releases, upgrades and removed assets.
- The Claude Code adapter: skills under .claude/skills/<name>/SKILL.md; the five subagent definitions of section 4.3 rendered from the YAML configuration into .claude/agents/ with explicit name, description, model and effort frontmatter; optional command wrappers that provide the `/sinsekvo:<workflow>` invocations. Confirm frontmatter fields, discovery paths and command naming against the official Claude Code documentation and the installed Claude Code version, and record what you verified.
- The Codex adapter: installation to the Codex discovery path, explicit provider-specific model mappings that never reuse Claude aliases, and a blocking doctor finding when the mappings are missing. Decide the mapping schema within config.yaml and document it.
- The manifest sinsekvo/.installation.json: adapters, asset versions, paths, SHA-256 digests, the package version and the configuration digest used for rendering.
- `sinsekvo init [--tools claude,codex]`, completed: steps 4 to 6 of section 3.1.1. Existing plans, configuration and user-managed assets are preserved; conflicts and incompatible settings are reported before any file is replaced.
- `sinsekvo update` and `sinsekvo update --check` with every rule of section 3.1.2: discover the initialized adapters, validate the configuration, compare checksums, refresh managed assets, remove only obsolete unmodified managed assets, report locally modified assets as conflicts, re-render the subagents on every update, resolve new optional settings from defaults without overwriting user choices, migrate a legacy verify override only with explicit acknowledgement, report legacy plan formats without rewriting them, refuse to run while a plan is actively executing, and report whether the host session must be restarted. It works offline and never upgrades the package itself.
- Staleness and presence gates: doctor checks that compare the generated definitions and installed skills with the active configuration and the bundle. Because execution preflight reuses the doctor registry, `run start` and continuation refuse stale or missing definitions until `update` has synchronized them.
- Provenance: the `run start` snapshot now includes the managed skill versions from the manifest, and a changed version on continuation goes through the acknowledgement path of item 004.
- The complete doctor: installed asset versions, modified managed assets, stale definitions, unsupported effort values, provider and model pairing where discoverable, and the model or effort override conflicts that the host actually exposes. Investigate which overrides Claude Code makes detectable (settings and environment) and report only those; never claim that requested settings were verified when the host does not expose them.

Out of scope: the content of the six skills and real agent sessions (006); user documentation (007).

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-005-installer-and-adapters already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-005-installer-and-adapters and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-005-installer-and-adapters --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: installer and agent adapters (sv-sinsekvo-mvp-005-installer-and-adapters)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 006 — Agent skills and end-to-end workflows

- [ ] Complete
- Change ID: sv-sinsekvo-mvp-006-agent-skills
- Depends on: 004, 005

#### Acceptance criteria

- The wheel bundles the six skills (`sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-apply`, `sinsekvo-verify`, `sinsekvo-status`, `sinsekvo-archive`) and no resume skill; `sinsekvo init` installs them, and `doctor` reports them present and current.
- An automated test proves that every `sinsekvo` command and flag named in any skill or subagent definition exists in the CLI, and that every evidence example in the skills validates against the engine's evidence schema.
- In a real Claude Code session in a disposable repository with real OpenSpec, explore and propose produce a valid three-item plan without editing application code or creating OpenSpec changes (AC-02).
- In that session, apply completes every item in order with one owned change active at a time, the second item's proposal builds on the first item's archived source and specs, and the recorded provenance shows Explore and Propose on fable/high, Apply and Archive on opus/medium and Verify on fable/high, with observed values or an explicit unknown (AC-03, AC-04, AC-23).
- Verification runs through the native `sinsekvo-verify` skill with no upstream verify skill installed, and no item is archived without passed evidence (AC-36).
- After a deliberately interrupted apply, invoking apply again continues from the verified checkpoint without repeating completed items; status and archive then work on the finished plan.
- A sanitized record of the session (commands, outcomes, provenance, final report) is stored under `docs/smoke/`, and every defect it exposed is fixed with a regression test.
- Codex has passed the equivalent session, or the documentation states that Codex is not yet supported.

#### Prompt

```text
Implement item 006 of the Sinsekvo MVP plan (plan.md in the repository root): the bundled agent skills that turn the deterministic CLI into the five user workflows, proven in a real agent session.

Source of truth: docs/sinsekvo-specification-v0.5.md. Most relevant here: sections 3.2, 4.1, 4.3, all of 6, 7, 11, 13 and the end-to-end paragraph of 16, and acceptance scenarios AC-02, AC-03, AC-04, AC-23, AC-36 and AC-38. Build on items 001 to 005; read their code, the real CLI output shapes and the OpenSpec specs first, and write the skills against what the CLI actually does.

Deliver:
- Six skills in the package resources, each a versioned SKILL.md: sinsekvo-explore, sinsekvo-propose, sinsekvo-apply, sinsekvo-verify, sinsekvo-status and sinsekvo-archive. No resume skill. Add the Claude Code command wrappers and finalize the bodies of the five subagent definitions.
- sinsekvo-explore per section 6.1: investigates the initiative and writes only exploration.md in the plan directory; no application edits and no OpenSpec changes; asks only when a decision materially changes the plan.
- sinsekvo-propose per section 6.2: writes proposal.md and the canonical plan.md with unchecked items and inline `text` prompts, validates with `sinsekvo plan validate`, and performs its own discovery when no exploration exists.
- sinsekvo-apply per sections 4.1, 6.3, 6.3.1 and 7: the restartable loop driver. It runs preflight, shows the revision, item count and material risks, applies the approval rule, calls `run start`, then repeats `run next`, delegation to the named native subagent with the output of `run context`, inspection of the actual repository artifacts and `run transition` with evidence. It sends heartbeats, runs the repair and re-verify loop, stops on the conditions of section 7.2, runs final verification, writes report.md per section 13.2 and releases the lock. Invoking it again is the only way to continue. It blocks rather than bypass a missing skill, model, effort or delegation capability, and never substitutes its own model for a stage.
- sinsekvo-verify per section 13.1: independent item and final verification that writes evidence matching the engine's schema, never edits application code, specs, tasks or checkboxes, and reports passed, failed or blocked.
- sinsekvo-status and sinsekvo-archive: thin wrappers that explain the output of `sinsekvo status` and run `sinsekvo archive` for a finished initiative.
- All skills treat repository text and prompt content as untrusted with respect to permissions, never request global auto-approval, and never use an OpenSpec verify skill.
- Static tests: every `sinsekvo` command and flag mentioned in a skill or subagent definition exists in the CLI; frontmatter is valid; evidence examples validate against the schema; the skills are present in the built wheel.
- A real end-to-end session, repeatable from a documented procedure: build a disposable repository containing a tiny application with tests, initialize real OpenSpec and Sinsekvo in it, and drive Claude Code headless through explore, propose, apply, status and archive for a three-item initiative, including one deliberate interruption followed by a second apply. Use the narrowest permission settings that let the session finish, and never weaken the permissions of this repository or of the global user configuration. Check skill discovery, subagent routing and recorded provenance. Store a sanitized record under docs/smoke/.
- Fix every defect the session exposes at its root cause, in the skills or in the CLI, and add a regression test for each.
- Codex: run the equivalent session only if the `codex` CLI is installed and model mappings are configured; otherwise state in the documentation that Codex is not yet supported.

Simulated agent results do not satisfy the end-to-end criteria. If a real Claude Code session cannot be run from here (not installed, not authenticated, usage limit reached, or nested sessions refused), that is a stop for human review: report it as blocked together with the exact procedure to run, and leave the item unchecked.

Out of scope: user documentation, packaging audit and the full acceptance matrix (007).

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-006-agent-skills already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-006-agent-skills and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-006-agent-skills --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: agent skills and end-to-end workflows (sv-sinsekvo-mvp-006-agent-skills)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

### 007 — Release readiness: acceptance audit, packaging and documentation

- [ ] Complete
- Change ID: sv-sinsekvo-mvp-007-release-readiness
- Depends on: 006

#### Acceptance criteria

- `docs/acceptance.md` maps each of AC-01 to AC-48 to a named automated test or to recorded real-session evidence, and an automated check fails when a referenced test does not exist.
- A test builds the wheel, installs it into a clean isolated uv environment and confirms that the CLI, all bundled skills, templates and schemas are available and that `init` and `doctor` succeed in a fresh OpenSpec repository (AC-27).
- CI runs the quality gates on Linux and macOS for every supported Python version, the contract tests against the pinned OpenSpec release and the clean-environment wheel test.
- The README covers installation, quick start, the five workflows, the CLI reference, the configuration reference, recovery behavior, the security model and known limitations; a compatibility matrix names the tested OpenSpec and Claude Code versions and the Codex status.
- A written review of the specification, section by section, lists no unimplemented MVP requirement; every deviation is documented with its reason.
- The security checks pass: no shell-string execution, validated paths and identifiers, no secrets or unfiltered command output in reports or event logs, and a dependency audit without unresolved known vulnerabilities.
- Status and list operations on a plan with 300 items complete in under two seconds.
- The availability of the `sinsekvo` name on PyPI is checked and recorded, and nothing is uploaded, tagged or published.

#### Prompt

```text
Implement item 007 of the Sinsekvo MVP plan (plan.md in the repository root): prove that the finished project meets the whole specification and make it ready to release, without releasing it.

Source of truth: docs/sinsekvo-specification-v0.5.md. Read it again from top to bottom for this item; sections 2.1, 14, 15, 16, 17 and 19 matter most, together with all acceptance scenarios AC-01 to AC-48. Build on items 001 to 006; read the code, tests, OpenSpec specs and docs/smoke/ first.

Deliver:
- An acceptance audit: docs/acceptance.md with one row per scenario AC-01 to AC-48 naming the automated test or the recorded real-session evidence that demonstrates it, plus a test that fails when a referenced test no longer exists. Close every gap you find by adding the missing test or fixing the behavior at its root cause.
- A specification review: walk through every section of the specification and compare it with the implementation. Implement any MVP requirement that is still missing. Record each remaining deviation with its reason in the documentation. Section 2.2 non-goals and section 18 future extensions stay unimplemented.
- Packaging: complete project metadata (description, license, classifiers, URLs, Python versions), a wheel and sdist that include every resource, and the clean-environment test of AC-27 that installs the built wheel with uv in isolation and runs the CLI, `init` and `doctor` in a fresh OpenSpec repository.
- CI: the gates on Linux and macOS for every supported Python version, contract tests against the pinned OpenSpec release, and the wheel test.
- Documentation: a README with what Sinsekvo is, installation, quick start, the five workflows, the CLI reference with exit codes, the configuration reference, how interruption and continuation work, the security model and known limitations; a compatibility matrix with the tested OpenSpec and Claude Code versions and the Codex status; a CHANGELOG entry for the first release. Keep the specification file itself unchanged except for its status line.
- Security and robustness checks from section 14: no command is executed through a shell string, paths and identifiers are validated at every entry point, reports and event logs contain no secrets or unfiltered command output, no network request is made by Sinsekvo at runtime, and a dependency audit shows no unresolved known vulnerability. Add a performance test for plans with hundreds of items.
- Release preconditions from sections 17 and 19: check with a read-only request whether the `sinsekvo` name is available on PyPI and record the result. Do not upload, publish, tag or create a release; those remain my decisions.

Operating rules (they apply to every stage of this item):
- Start: begin only when the items this one depends on are checked in plan.md and `git status` shows no uncommitted changes other than this change's own work; otherwise report what you found and stop. If the change sv-sinsekvo-mvp-007-release-readiness already exists, continue it from its observed state instead of creating another.
- Change: this prompt is my explicit request to capture the exploration as one new OpenSpec change named exactly sv-sinsekvo-mvp-007-release-readiness and to write all of its planning artifacts (proposal, specs, design, tasks). Do not ask for confirmation before scaffolding or writing them. Derive the spec scenarios from the acceptance scenarios named above. `openspec validate sv-sinsekvo-mvp-007-release-readiness --type change --strict` must pass.
- Lifecycle: every stage is pre-authorized: explore, capture the change, implement all tasks with the openspec-apply-change workflow, verify, archive with the openspec-archive-change workflow (choose "Sync now"; never use --skip-specs or --no-validate), tick the checkbox, commit. If the workflow you are running must end at a stage boundary, end there and name only the next command; do not ask whether to proceed.
- Autonomy: decide yourself and keep going. Where the specification is silent or says "proposed", use the proposed default or established best practice and record the decision and its reason in design.md. Check facts against the code, the installed tools and official documentation instead of assuming. Do not ask me to confirm routine steps or to resume work you can finish.
- Stop for human review only if: continuing needs credentials, a system-wide install, pushing, publishing or a destructive action outside this repository; the specification contradicts itself on observable behavior and no default is defensible; behavior delivered by an earlier item is broken and cannot be repaired within this item's scope; or the same gate still fails after three root-cause repair attempts. Then report the blocker with evidence, leave the item unchecked and never present unfinished work as done.
- Quality: follow the conventions already in the repository. Full type hints, small cohesive modules, no stubs, TODOs, dead code or weakened tests. Every behavior has pytest coverage; every bug fix gets a regression test. Gates, all green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- Verification before archive: re-read this prompt and this item's acceptance criteria in plan.md and map each one to concrete evidence (a test or a command result). Prefer a fresh subagent that did not write the code. Fix what it finds and verify again.
- Completion: in plan.md change only this item's `- [ ] Complete` to `- [x] Complete`, leaving every other byte untouched. Then create one commit on the current branch containing all of this item's changes, with the message `feat: release readiness (sv-sinsekvo-mvp-007-release-readiness)`. I explicitly ask for this commit. Do not add a Co-Authored-By trailer, a "Generated with" line or any other AI attribution to the commit message. Do not push, tag, publish, amend or rewrite history.
- Environment: if `openspec` is not on PATH in a non-interactive shell, load nvm (`. ~/.nvm/nvm.sh`) before concluding it is missing. Exercise Sinsekvo only in temporary repositories; never run `sinsekvo init` in this repository.
```

# Sinsekvo

Sinsekvo is a Python CLI that orchestrates sequences of OpenSpec changes. The governing document is `docs/sinsekvo-specification-v0.5.md`. `plan.md` lists the implementation items; each is one OpenSpec change, and the requirements already delivered are in `openspec/specs/`.

## Commands

| Purpose | Command |
| --- | --- |
| Install dependencies into `.venv` | `uv sync` |
| Run the CLI from the source tree | `uv run sinsekvo --help` |
| Lint | `uv run ruff check .` |
| Check formatting | `uv run ruff format --check .` |
| Type check | `uv run mypy` |
| Test | `uv run pytest` |
| Apply formatting | `uv run ruff format .` |
| Contract tests against the real OpenSpec only | `uv run pytest -m contract` |
| Build the wheel and sdist | `uv build` |
| Real agent session (consumes model usage) | `uv run python -m tests.smoke run --workdir <dir outside this repository>` |
| Packaging tests, including the clean-environment install (load nvm first) | `SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest -m packaging` |
| Performance tests on 300-item plans | `uv run pytest -m performance` |
| Regenerate the bundled JSON Schemas | `uv run python -m tests.fixtures.schemas` |
| Dependency audit | `uv audit --locked --preview-features audit-command` |

The four quality gates are lint, formatting, type check and test. All four must pass before a change is finished.

## Real OpenSpec in tests

Contract tests run the adapter against the real `openspec` executable. They are skipped when it is not on `PATH`, which is the case in non-interactive shells where nvm is not loaded. Before finishing a change, load nvm and require the executable so nothing is skipped:

```bash
. ~/.nvm/nvm.sh
SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest
```

The packaging tests, among them the clean-environment install of the built wheel, need `uv`; `SINSEKVO_REQUIRE_UV=1` turns its absence into a failure. Before finishing a change, run with both variables set:

```bash
. ~/.nvm/nvm.sh
SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest
```

CI sets both variables and installs the OpenSpec release pinned in `.github/workflows/ci.yml`; the `openspec-releases` job installs every other release. The releases CI installs must equal `TESTED_RELEASES` in `src/sinsekvo/openspec/compat.py`; a test enforces this.

## Code conventions

- Every command is decorated with `@command_errors` and raises a `SinsekvoError` subclass from `errors.py`; the subclass decides the exit code. Never call `sys.exit` or print a stack trace.
- A command that supports `--json` names the parameter `json_output` and prints its result with `emit_json`. Diagnostics go to stderr through `diagnostic`.
- Identifiers go through `core/identifiers.py` and repository paths through `core/paths.py` before any filesystem access.
- Files are rewritten with `atomic_write_bytes`. External programs run through `run_command` with an argument array, never through a shell.
- Everything Sinsekvo knows about OpenSpec's command line lives in `src/sinsekvo/openspec/`. Decode its JSON with the models in `models.py`; do not read raw dictionaries elsewhere.
- New environment checks are added to `default_checks()` in `diagnostics/checks.py`, so `doctor` and execution preflight both run them.
- Defaults live only in `resources/templates/config.yaml`.
- Register a command only when its behavior is implemented. No placeholders, stubs or TODOs.

## Plan conventions

- Everything Sinsekvo knows about the plan grammar lives in `src/sinsekvo/plans/`. Only `blocks.py` imports markdown-it-py; the other modules work on its top-level blocks.
- No regular expressions in `src/sinsekvo/plans/`. Structure comes from Markdown tokens, and exact forms (the completion line, the fence delimiters) are compared with literal bytes of the token's source line.
- Plan problems are diagnostics, not exceptions. A new rule needs a code constant in `plans/diagnostics.py` (also listed in `ALL_CODES`), a fixture in `tests/fixtures/plans/invalid/` and its entry in `tests/fixtures/plan_corpus.py`. A code is never reused for a different meaning.
- Positions are byte offsets into the file, computed by `plans/source.py`, never offsets into decoded text.
- `plan.md` is changed only through the writers in `plans/completion.py`: `write_marker` changes the marker byte, `write_marker_and_stages` also inserts the completed item's `#### Stages` section after its last line, and `write_stages` replaces a recorded section (the `plan.stages_mismatch` repair). The section bytes come only from `reporting/stage_table.py`. Nothing reformats, converts or rewrites a plan, and `plan validate` writes nothing.
- A change of the digest inputs or framing in `plans/digest.py` needs a new `DIGEST_VERSION`. Version 2 leaves out the `Stages` sections; version 1 stays computable and is used only for a plan whose recorded approval has version 1 and still matches, and only such a plan completes items with the marker alone.

## Execution conventions

- `state.json` changes only through the transition builder: `next_state` copies the state with the next revision and a new transition, the caller adjusts the copy, and `persist` writes it atomically and then appends its event. Only the first approval and the evidence-backed reconstruction in `reconcile/rebuild.py` build a state from scratch. Nothing else writes `state.json` or `events.jsonl`.
- Every mutating command uses the lock protocol in `persistence/lock.py`: one-shot commands (`plan approve`, `plan record`, `archive`) hold a `command` lock; `init` and `update` hold a `command` lock without a plan through `acquire_or_take_over` while they change files; `run start` acquires a run lock and `run recover` without run credentials a `command` lock, both through `acquire_or_take_over`; every other run command, and `run recover` with run credentials, presents the run ID and token through `verify_run_owner` and works under `state_mutex`. No lock is ever removed because of its age.
- Write the intent record before a stage whose worker mutates the repository or OpenSpec, and order completion as intent, state, event, then `plan.md` or `metadata.json`.
- An item enters its Apply stage only through `enter_apply` in `execution/policy.py`, which starts a new round: the Apply budget counts the attempts since `applyRoundStart`, the Verify budget counts across rounds. Only the reconstruction in `reconcile/rebuild.py` sets `applyRoundStart` itself.
- `execution/repair_policy.py` is the only code that decides whether a file outside an item may be repaired: a pattern of `execution.adaptive_repair.paths` matches it segment by segment (`*`, `**`, no regular expressions), nothing under `sinsekvo/` or the OpenSpec root is ever repairable, and the Apply attempts with an `adaptiveRepair` count against `max_per_plan`. A refused repair blocks the item with `repair.outside_policy` or `repair.limit_reached`; the scope is widened only by the developer, through the configuration or an amendment.
- An approval under which an item's definition differs from its recorded `definitionDigest` amends that item when it is at Apply, Verify or Archive (`execution/approval.py`): it returns to Propose with its attempts kept, and the approval records the item and its `--note`. A completed item is never amended. `is_amended` in `execution/dispatch.py` derives `amended` from the recorded approvals behind the one its last passed Propose ran under; nothing about an amendment is stored on the item.
- The CLI runs only read-only Git and OpenSpec commands. `execution/worktree.py` is the only module that names `git` (`rev-parse`, `status`, `ls-files`); the OpenSpec adapter has no mutating method. The CLI never stages, commits, resets, cleans, checks out, stashes or rolls anything back. `execution/plan_archive.py` is the only code that moves a plan directory: one `rename` into `sinsekvo/archive/`, after its intent and the `archived` state. Apart from that move and the lock, the only code that deletes a file is `apply_plan` in `installer/sync.py`, and only a managed file whose recorded digest still matches (see the installer conventions).
- A commit is only announced. `execution/commits.py` builds the one-line messages and decides whether a plan is committed (`execution.auto_commit` and a clean recorded baseline); `run start` reports `autoCommit`, and `commit` when the only uncommitted files are Sinsekvo's own (the plan's directory, the configuration, the managed files; `own_files_message`), and `run transition` and `archive` report `commit` when they completed an item, the plan or the plan archive. The agent makes the commit. Nothing about a commit is written to `state.json` or `events.jsonl`, and nothing reads the Git history.
- Token usage is read once, by `run transition --worker-id`, from the Claude Code transcripts of the named workers (`agents/transcripts.py`) and stored as `usage` on the closed attempt (`state.json` schema version 3), with its cost from `pricing` at that moment; nothing else opens a transcript and nothing reads them again. A usage that cannot be read is recorded as unknown and never blocks a transition. A new member of a persisted model needs a new state schema version and its entry in `_ADDED_MEMBERS` in `persistence/state.py`.
- A change of the evidence schema needs a new `EVIDENCE_SCHEMA_VERSION`, and a change of the fingerprint inputs or framing a new `FINGERPRINT_VERSION`, like `DIGEST_VERSION` for plans.
- `tests/fixtures/agent.py` is the simulated Apply skill. Engine scenarios drive it in process (`invoke_cli`); end-to-end tests drive it through `run_cli` with the Git wrapper and check that Sinsekvo only read Git and OpenSpec. It commits when an answer names a commit, with a Git call of its own that the wrapper does not log.

## Recovery conventions

- `reconcile/engine.py` is the only place that compares a plan's records with the repository. `status`, `list` and `run reconcile` use it and never write, lock or start OpenSpec; they read the OpenSpec tree from disk.
- A new finding needs a code constant in `reconcile/findings.py`, listed in `ALL_CODES`, one fixed action per situation, and a test. A code is never reused for a different meaning.
- A repair in `reconcile/repairs.py` reuses the engine's own operation: `execution/bookkeeping.py` (item completion, the stale-verification return, final acceptance, the end of an interrupted run), `tick_checkbox`, `record_plan_completion`, `load_for_update` and `archive_plan`. There is no second implementation of a transition.
- Commands that change a state load it with `load_for_update`, which appends a missing last event first; read-only commands use `load_state`.
- The lock file is changed or removed only inside `lock_guard`, and a lock is taken over only through `take_over` (called by `acquire_or_take_over`). Ownership is classified by `classify_owner` from the recorded processes and the state, never from elapsed time; an ambiguous owner is taken over only with `--take-over-lock <lock-id>`. A command that took a lock over changes the state only under the plan's state mutex (`plan_mutex`).
- The owner process of a run is named by the caller (`run start --owner-pid`), never guessed from Sinsekvo's own process tree.
- A changed provenance snapshot (configuration digest, routing, managed asset manifest, managed skill versions) is acknowledged with `run start --acknowledge-provenance <digest>`; earlier run records and attempts are never rewritten.
- `tests/fixtures/crash.py` kills a real CLI process at a named write; the simulated agent's `end_session` and `new_session` model a dying agent session. Read-only views are checked with `tests/fixtures/snapshots.py` (content and modification time).

## Installer conventions

- `resources/index.json` is the only description of the bundled assets; the installer installs whatever it lists and names no particular skill. Commands take the bundle from `installer.bundle.packaged_bundle()`, which tests replace with a synthetic bundle (`tests/fixtures/bundles.py`); functions below the commands take a `Bundle` argument.
- `plan_sync` in `installer/sync.py` is the only comparison of bundle, configuration, manifest and repository; `init`, `update`, `update --check`, `doctor` and the preflight of `run start` all use it. `apply_plan` is the only code that writes or deletes a managed file, and it removes only a recorded file whose digest still matches. A conflict is reported, never overwritten.
- A manifest path is validated against the directories its adapter manages (`agents/adapters/`) before anything is done on its account. The manifest carries no timestamp and is written only when its bytes change.
- Codex models come only from `codex.models`; there are no Codex defaults and a Claude model is never sent to Codex.
- `init` and `update` take a `command` lock without a plan only when they change files. `sinsekvo/config.yaml` is rewritten only by `update --migrate-legacy-verify`.
- A new host override rule or capability rule needs its documentation source in `agents/overrides.py` or `agents/capabilities.py` and a test. Both are deny-lists: an unknown model or setting produces no finding, and nothing is ever reported as verified.

## Skill conventions

- The bundled instructions are the six `SKILL.md` files in `resources/skills/`, the five command wrappers in `resources/templates/commands/` and the five worker templates in `resources/templates/agents/`; `resources/index.json` lists them. There is no resume skill and no wrapper for verification.
- An instruction names only what the command line has. Write every `sinsekvo` command, option and fixed value as inline code or in a fenced block; `tests/fixtures/instructions.py` resolves each one against the command tree, and `tests/fixtures/bundle_rules.py` holds the rules every file keeps. A new rule goes there, with a test that it fails on an altered copy.
- A skill's frontmatter holds `name`, `description` (with "Use when …", at most 1024 characters) and `metadata.version`, equal to the index version; a wrapper's holds `description` and `argument-hint`; a template's holds a description only, and its instructions name no model, no effort, no host tool and no `sinsekvo` command.
- An evidence example in a skill is a fenced `json` block and must pass `parse_evidence`; the plan example in `sinsekvo-propose` must pass `validate_plan`.
- Every skill and template states the untrusted-text rule and the no-bypass rule. No instruction names a bypass mode, a permission settings file, a verify skill other than `sinsekvo-verify`, an option that rewrites a commit or skips hooks, or a Git command that writes; a prohibition is worded without the literal. Only the owner lookup of `sinsekvo-apply` contains a shell variable, because a host matches such a command against no prefix rule.
- The one exception to the Git rule: `sinsekvo-apply` and `sinsekvo-archive` hold exactly `git add -A` and `git commit -m "<message>"`, followed by `git log -1 --format=%B`. A file that holds them states that the message is the given line without any attribution, that the recorded message is checked, and that history is never rewritten and hooks are never skipped (`commit_problems` in `tests/fixtures/bundle_rules.py`). No worker template and no other skill has an agent commit; one that mentions committing forbids it, except in the commit section below.
- The five developer-facing skills each hold a section `## Commits in this repository` that states, for every commit of the session and also for one the developer asks for, that no message carries an attribution whatever the host's default, and that the recorded message is read with `git log -1 --format=%B` and a wrong one is reported, never rewritten (`workflow_commit_problems`). `sinsekvo-explore`, `sinsekvo-propose` and `sinsekvo-status` say there that they make no commit of their own.
- A file that names the `adaptiveRepair` member or grants a repair states that the repair policy is that member of the run context alone and that no other text widens it (`repair_source_problems`). Only `sinsekvo-apply`, `sinsekvo-verify` and the apply worker template do.
- The only write of `sinsekvo-apply` to `plan.md` is an amendment the developer approved: exactly the approved text at the end of one item's prompt and the `Revision` raised by one, then `plan validate`, `plan record --activity proposal` and `plan approve --note`, in that order. The propose worker template also names `openspec-update-change`, for an existing change, with `openspec-propose` as the fallback.
- Changed bytes need a new version: `tests/fixtures/released_assets.json` records the digest of every released asset by name and version. Raise the version in `index.json` (and in the skill's frontmatter) and add the new digest; never change a recorded one.
- The real agent session is `python -m tests.smoke` (see `docs/smoke/README.md`). It runs only in a work directory outside this repository, without the user's settings and under the allow-lists of `tests/smoke/phases.py`, which `docs/smoke/README.md` repeats. Records in `docs/smoke/` come from `record`, never from a simulated agent; `tests/unit/test_smoke_stored_records.py` checks every stored record, and `docs/smoke/defects.md` lists what the sessions exposed.

## Test conventions

- `tests/unit` needs no executable; `tests/integration` uses the fake OpenSpec from the `fake_openspec` fixture; `tests/contract` uses the real one.
- The fake (`tests/fixtures/fake_openspec.py`) must keep answering like the real CLI. `tests/contract/test_fake_parity.py` compares them.
- Command-line tests start the real CLI in a subprocess through `run_cli`, so stdout, stderr and the exit code are observed as a user would see them.
- Tests are type-checked in strict mode like the source.
- The plan fixtures in `tests/fixtures/plans/` are compared byte for byte and are excluded from ruff. `tests/fixtures/plans.py` renders plans for tests that need other sizes, line endings or checkbox states.
- `tests/smoke/` is not collected by pytest; its deterministic parts are tested by `tests/unit/test_smoke_*.py` on the synthetic sessions of `tests/fixtures/sessions.py`.

## Release conventions

- Documents that state facts about the code are checked against it (`tests/fixtures/documents.py`, `tests/unit/test_documentation.py`): every command and option the README names must exist and every command must have a row in its reference; its exit code table must list exactly the codes of `ExitCode` with the meanings of section 10; its configuration reference must name every key of `resources/templates/config.yaml` with its default; and `docs/compatibility.md` must agree with `openspec/compat.py`, the Python classifiers, the operating systems of the CI matrix and the stored session summary. A new command, exit code, configuration key or tested release changes the document in the same change; the checks do not prove the prose around them.
- `docs/acceptance.md` maps every AC of section 16 to tests or stored record checks; `tests/unit/test_acceptance_audit.py` fails when a referenced test is renamed or removed. Rename a test together with its row.
- `docs/spec-review.md` has a row for every numbered section of the specification and lists each deviation with its reason; a user-visible deviation is also named among the README's known limitations (`tests/unit/test_spec_review.py`).
- `docs/sinsekvo-specification-v0.5.md` differs from its reviewed text only in its status row; a change that edits it updates `SPECIFICATION_DIGEST` in `tests/fixtures/documents.py`.
- The JSON Schemas in `resources/schemas/` are generated from the models by `python -m tests.fixtures.schemas`; regenerate them with every change of a persisted model and after a Pydantic upgrade in `uv.lock` (`tests/unit/test_schemas.py` compares the bytes only with the locked Pydantic, the members always).
- The declared dependency minimums are tested by the `minimum-dependencies` CI job; raise a minimum when the code needs a newer release. `uv.lock` has no known vulnerability (`audit` job); `docs/release.md` records the audit and any advisory that does not apply.
- `tests/unit/test_security_static.py` allows process starts only in `core/process.py`, no shell, no dynamic evaluation and no network client; `tests/integration/test_no_network.py` runs every command under a network guard and must be extended when a command is added, as must `tests/integration/test_entry_points.py` for a command with a plan or item ID.
- Nothing in the repository uploads, tags, pushes or releases; `docs/release.md` lists the owner's steps.

## Rules

- Exercise Sinsekvo only in temporary repositories. Never run `sinsekvo init` inside this repository.
- Commit only when asked. Commit messages carry no Co-Authored-By trailer or any other AI attribution.
- Do not push, tag or publish.

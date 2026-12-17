# Tasks

## 1. Pricing in the configuration

- [x] 1.1 Add the `pricing` mapping (model identifier to `input`, `output`, `cache_write`, `cache_read`) to the configuration models in `config.py` and `pricing: {}` to `resources/templates/config.yaml`; verify with unit tests for a valid entry, a missing rate, a negative, text and boolean rate, an unknown rate name and an invalid model identifier, each naming the key path
- [x] 1.2 Leave `pricing` out of `config_digest`; verify with tests that two configurations differing only in rates have one digest, and that the digest of the bundled default equals the value recorded before this change
- [x] 1.3 Regenerate `resources/schemas/config.schema.json` with `uv run python -m tests.fixtures.schemas`; verify `tests/unit/test_schemas.py` passes
- [x] 1.4 Document `pricing` with its default in the README's configuration reference, with an example that uses placeholder rates; verify `tests/unit/test_documentation.py` passes

## 2. Usage on the attempt and state schema version 3

- [x] 2.1 Add the `usage` record (source, worker identifiers, calls, per-model token counts, `costMicroUsd`) to the attempt model and raise `STATE_SCHEMA_VERSION` to 3, generalizing the per-version member table so that versions 1 and 2 are read with later members at their initial values and written back unchanged by a read-only command; verify with unit tests for reading, the byte-identical read-only round trip and the upgrade on the next write, for both older versions
- [x] 2.2 Reject a later-version member in an older-version state and `schemaVersion` 4; verify with tests for `state.invalid` and `state.unsupported_schema_version` that leave the file byte-identical
- [x] 2.3 Build attempts with `usage` `null` in `reconcile/rebuild.py` and wherever an attempt is opened; verify the existing reconstruction and transition tests pass against version 3 and that a reconstructed state holds `null` on every attempt
- [x] 2.4 Regenerate `resources/schemas/state.schema.json`; verify `tests/unit/test_schemas.py` passes and that the event schema is unchanged

## 3. Usage collection from the worker transcript

- [x] 3.1 Add a worker identifier validator to `core/identifiers.py` (ASCII letters, digits, `-`, `_`, bounded length); verify with unit tests including path separators, dots, empty and overlong values
- [x] 3.2 Add a synthetic transcript fixture (`tests/fixtures/transcripts.py`) that writes transcripts under a temporary home directory: repeated lines per message, several models, other line types, malformed counts, an empty file; verify the fixture's own shape test passes
- [x] 3.3 Give the adapter base class a usage query that returns nothing and implement it in the Claude Code adapter: locate `agent-<id>.jsonl` by comparing directory entry names, accept exactly one regular file, read it as a stream, count one call per message identifier with the last line winning, skip all-zero calls, and return nothing on any malformed counted call or when a worker yields nothing; verify with unit tests for every scenario of `specs/stage-usage/spec.md` on transcript reading, including the sample figures (six lines of one call count once)
- [x] 3.4 Compute `costMicroUsd` from the usage and the resolved rates in decimal arithmetic, rounded half up, `null` when a model has no entry; verify with the known-answer test of the specification (28000000) and tests for a missing model and empty pricing
- [x] 3.5 Add the repeatable `--worker-id` option to `run transition`, pass the home directory as `run start` does, collect the usage only after ownership, revision and approval are checked and only when an attempt is closed, attach it in `close_attempt`, and report every unknown usage once through `diagnostic`; verify with command-line tests through `run_cli` that the exit code and JSON output equal those without the option for a readable transcript, a malformed identifier, a missing transcript, the provider `codex` and the outcome `started`
- [x] 3.6 Verify that nothing but counts, message identifiers and model names leaves a transcript: a test with marker text in a synthetic transcript finds it in neither `state.json`, `events.jsonl`, `plan.md` nor the command's output
- [x] 3.7 Extend `tests/unit/test_security_static.py` expectations if the new read needs it and confirm `tests/integration/test_no_network.py` still covers `run transition` with the option; verify both pass
- [x] 3.8 Document `--worker-id` in the README's command reference and what is and is not counted (workers only, no nested subagents, Claude Code only, `~/.claude` only); verify `tests/unit/test_documentation.py` passes

## 4. Plan grammar and digest version 2

- [x] 4.1 Accept `Stages` as an optional last item section in `plans/parser.py`, record its byte range through `plans/source.py`, and leave its content uninterpreted; verify with parser tests for the valid case, the order and duplicate diagnostics, checkbox-like and fenced text inside the section, and CRLF and mixed line endings
- [x] 4.2 Add the diagnostic `plan.item.stages_unchecked` to `plans/diagnostics.py` and `ALL_CODES`, with a fixture in `tests/fixtures/plans/invalid/` and its entry in `tests/fixtures/plan_corpus.py`; verify the corpus test reports the code at the heading line
- [x] 4.3 Add valid plan fixtures with a `Stages` section (LF and CRLF) to `tests/fixtures/plans/` and teach `tests/fixtures/plans.py` to render one; verify they validate and report the same items as their counterparts without the section
- [x] 4.4 Add digest version 2 to `plans/digest.py` (markers normalized, section ranges removed, version 2 header) and keep version 1 computable; verify with a known-answer test for version 2, the unchanged known-answer test for version 1, the invariance test (digest equal before and after a section is inserted) and the single-byte edit property outside markers and sections
- [x] 4.5 Choose the digest version per plan (version 1 only when the current recorded approval has version 1 and still matches) in the plan service used by `plan validate`, `plan approve`, `status` and the completion record comparison; verify with tests that a version 1 approval keeps matching, that an edited version 1 plan reports and is approved under version 2, and that `metadata.json` records the version used
- [x] 4.6 Confirm the performance tests on 300-item plans still hold with sections present; verify with `uv run pytest -m performance`

## 5. Rendering and the write at item completion

- [x] 5.1 Implement the one rendering of stage rows from a target's attempts (stage order, attempt count, models, effort, token and price sums with the `+` mark, UTC start, duration) and the section bytes with padding and the item's line ending; verify with unit tests for every format scenario of `specs/plan-stages-table/spec.md` and a test that the bytes do not depend on the time zone or locale
- [x] 5.2 Add the combined update beside `write_marker` in `plans/completion.py`: set the marker and insert the section after the line ending of the item's last non-blank line, with the same changed-on-disk guard and atomic replacement; verify with byte-level tests that only the marker and the inserted run differ, for LF, CRLF and mixed plans and for the first, middle and last item
- [x] 5.3 Use the combined update in `tick_checkbox` when the current approval has digest version 2, and fall back to `write_marker` when the approval has version 1, the item's last line has no line ending, or the section cannot be produced; verify with engine scenarios for each fallback that the item completes with exit code 0 and exactly one byte changed
- [x] 5.4 Verify the crash path with `tests/fixtures/crash.py`: a process killed after the state write and before the plan write leaves `plan.checkbox_missing`, and `run recover` writes the marker and the section in one replacement
- [x] 5.5 Verify end to end with the simulated agent through `run_cli` that a three-item plan gains one section per completed item, the approval matches after every completion, the Git wrapper logged only read commands, and the agent's commit holds the plan with its section
- [x] 5.6 Update the plan conventions in `CLAUDE.md` (the second writer of `plan.md`, digest version 2) and the execution conventions (usage on the attempt, schema version 3); verify by reading the sections against the code

## 6. Reconciliation finding and repair

- [x] 6.1 Add `plan.stages_mismatch` to `reconcile/findings.py` and `ALL_CODES` and report it from `reconcile/engine.py` when a completed item's section differs from the rendered bytes, with no finding for a missing section; verify with tests for an edited cell, added text, a removed section and an unchanged plan, checked with `tests/fixtures/snapshots.py` that nothing is written
- [x] 6.2 Add the repair to `reconcile/repairs.py`, reusing the writer of group 5 to replace the recorded range under the lock; verify that `run recover` and `run start` restore the section, preserve every other byte, keep the approval matching and do not stop the run
- [x] 6.3 Verify that `plan.stages_mismatch` on a plan whose rates changed after completion is not reported, since the rendering reads the stored cost

## 7. Status

- [x] 7.1 Add `stages` to every item and to the final stage in the JSON form of `status`, from the rendering of group 5; verify with tests for a completed item, an item with an open attempt, the final verification and a version 2 state
- [x] 7.2 Add the `Stages:` section to the text form for the first item that is not completed and for the final stage; verify with a test of the specification example that the existing lines keep their order and with a test that the section is absent before any attempt
- [x] 7.3 Verify with `tests/fixtures/snapshots.py` that `status` writes nothing and with a guard on the home directory that it opens no transcript

## 8. Skill and bundle

- [x] 8.1 Add the worker identifier rule to `resources/skills/sinsekvo-apply/SKILL.md`: pass the identifier the host returned for each delegation of the attempt as `--worker-id`, pass none when there is none, never invent one, never read a transcript or edit the `Stages` section, and continue when a usage is reported unknown; verify `tests/fixtures/instructions.py` resolves the option against the command tree
- [x] 8.2 Update the member table of `resources/skills/sinsekvo-status/SKILL.md` for `stages`; verify the instruction tests pass
- [x] 8.3 Add a rule to `tests/fixtures/bundle_rules.py` that a skill which names `--worker-id` forbids inventing an identifier, with a test that it fails on an altered copy; verify both tests pass
- [x] 8.4 Raise the versions of the changed skills in `resources/index.json` and their frontmatter and add the new digests to `tests/fixtures/released_assets.json` without changing a recorded one; verify the released-assets test passes
- [x] 8.5 Teach the simulated agent in `tests/fixtures/agent.py` to pass a worker identifier and to place a synthetic transcript for it; verify an engine scenario records the usage and the plan section shows tokens and price

## 9. Documents and the recorded deviation

- [x] 9.1 Record the deviation in `docs/spec-review.md` on the rows of the sections that allow only the checkbox character to change, with its reason, and name it among the README's known limitations together with: no table for plans approved under digest version 1, no table for the final verification, wall-clock duration, and a hand edit of the section being overwritten; verify `tests/unit/test_spec_review.py` passes
- [x] 9.2 Update `docs/acceptance.md` for every test that was renamed or whose AC row gained a test (byte preservation, digest, state versions); verify `tests/unit/test_acceptance_audit.py` passes
- [x] 9.3 Add the change to `CHANGELOG.md`, including that a version 3 state is not readable by an earlier release; verify the entry names the new option, the configuration key and the state version

## 10. Integration checks

- [x] 10.1 Add a deterministic check to `tests/smoke/checks.py` that compares the usage recorded on each attempt with the per-delegation usage summed from the session stream, with a unit test on the synthetic sessions of `tests/fixtures/sessions.py`; verify `tests/unit/test_smoke_*.py` pass
- [x] 10.2 Run the four gates with nothing skipped: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `. ~/.nvm/nvm.sh && SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest`; verify all pass
- [x] 10.3 Run `openspec validate plan-item-stages-table --strict`; verify it reports the change as valid

## Workflow follow-up

- Run a real agent session with `uv run python -m tests.smoke run --workdir <dir outside this repository>` and store its record with `record`, so that the recorded usage is compared with a real stream. This consumes model usage and is the owner's decision.
- Archive the change after review.

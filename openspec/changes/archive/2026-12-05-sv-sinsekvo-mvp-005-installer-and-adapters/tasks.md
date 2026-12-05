# Tasks

## 1. Bundle and templates

- [x] 1.1 Add `IdentifierKind.ASSET` and implement `installer/bundle.py` per design D2 (index models, `load_bundle`, `packaged_bundle`, the code `bundle.invalid`) with `resource_root()` in `resources/__init__.py`; verify with unit tests for every scenario of "Bundle index" (missing file, path outside the bundle, duplicate name, unsupported schema version) and of "Installer is independent of the bundle content" at the loading level (no skills, a skill with a file in a subdirectory)
- [x] 1.2 Write `resources/index.json` and the five templates in `resources/templates/agents/` per design D22; verify with unit tests that the index lists exactly the workers and stages of `agents/router.py::WORKERS`, that no template holds a model, an effort or a `sinsekvo` command, that the verify template names the `sinsekvo-verify` skill and no OpenSpec verify skill, and that nothing is named for a resume workflow ("Subagent templates of the release", "No resume skill")
- [x] 1.3 Add `tests/fixtures/bundles.py` per design D24 (`write_bundle`, `default_agents`, `use_bundle`, the synthetic releases `v1` and `v2`); verify with a self-test that a written bundle loads to the assets it was given and that `use_bundle` makes `packaged_bundle()` return it
- [x] 1.4 Extend `tests/integration/test_packaging.py`; verify that the built wheel and sdist contain `sinsekvo/resources/index.json` and every file it lists, and that the bundle loads while the working directory is outside the source tree (both new scenarios of "Distributions carry bundled resources", "Bundle is read from the installed package")

## 2. Configuration and routing

- [x] 2.1 Add `codex.models` to `config.py` per design D8 (`CodexSettings`, `CodexStageModel`, template unchanged) and `LoadedConfig.defaulted`; verify with unit tests for every scenario of "Codex model mapping", that the template still equals the specification example, and that `defaulted` lists exactly the omitted leaf keys of a partial file
- [x] 2.2 Implement `adapter_routes` and `codex_unmapped_stages` in `agents/router.py`, make `resolve_routes` use them and remove `explicit_stage_models` per design D9; verify with unit tests for every scenario of the modified "Codex requires explicit models" (omitted, incomplete, Claude alias, complete, explicit OpenSpec models that are not a mapping) and that Claude routing ignores a complete Codex mapping

## 3. Manifest and adapters

- [x] 3.1 Implement `installer/manifest.py` per design D4 (models, `load_manifest`, `serialize_manifest`, validation against the adapters' directories, `assets.manifest_invalid`); verify with unit tests for a round trip, fixed member and entry order, byte-identical output for equal input, and every scenario of "Manifest is validated before it is trusted"
- [x] 3.2 Implement `agents/adapters/__init__.py` and `claude_code.py` per designs D5, D6 and D17, moving the frontmatter splitter of `openspec/workflows.py` to a shared helper; verify with unit tests for every scenario of "Claude Code installation paths", "Subagent definitions carry explicit model and effort" (YAML round trip, default routing, independent verification, an identifier that needs quoting, the generated-file comment), "Rendering is deterministic", "Command wrappers provide the namespaced invocations" and "Claude Code session restart advice"
- [x] 3.3 Implement `agents/adapters/codex.py` per designs D5, D7 and D17; verify with unit tests that parse the output with `tomllib` for every scenario of "Codex installation paths", "Codex agent definitions" (five keys, quotes, backslashes and line breaks in the instructions) and "Codex session restart advice"

## 4. Comparison and application

- [x] 4.1 Implement `plan_sync` and `SyncPlan` in `installer/sync.py` per design D10; verify with one unit test per row of the D10 table and per scenario of "State of every managed file", with the Codex blocker of "No definition without a mapping" (no definition desired, recorded ones kept), with a deselected adapter, and with a test that planning writes nothing (snapshot helper)
- [x] 4.2 Implement `apply_plan` per design D11; verify with tests for every scenario of "Conflicts are never overwritten", "Only obsolete, unmodified managed files are removed" (including the removal of empty directories up to the managed directory and a same-named file that is not recorded), "Unrelated files are untouched", "Managed files are written safely" (symbolic link at a managed path, agent directory linked outside the repository) and "Interrupted synchronization converges" (stop after the files and before the manifest, then run again), and that an unchanged manifest keeps its modification time ("Manifest is byte-stable")

## 5. Lock

- [x] 5.1 Allow a lock without a plan in `persistence/lock.py` per design D14 (`plan_id: str | None`, `describe_holder`, `conflict_error`) and update the fixtures that build lock records; verify with unit tests for both scenarios of "Lock of a command that concerns no single plan" and that the existing lock tests pass unchanged

## 6. Initialization

- [x] 6.1 Extend `initialize` and `InitResult` per design D12 and add `--tools` to `init` in `cli.py`; verify with in-process tests for every scenario of "Adapter selection" and "Managed assets are installed at initialization", and with `run_cli` tests for the modified "Initialization summary" (text and JSON) and "Manifest after initialization"
- [x] 6.2 Make `init` all-or-nothing on conflicts and take the command lock only when the plan has an action; verify with tests for every scenario of the modified "Conflicts are reported before any change" (user-owned file, locally modified managed file, legacy verify override; nothing created or replaced), "Idempotent initialization" (tree, content and modification times after a second run), "OpenSpec is never modified" (OpenSpec skills, user-written skills, agents and commands, and the home directory untouched) and "First initialization" of "Initialized runtime directory"
- [x] 6.3 Update the existing initialization tests per design D25 without weakening an assertion; verify that `tests/integration/test_init.py`, `test_init_cli.py` and `test_init_idempotent.py` pass and that the `initialized_repo` fixture yields a repository for which `update --check` exits with code 0

## 7. Update

- [x] 7.1 Implement `installer/update.py` and register `update` in `cli.py` per design D13 (`--check`, `--take-over-lock`, `UpdateResult`, exit codes); verify with in-process tests using the synthetic releases for every scenario of "Update command", "Adapters come from the manifest", "Configuration is validated and never rewritten", "Managed assets are synchronized" (AC-20, AC-22) and "Project data is preserved" (plans, archive and runtime state byte-identical)
- [x] 7.2 Verify conflicts and removals: tests for every scenario of "Conflicts do not stop the safe actions" (AC-21) and the obsolete resume skill, wrapper and `sinsekvo-openspec-verify` definition with one modified copy (AC-35), each asserting exit code 3, the untouched file and its unchanged manifest entry
- [x] 7.3 Verify the read-only and repeated forms: tests with `tests/fixtures/snapshots.py` for every scenario of "Check form is read-only" and "Repeated update is idempotent" (AC-26), and of "Update works offline and never upgrades the package" (no program started; fake OpenSpec records no invocation)
- [x] 7.4 Verify the lock behavior: tests for every scenario of "Update is refused during active execution" (live run, interrupted run, ambiguous owner with and without `--take-over-lock`) and the new scenarios of "Common lock protocol for every mutating command", comparing managed files, manifest, lock and runtime state before and after (AC-25)
- [x] 7.5 Implement `installer/legacy.py` per designs D15 and D16 and add `--migrate-legacy-verify`; verify with tests for every scenario of "Legacy verify override is migrated only on request" (including a partial entry and the rejected combination with `--check`) and "Legacy plans are reported, never rewritten"
- [x] 7.6 Verify both adapters end to end in process: `init --tools claude,codex` without mappings (skills installed, no Codex definition, warning), `update` exiting with code 3 and `routing.codex_models_missing`, then with a complete mapping the five TOML definitions and a synchronized installation ("No definition without a mapping", "Codex mappings missing", "Both adapters")

## 8. Doctor

- [x] 8.1 Implement `agents/capabilities.py` per design D19 and the checks `routing.capabilities` and `routing.codex` in `diagnostics/assets.py`, registered in `default_checks()` per design D18; verify with tests for every scenario of "Stage capability check" and "Codex mapping check" (AC-28), including that the provider `codex` reports the missing mapping once
- [x] 8.2 Implement the checks `assets.manifest`, `assets.files`, `assets.definitions` and `assets.conflicts` and the `assets` facts, extending `DoctorContext` and `run_doctor` per design D18; verify with tests for every scenario of "Managed asset checks", "Provider adapter check" and "Native verification needs no upstream skill" (AC-36, AC-37), that `doctor` writes nothing, and that `doctor` and `update --check` agree on a synchronized and on each unsynchronized installation
- [x] 8.3 Implement `agents/overrides.py` and the check `host.overrides` with the `host` facts per design D20, and add `tests/fixtures/host.py`; verify with one unit test per row of the D20 table and for the permit rule, and with tests for every scenario of "Host override detection" and "Unobservable settings are never reported as verified", passing a `HostEnvironment` with temporary managed, user, project and local settings files
- [x] 8.4 Verify the structured output through `run_cli`: both new scenarios of the modified "Structured diagnostic output" (installed asset versions, detected overrides with `CLAUDE_CODE_EFFORT_LEVEL` set in the environment), exit code 4 with one JSON object, and the updated facts test of a healthy repository (AC-24)

## 9. Provenance and run start

- [x] 9.1 Add `skillVersions` to `RunRecord`, `ProvenanceSnapshot` (header version 2), the `run.started` event data, `StartResult` and `reconcile/rebuild.py` per design D21, updating the fixtures that build run records; verify with unit tests for the snapshot digest, `snapshot_differences` naming a changed, added and removed skill, and a round trip of the run record, and with tests for the scenarios "Skill versions recorded" and "Bundle without skills" of the modified "Routing snapshot"
- [x] 9.2 Verify the acknowledgement path with a replaced bundle in process: a paused run, an upgrade to the synthetic release `v2`, `update`, then `run start` refused with `provenance.changed` naming the skill and accepted with `--acknowledge-provenance`, the earlier run record byte-identical ("Skill version changed between runs"); rewrite `test_asset_manifest_digest` per design D25
- [x] 9.3 Verify the gates through `run_cli` with the real bundle: every scenario of "A run needs a synchronized installation" (stale definitions at start and at continuation, missing definition, conflicting override, completed plan still reported) with no lock or runtime file created on refusal (AC-22, AC-24), and update the existing tests that change a stage model between runs to run `update` first per design D25

## 10. Guidance and integration checks

- [x] 10.1 Extend `CLAUDE.md` per design D26 (installer conventions and the corrected execution conventions) and verify each statement against the delivered code
- [x] 10.2 Add an end-to-end test through `run_cli` in a fresh OpenSpec repository: `init`, `doctor`, a second `init`, an edited stage effort, `doctor` and `run start` refusing, `update`, `update --check` and `doctor` passing, with Sinsekvo's OpenSpec invocations read-only throughout; verify it passes (AC-01, AC-19, AC-22, AC-26)
- [x] 10.3 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and, with nvm loaded, `SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest`, and verify all four gates pass with no skipped contract test
- [x] 10.4 Map each acceptance criterion of item 005 in `plan.md`, each of AC-01, AC-19, AC-20, AC-21, AC-22, AC-24, AC-25, AC-26, AC-28, AC-35, AC-36 and AC-37, and each requirement of this change to a named test or command result, and verify `openspec validate sv-sinsekvo-mvp-005-installer-and-adapters --type change --strict` passes

## Workflow follow-up

- Verify the implementation with a fresh reviewer against the item's prompt and acceptance criteria, and fix what it finds.
- Archive the change with the openspec-archive-change workflow, choosing "Sync now".
- Tick item 005 in `plan.md` and create the commit `feat: installer and agent adapters (sv-sinsekvo-mvp-005-installer-and-adapters)` without AI attribution.

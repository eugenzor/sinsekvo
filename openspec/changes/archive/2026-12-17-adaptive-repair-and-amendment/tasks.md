# Tasks

## 1. Configuration of adaptive repair

- [x] 1.1 Add `execution.adaptive_repair.paths` and `execution.adaptive_repair.max_per_plan` to `resources/templates/config.yaml` (the five default patterns, limit 5) and to the settings model in `config.py`, with the pattern and limit validation of the `project-configuration` delta; verify with new cases in `tests/unit/test_config.py` for the defaults, a configuration without the keys, a replaced list, an empty list, each unsafe pattern and each invalid limit.
- [x] 1.2 Verify in `tests/unit/test_config_digest.py` that two configurations differing in one pattern have different digests and that omitting the keys gives the digest of the defaults.
- [x] 1.3 Add both keys with their defaults to the configuration reference of `README.md`, with one example that sets project patterns and one that turns the feature off; verify that `tests/unit/test_documentation.py` passes.

## 2. Repair policy

- [x] 2.1 Create `execution/repair_policy.py` with the segment matcher (`*`, `**`, literal, case-sensitive), the protected roots (`sinsekvo/` and the configured OpenSpec root) and `is_repairable`; verify with a unit test table covering every scenario of "Repairable files come from the configuration" plus a pattern with `**` in the middle and a path equal to a protected root.
- [x] 2.2 Add the count of adaptive repairs of a state and the admission check that returns `repair.outside_policy` or `repair.limit_reached` with the offending files; verify with unit tests for the count across items, several files in one attempt, an exhausted limit and an empty pattern list.
- [x] 2.3 Verify that `tests/unit/test_security_static.py` still passes and that the new module uses no regular expression.

## 3. State schema version 2

- [x] 3.1 Add `applyRoundStart` to the item record, `adaptiveRepair` to the attempt record, and `note` and `amendedItems` to the approval record in `persistence/state.py`, write `schemaVersion` 2, and read version 1 with the initial values; verify with unit tests that a stored version 1 state loads, that a version 1 state holding a version 2 member is refused with `state.invalid`, and that version 3 is refused with `state.unsupported_schema_version`.
- [x] 3.2 Add the event type `stage.returned` to `persistence/events.py`; verify that an event of that type is appended and read back in `tests/unit/test_runtime_store.py`.
- [x] 3.3 Verify with an integration test that `status`, `list`, `run next` and `run context` leave a version 1 `state.json` byte-identical (`tests/fixtures/snapshots.py`) and that the first `run start` writes version 2 with every item's status, stage, attempts, checkpoints and verification unchanged.
- [x] 3.4 Make `reconcile/rebuild.py` build a version 2 state, with the definition digest of started items and `applyRoundStart` after the rebuilt attempts; verify in `tests/integration/test_state_rebuild.py`.
- [x] 3.5 Regenerate the JSON Schemas with `uv run python -m tests.fixtures.schemas`; verify that `tests/unit/test_schemas.py` passes.

## 4. Evidence schema version 2

- [x] 4.1 Accept `schemaVersion` 1 and 2 in `verification/evidence.py`, add `origin` to a finding (with `file` required for `outside`) and `adaptiveRepairs` to implementation evidence (required in version 2, each entry a contained relative path and a reason, no file twice), refuse version 2 members in a version 1 file, and set `EVIDENCE_SCHEMA_VERSION` to 2; verify with cases in `tests/unit/test_evidence.py` for every scenario of the `verification-evidence` delta.
- [x] 4.2 Verify that stored version 1 evidence is still accepted where reconciliation and recovery read it, with a case each in `tests/integration/test_reconcile_engine.py` and `tests/integration/test_state_rebuild.py`.
- [x] 4.3 Update `tests/fixtures/evidence.py` to write version 2 documents, keep a helper for version 1, regenerate the JSON Schemas and verify that `tests/unit/test_schemas.py` passes.

## 5. Attempt budget per round

- [x] 5.1 Add `enter_apply` (stage `apply`, no verification, `applyRoundStart` set to the next Apply attempt number) and count the Apply budget from `applyRoundStart` in `execution/policy.py`; call it when Propose passes; verify with unit tests for a retry in one round, an interrupted attempt and a new round.
- [x] 5.2 Change `_apply_failure_rule` so that a failed verification needs only Verify budget and enters Apply through `enter_apply`; verify in `tests/integration/test_transitions.py` with the trace of issue 1 (Apply fails, Apply passes, Verify fails, limit 2): the item is `running` at `apply` and Apply attempts 3 and 4 can be started, and a fifth is refused with `attempts.exhausted`.
- [x] 5.3 Write the `attempts.exhausted` message as `` `<stage>` used <n> of <m> attempts `` with the last failure; verify the text for an exhausted Verify budget and an exhausted Apply round, as `run next` and `status` report it.
- [x] 5.4 Update the description of budgets in the module docstring of `execution/policy.py` and in the "Execution conventions" of `CLAUDE.md` (`enter_apply` is the only way an item enters `apply`); verify that no other code sets the stage `apply` with `grep`.

## 6. Verify starts only without open tasks

- [x] 6.1 Add `return_to_apply` to `execution/bookkeeping.py` (uses `enter_apply`, records `stage.returned`) and call it from the Verify entry gate when the adapter reports a remaining task, exiting with code 3 and `verify.tasks_open`; verify in `tests/integration/test_gates.py` that no Verify attempt is added, the item is at `apply`, `run next` offers `apply`, and the final stage reads no task progress.
- [x] 6.2 Verify with the Git and OpenSpec wrapper of `tests/integration/test_end_to_end.py` that the command line still runs only `--version`, `list`, `status`, `instructions apply` and `validate` of OpenSpec.

## 7. Resume of a blocked item

- [x] 7.1 In `_resume_blocked`, return an item to Apply through `enter_apply` when it is at `verify` and its last Verify attempt failed by verdict, drop the Apply condition from `is_resumable`, and report `returnedToApply` in the `run.started` data and in the output of `run start`; verify in `tests/integration/test_run_session.py` with the trace of issue 3 (re-approval after an exhausted Verify budget): `run next` offers `apply`, its context names the failed evidence, and exactly one transition was written.
- [x] 7.2 Verify that a `blocked` verdict and a failed Verify gate resume at `verify`, and that a raised `execution.max_attempts_per_stage` with the provenance acknowledgement resumes an item blocked with `attempts.exhausted`.
- [x] 7.3 Build the `run.blocked` message and remediation from the stuck targets and their blocker codes, and the next action of `status` for `attempts.exhausted` the same way; verify the text for an exhausted budget (both remedies) and for `provenance.mismatch` (plan revision only) in `tests/integration/test_run_session.py` and `tests/integration/test_status_cli.py`.
- [x] 7.4 State in the "Interruption and continuation" section of `README.md` that a raised attempt limit continues a blocked item and that a failed verification resumes at Apply; verify that `tests/unit/test_documentation.py` passes.

## 8. Adaptive repair at the transitions

- [x] 8.1 On a failed Verify with findings of origin `outside`, admit their files with `repair_policy` before the budget is checked, and block at `verify` with `repair.outside_policy` or `repair.limit_reached`; verify in `tests/integration/test_transitions.py` with the four scenarios of "A failed verification may name failures outside the item".
- [x] 8.2 On closing Apply with listed adaptive repairs, admit the files, record them in the attempt's `adaptiveRepair` and in the event data, or close the attempt as `blocked` and block the item at `apply` with exit code 3; verify with the three scenarios of "An Apply attempt records its adaptive repairs".
- [x] 8.3 Add `adaptiveRepair` (`paths`, `remaining`, `recorded`) to `run context` for items and `null` for the final stage; verify in `tests/integration/test_run_dispatch.py` and that the command stays read-only.
- [x] 8.4 Treat the two repair codes as blockers that need a decision, and let `run start` resume such an item when the current configuration admits the named files; verify the three scenarios of "A repair blocker needs a decision".
- [x] 8.5 Add `persisted.adaptiveRepairs` and the `adaptiveRepair` of each attempt to `status --json`, and one text line per repair; verify in `tests/integration/test_status_cli.py`, including a plan without repairs and a never approved plan.
- [x] 8.6 Add a row to `docs/spec-review.md` for each section of specification v0.5 that adaptive repair departs from, name the deviation among the known limitations of `README.md`, and add the conventions of the repair policy to `CLAUDE.md` (`execution/repair_policy.py` is the only place that knows the patterns, the protected roots and the limit); verify that `tests/unit/test_spec_review.py` passes.

## 9. Scope amendment in the engine

- [x] 9.1 Record the definition digest when the first attempt of an item starts; verify in `tests/integration/test_transitions.py`, and that item completion still records it.
- [x] 9.2 In the repeated approval, compare each started, unfinished item with its recorded definition, name amended items in `amendedItems`, return an amended item at `apply`, `verify` or `archive` to `propose` (running, no blocker, no verification, open attempt `interrupted`), and record a missing digest without amending; verify in `tests/integration/test_plan_approve_cli.py` with the four scenarios of "An amended started item returns to Propose" and the scenario of an item started under an earlier release.
- [x] 9.3 Add `--note` to `plan approve` (one line, at most 500 characters, not blank), record it in the approval and the `plan.approved` event, and report `note` and `amendedItems` with `--json`; verify the three note scenarios of the `plan-approval` delta.
- [x] 9.4 Report `amended` in `run context` and verify that Propose starts for the existing owned change without a collision diagnostic, that a passed Propose enters Apply in a new round, and that `amended` is then `false`.
- [x] 9.5 Add `persisted.approvals` to `status --json` and one text line per amendment; verify in `tests/integration/test_status_cli.py`.
- [x] 9.6 Add `--note` to the command reference of `README.md` and describe the amendment in its "Workflows" section; verify that `tests/unit/test_documentation.py` passes.

## 10. Commit of Sinsekvo's own files

- [x] 10.1 Add to `execution/worktree.py` the status query that includes the plan directory and excludes only the runtime directory; verify in `tests/integration/test_worktree.py` that it lists a changed `plan.md` and that the command line is still `git status`.
- [x] 10.2 Add to `execution/commits.py` the decision and the two messages (`Plan <plan-id> revision <n>`, `Update Sinsekvo configuration`) from the status entries, the plan ID, the approved revision and the manifest's paths; verify in `tests/unit/test_commits.py` with every scenario of "Run start names the commit of Sinsekvo's own files" and "Messages for Sinsekvo's own files".
- [x] 10.3 Report `commit` in the output of `run start`; verify in `tests/integration/test_progress_commits.py` with a raised attempt limit, a revised plan, item work in progress, `auto_commit` off and a completed plan, and that Git was only read.
- [x] 10.4 Update the "Execution conventions" of `CLAUDE.md` (which commands report `commit`) and the README's description of automatic commits; verify that `tests/unit/test_documentation.py` passes.

## 11. Optional update skill

- [x] 11.1 Add `openspec-update-change` to the optional skills in `openspec/workflows.py`; verify in `tests/unit/test_workflows.py` that it is reported as optional when found and when absent, and in `tests/integration/test_doctor_checks.py` that its absence is no error and does not stop the preflight of `run start`.

## 12. Bundled instructions

- [x] 12.1 Add to `tests/fixtures/bundle_rules.py`: a rule that the five developer-facing skills hold a workflow-wide section with the no-attribution rule and the check of the recorded message, and a rule that every file which allows a change outside the item names `adaptiveRepair` of `run context` as the source; adjust `commit_problems` for the three skills that make no commit of their own; verify each rule with a test that it fails on an altered copy.
- [x] 12.2 Revise `sinsekvo-apply`: the repair loop and stop conditions with adaptive repair, the amendment proposal and its fixed steps, the permitted write to one item's prompt and the revision, `adaptiveRepairs` in the implementation evidence (version 2 example), the commit named by `run start`, the workflow-wide commit section, the remedies of `attempts.exhausted`, `repair.limit_reached` and `verify.tasks_open`, and the report's deviations; verify with `tests/unit/test_skill_apply.py` and `tests/unit/test_bundle_instructions.py` (every command and option resolves, every evidence example passes `parse_evidence`).
- [x] 12.3 Revise `sinsekvo-verify`: classification of failing checks by origin, the verdict rule for failures outside the item, the review of recorded repairs, and version 2 examples for a passed verification, a failed one with an `item` finding and a failed one with an `outside` finding; verify with `tests/unit/test_skill_verify.py`.
- [x] 12.4 Revise `sinsekvo-propose` (a started item's definition changes only on the developer's request and returns the item to Propose) and add the workflow-wide commit section to `sinsekvo-propose`, `sinsekvo-explore`, `sinsekvo-status` and `sinsekvo-archive`; verify with `tests/unit/test_skills_initiative.py` and the new bundle rules.
- [x] 12.5 Revise the apply worker template (adaptive repairs within `adaptiveRepair`, the task for a repair, the repeated run of the failing check, no weakened assertion, the report field) and the propose worker template (`amended`, the update skill for an existing change with the fallback); verify with `tests/unit/test_workers_and_wrappers.py` that neither names a model, an effort, a host tool or a `sinsekvo` command.
- [x] 12.6 Raise the version of the six skills and the two templates in `resources/index.json` and their frontmatter, and add the new digests to `tests/fixtures/released_assets.json` without changing a recorded one; verify with `tests/unit/test_released_assets.py` and `tests/unit/test_bundle.py`.
- [x] 12.7 Update the "Skill conventions" of `CLAUDE.md` (the new bundle rules, the permitted plan write of the apply skill); verify that it names every rule added in 12.1.

## 13. Simulated agent and end-to-end scenarios

- [x] 13.1 Extend `tests/fixtures/agent.py`: answers that make the verifier report an `outside` finding, the apply worker repair a file and report it, the propose worker add tasks to an existing change, and the orchestrator write an approved amendment and commit what `run start` names; verify with `tests/integration/test_agent_driver.py`.
- [x] 13.2 Add an end-to-end scenario for a flaky test of an earlier item: Verify fails with an `outside` finding, Apply repairs the test file, the fresh verification passes, the item is archived and committed, and `status` and the report list the repair; verify that Sinsekvo only read Git and OpenSpec.
- [x] 13.3 Add an end-to-end scenario for an amendment: a repair outside the patterns blocks the item, the developer's approval is simulated, the plan is amended and approved with a note, the item passes Propose, Apply and Verify again and completes, and the commits are `Plan <plan-id> revision 2` followed by the item's commit; verify the commit messages have one line each.
- [x] 13.4 Add an end-to-end scenario for an upgrade in the middle of a plan: a version 1 state and version 1 evidence of a plan with one completed item and one item at Apply, continued to completion; verify that the completed item gets no new attempt.
- [x] 13.5 Add the rows of the new scenarios to `docs/acceptance.md` where they show an acceptance criterion; verify that `tests/unit/test_acceptance_audit.py` passes, and that `tests/integration/test_no_network.py` and `tests/integration/test_entry_points.py` pass unchanged, because no command was added.

## 14. Release notes and integration checks

- [x] 14.1 Describe the change in `CHANGELOG.md`: the per-round budget, adaptive repair with its defaults and how to turn it off, the amendment, the commit named by `run start`, the state and evidence versions, and the upgrade steps for a plan in progress; verify that `tests/unit/test_release_document.py` passes.
- [x] 14.2 Run `openspec validate adaptive-repair-and-amendment --type change --strict` and verify that it reports the change as valid.
- [x] 14.3 Run the four gates with nothing skipped and verify that all pass: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest` after loading nvm.
- [x] 14.4 In a temporary repository outside this one, replay the scholar-radar case by hand with the simulated agent: limit 2, Apply fails once, Verify fails once, and verify that the plan continues to completion without a plan revision.

## Workflow follow-up

- A new real agent session for `docs/smoke/` (`uv run python -m tests.smoke run --workdir <dir outside this repository>`) is the owner's step, because it consumes model usage. Until then the stored record describes the earlier skill versions.
- In scholar-radar: upgrade Sinsekvo, run `sinsekvo update`, invoke apply and confirm the changed provenance.
- Archive the change after the four gates pass and the result was reviewed.

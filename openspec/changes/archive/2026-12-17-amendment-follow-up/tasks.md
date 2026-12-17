# Tasks

## 1. `amended` in the run context

- [x] 1.1 Derive `is_amended` in `src/sinsekvo/execution/dispatch.py` from the approvals recorded behind the approval of the item's last passed Propose (design decision 1); verify that `test_amended_item_at_explore_keeps_its_stage`, `test_amended_item_proposes_again_and_returns_to_apply` and `test_item_that_was_never_amended` in `tests/integration/test_plan_approve_cli.py` pass unchanged.
- [x] 1.2 Add to `tests/integration/test_plan_approve_cli.py` the scenarios "Further approval before Propose passed" and "Propose passes under the later approval": amend an item at Verify, approve once more with a change of a pending item only, and verify that the second approval names no amended item, that the context still holds `amended` `true`, and that it is `false` after the Propose attempt passed.
- [x] 1.3 Add the scenario "Amended a second time" to the same file: after the Propose of the first amendment passed, change the prompt again and verify that the item is at `propose` with `amended` `true`.
- [x] 1.4 Add a test with `edit_state` of `tests/fixtures/runtime.py` for a state in which no recorded approval has the digest of the item's passed Propose; verify that `amended` is `true` when a recorded approval names the item and `false` when none does.
- [x] 1.5 State the rule in the amendment entry of the "Execution conventions" of `CLAUDE.md` and in the amendment entry of `CHANGELOG.md`; verify that `tests/unit/test_documentation.py` passes.

## 2. Status of a plan without recorded state

- [x] 2.1 Extend `test_never_approved_plan_has_no_approvals_or_repairs` in `tests/integration/test_status_cli.py` to the text form: verify that `persisted` is `null` and that the output holds neither `Amendments:` nor `Adaptive repairs`, with no change in `src/`. If a source change turns out to be needed, stop and report it: the design expects none.

## 3. The commit that `run start` names

- [x] 3.1 Add to `tests/integration/test_progress_commits.py` the first start of a plan whose directory was never committed (`plan.md` and `proposal.md` untracked, nothing else uncommitted); verify that `commit` is `{"message": "Plan demo revision 1"}`, that the simulated agent's commit holds both files and leaves `git status --porcelain` empty, and that Sinsekvo ran only `rev-parse`, `status` and `ls-files`.
- [x] 3.2 Add to the same file the first start with an uncommitted `sinsekvo/config.yaml` and no approved baseline; verify exit code 3 with `worktree.dirty`, no `state.json` run and no commit.
- [x] 3.3 Add to `tests/integration/test_end_to_end.py` a two-item plan applied from an untracked plan directory; verify that the recorded messages are `Plan demo revision 1`, the two item messages and `Final report (demo)`, each of one line, and that Git and OpenSpec were only read.
- [x] 3.4 Verify that `test_amendment_of_a_blocked_item_continues_it_to_completion` shows the scenario "Amended plan beside the work of the blocked item" (`commit` is `null`, the item's commit holds revision 2 of `plan.md`); extend its assertions where one of the two is missing.
- [x] 3.5 Describe in `README.md` when `run start` names a commit (the `run start` row and "Interruption and continuation": the first start of an uncommitted plan, a pause between items, and that an amended plan or a raised limit beside an item's work is committed with that item) and correct the entry of `CHANGELOG.md`; verify that `tests/unit/test_documentation.py` passes.

## 4. The apply skill, version 4

- [x] 4.1 Revise the start section of `resources/skills/sinsekvo-apply/SKILL.md`: the `commit` of `run start` is described by the first start of an uncommitted plan and a pause between items, and when it is `null` although Sinsekvo's own files are uncommitted, the agent commits nothing and tells the developer that they go into the item's commit; verify with new assertions in `tests/unit/test_skill_apply.py`.
- [x] 4.2 Revise "Amending the plan" in the same file: `sinsekvo plan record <plan-id> --activity proposal` between the validation and the approval, and the last step without the claim that `run start` names the commit of an amended plan; verify in `tests/unit/test_skill_apply.py` that `plan record` is among the commands the skill names, that the steps stand in the order of design decision 4, and that `tests/unit/test_bundle_instructions.py` resolves every command and option.
- [x] 4.3 Have `amend` of `tests/fixtures/agent.py` record the plan between validation and approval; verify in `tests/integration/test_agent_driver.py` and in the end-to-end amendment scenario that `proposalRevisions` of `metadata.json` ends with revision 2 and the approved digest.
- [x] 4.4 Raise `sinsekvo-apply` to version 4 in `resources/index.json`, its frontmatter and `tests/fixtures/release.py`, and add the digest of version 4 to `tests/fixtures/released_assets.json` without changing a recorded one; verify with `tests/unit/test_released_assets.py`, `tests/unit/test_bundle.py` and `tests/integration/test_release_assets.py`.
- [x] 4.5 Update the "Skill conventions" of `CLAUDE.md` (the steps of an amendment) and the versions named in `CHANGELOG.md`; verify that `tests/unit/test_documentation.py` and `tests/unit/test_release_document.py` pass.

## 5. Integration checks

- [x] 5.1 Run `openspec validate amendment-follow-up --type change --strict` and verify that it reports the change as valid.
- [x] 5.2 Run the four gates with nothing skipped and verify that all pass: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest` with nvm loaded.
- [x] 5.3 In a temporary repository outside this one, replay by hand with the simulated agent: amend an item at Verify, approve once more for a pending item, and verify that `run context` still reports `amended` `true`, that `metadata.json` lists both revisions, and that the plan then completes.

## Workflow follow-up

- Archive `adaptive-repair-and-amendment` first: this change modifies requirements that change adds.
- Archive this change afterwards and verify that `openspec/specs/scope-amendment/spec.md`, `plan-status`, `progress-commits` and `apply-workflow` hold the corrected requirements.

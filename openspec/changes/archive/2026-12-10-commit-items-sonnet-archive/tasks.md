# Tasks

## 1. Archive default

- [x] 1.1 Set `openspec.models.archive.model` to `sonnet` in `src/sinsekvo/resources/templates/config.yaml` and update every test that asserts the default routing (`tests/unit/test_router.py`, `tests/unit/test_config.py`, `tests/unit/test_adapters.py` and the integration tests that name `opus` for archive); verify with `uv run pytest tests/unit tests/integration -k "rout or config or adapter or init or update or doctor or run_session or run_dispatch"`
- [x] 1.2 Change `test_template_matches_the_specification_example` in `tests/unit/test_resources.py` to compare the parsed template with the parsed example of section 12 plus an explicit list of recorded departures, here the archive model; verify that the test passes and fails when a further value of the template is altered
- [x] 1.3 Set archive to `sonnet` in `DEFAULT_ROUTING` of `tests/smoke/checks.py`, and change `tests/unit/test_smoke_stored_records.py` so that each record is compared with the routing its own runs recorded and only the most recent record with `DEFAULT_ROUTING`, exempting the record of 2026-12-07 from that second comparison until task 7.3; rename the test accordingly together with its row in `docs/acceptance.md`; verify with `uv run pytest tests/unit/test_smoke_stored_records.py tests/unit/test_smoke_checks.py tests/unit/test_acceptance_audit.py`
- [x] 1.4 Document the default: the row of `openspec.models.archive.model` in the README's configuration reference, the routing sentence of the `apply` step in `docs/smoke/README.md`, DEV-32 in `docs/spec-review.md` with the rows of sections 4.3, 12, 16 and 19, and the matching entry among the README's known limitations; verify with `uv run pytest tests/unit/test_documentation.py tests/unit/test_spec_review.py`

## 2. Setting and announcements of the command line

- [x] 2.1 Add `execution.auto_commit` to `ExecutionSettings` in `src/sinsekvo/config.py` and to the template with `true`, add it to the departures of task 1.2, and regenerate the schemas with `uv run python -m tests.fixtures.schemas`; verify with `uv run pytest tests/unit/test_config.py tests/unit/test_config_digest.py tests/unit/test_schemas.py tests/unit/test_resources.py`, including a test that a file without the key resolves it to `true`
- [x] 2.2 Add `src/sinsekvo/execution/commits.py` with the three message forms and the title filter of design decision 4; verify with unit tests for every scenario of "Commit messages are one safe line" in `specs/progress-commits/spec.md`
- [x] 2.3 Report `autoCommit` in the answer of `run start` (`execution/session.py`): the setting and a clean baseline for a run, `null` without a run; verify with integration tests for the default, the setting turned off, an approved dirty baseline on the first and on a later start, and a completed plan
- [x] 2.4 Report `commit` in the answer of `run transition` (`execution/transitions.py`): the item's message when the transition completed an item, the final message when it completed the plan (also under `execution.archive_plan_automatically`), `null` otherwise; verify with integration tests for each scenario of "A completing transition names the commit", and that state and events are byte for byte what they are without the member
- [x] 2.5 Report `commit` in the answer of `sinsekvo archive` (`execution/plan_archive.py`): the archive message when the plan was moved and is committed, `null` otherwise; verify with integration tests for a moved plan, a repeated archive, the setting turned off and a dirty baseline
- [x] 2.6 Document the setting and the members in `README.md`: the configuration reference row, the rows of `run start`, `run transition` and `archive` in the command reference, the "Read-only Git" paragraph of the security model, and the update paragraph (provenance acknowledgement after an upgrade, the two commands to allow); verify with `uv run pytest tests/unit/test_documentation.py`

## 3. Skills and bundle rules

- [x] 3.1 In `tests/fixtures/bundle_rules.py`, accept exactly `git add -A` and `git commit -m "<message>"` for the skills `sinsekvo-apply` and `sinsekvo-archive` only, and add the rule of design decision 10 for files that name a commit command; verify with tests in `tests/unit/test_bundle_instructions.py` that each rule fails on an altered copy: a third skill or a worker that commits, another commit form, a missing attribution sentence, a missing check of the recorded message
- [x] 3.2 Rewrite the Git parts of `src/sinsekvo/resources/skills/sinsekvo-apply/SKILL.md`: the Git bullet of "What you may change", the line after `run start` that says whether the run commits, the `worktree.dirty` row (such a run commits nothing), a commit step after a closed attempt whose answer names a commit, the same step in the final stage, the three failure cases of design decision 7, and the no-attribution rule next to the commands; verify that the bundle rules and the instruction checks of `tests/fixtures/instructions.py` pass for the file
- [x] 3.3 Rewrite `src/sinsekvo/resources/skills/sinsekvo-archive/SKILL.md`: the status check before the archive, the commit when the answer names one and the worktree was clean, the report when it is left uncommitted, the failure cases and the no-attribution rule; verify as in 3.2
- [x] 3.4 Raise both skills to version 2 in `resources/index.json` and in their frontmatter and add the two digests to `tests/fixtures/released_assets.json` without changing a recorded one; verify with `uv run pytest tests/unit -k "bundle or released or resources or provenance_skills"` and that the five worker templates and the other four skills have unchanged digests
- [x] 3.5 Record the departure and the conventions: DEV-31 in `docs/spec-review.md` with the rows of sections 2.2 and 18, the README limitations (commits are on by default and made by the agent; a commit that was not made is carried by the next one; files a check generates belong in `.gitignore`), the README's workflow descriptions of apply and archive, and the skill conventions in `CLAUDE.md`; verify with `uv run pytest tests/unit/test_spec_review.py tests/unit/test_documentation.py`

## 4. Simulated agent and end-to-end tests

- [x] 4.1 Have the simulated agent in `tests/fixtures/agent.py` stage and commit when an answer of `run transition` or `archive` names a commit, with a Git call of its own that the logging wrapper does not record, and with a switch to leave a commit out; verify that the existing end-to-end tests pass unchanged in their assertions about state and events
- [x] 4.2 Extend `tests/integration/test_end_to_end.py`: a three-item plan leaves four commits with the announced messages and a clean worktree; the log of Sinsekvo's own Git calls holds only `rev-parse`, `status` and `ls-files`; an interrupted and continued plan has one commit per item; a failed or blocked stage commits nothing; verify with `uv run pytest tests/integration/test_end_to_end.py`
- [x] 4.3 Add end-to-end scenarios for the setting turned off, an approved dirty baseline (no commit, the developer's file stays uncommitted), a commit that is left out (later stages and the completion are unaffected, the next commit carries the work) and the plan archive with a clean and with a dirty worktree; verify that each maps to a scenario of the delta specifications and passes

## 5. Smoke harness

- [x] 5.1 Allow `Bash(git add:*)` and `Bash(git commit:*)` in the apply phases and the archive phase of `tests/smoke/phases.py` and repeat the lists in `docs/smoke/README.md`; verify with the unit test that compares the document with the phases
- [x] 5.2 Write `user.name` and `user.email` into the disposable repository's own Git configuration in `tests/smoke/workspace.py` during setup; verify with a unit test that a plain `git commit` succeeds in a repository the setup created, without a global identity
- [x] 5.3 Add the commit check to `tests/smoke/checks.py` (one commit per completed item, the final and the archive commit, each message exactly the announced line, a clean worktree after completion and after the archive, the first item committed when the first apply session is killed) and have `record` list the commits in `summary.md`; verify with tests on the synthetic sessions of `tests/fixtures/sessions.py`, including one whose commit carries a trailer and one with a missing commit
- [x] 5.4 Describe the new check and the commits in the step descriptions of `docs/smoke/README.md`; verify with `uv run pytest tests/unit -k smoke`

## 6. Gates before the real session

- [x] 6.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and, with nvm loaded, `SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest`; verify that all four pass with nothing skipped for a missing executable
- [x] 6.2 Run `openspec validate commit-items-sonnet-archive --type change --strict`; verify that it reports the change as valid

## 7. Real session and record

- [ ] 7.1 Ask the owner for the go-ahead, because the session consumes model usage and several hours; then run `uv run python -m tests.smoke run --workdir <dir outside this repository>`; verify that every step's checks pass, among them the commit check and the routing check with archive on `sonnet`. If the session cannot run, report it as blocked with the procedure and leave this group open
- [ ] 7.2 Repair every defect the session exposes with a test that would have caught it, list it in `docs/smoke/defects.md`, give changed skill bytes a new version, and repeat the affected steps; verify that the repeated steps pass
- [ ] 7.3 Store the record with `uv run python -m tests.smoke record --workdir <dir> --out docs/smoke/<date>-claude-code --defects <file>`, point `SMOKE_SUMMARY` in `tests/fixtures/documents.py`, `docs/compatibility.md` and the rows of `docs/acceptance.md` at it, and remove the exemption of task 1.3; verify with `uv run pytest tests/unit/test_smoke_stored_records.py tests/unit/test_documentation.py tests/unit/test_acceptance_audit.py` that both records pass and the new one shows the default routing and its commits
- [ ] 7.4 Run the four gates again as in 6.1; verify that all pass

## Workflow follow-up

- Archive the change with spec sync after the owner reviewed it.
- The working tree stays uncommitted until the owner asks for a commit; commit messages for this repository carry no AI attribution.

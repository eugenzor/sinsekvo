# Tasks

## 1. Pin check

- [x] 1.1 Add `action_pin_problems(workflow)` to `tests/unit/test_ci_workflow.py` under a new `# Action references` section, plus a test that it returns `[]` for the committed workflow. Verify that the test fails against the current `ci.yml` and names every floating `uses` reference.
- [x] 1.2 Add a test that alters a copy of the workflow (setup-uv back to `@v10` in `test`, a reference without a version in `audit`) and asserts the exact messages. Verify it passes with `uv run pytest tests/unit/test_ci_workflow.py`.

## 2. Workflow

- [x] 2.1 In `.github/workflows/ci.yml`, change every `astral-sh/setup-uv@v10` to `@v10.4.2`, `actions/checkout@v7` to `@v7.0.1` and `actions/setup-node@v7` to `@v7.2.0`, in all four jobs. Verify that `grep -n "uses:" .github/workflows/ci.yml` shows only exact tags and that the test from 1.1 now passes.

- [x] 2.2 Run the workflow only on pull requests: drop the `push` trigger from `.github/workflows/ci.yml` and update the trigger test, `docs/release.md` and the Purpose of `openspec/specs/continuous-integration/spec.md`. Verify that `uv run pytest tests/unit/test_ci_workflow.py` passes.

## 3. Gates

- [x] 3.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, then `. ~/.nvm/nvm.sh && SINSEKVO_REQUIRE_OPENSPEC=1 SINSEKVO_REQUIRE_UV=1 uv run pytest`. Verify that all four pass with nothing skipped.
- [x] 3.2 Run `openspec validate fix-ci-action-pins --strict` and verify it passes.

## Workflow follow-up

- The owner commits and pushes. Nothing in this repository pushes.
- Confirm with `gh run list` and `gh run view <id>` that every job gets past "Set up job". Triage any later test failures as separate changes.
- Archive the change once CI has resolved every action.

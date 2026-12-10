# Proposal

## Why

Every CI run since the plan-documents change has failed at "Set up job" before running any code. The workflow references `astral-sh/setup-uv@v10`, but that project no longer publishes a floating `v10` tag, only exact releases such as `v10.4.2`. GitHub cannot resolve the reference, so every job fails within seconds. The repository's CI requirements (gates on every platform, contract tests, the wheel test, minimum dependencies, the audit) have therefore never been proven on GitHub, and `docs/release.md` asks for a green CI run before a release.

## What Changes

- Pin every action the CI workflow uses to an exact release tag (`vMAJOR.MINOR.PATCH`) that exists upstream. That is `astral-sh/setup-uv@v10.4.2`, `actions/checkout@v7.0.1` and `actions/setup-node@v7.2.0`, in every job.
- Add a static check to `tests/unit/test_ci_workflow.py` that rejects any `uses:` reference that is not pinned to an exact release tag. Like the other checks in that file, it has a test showing that it fails on an altered copy of the workflow.
- Floating major tags (`@v7`, `@v10`) are no longer allowed, even for actions whose major tags still resolve today.
- The workflow runs only on pull requests, no longer on pushes to `main`. The trigger test, `docs/release.md` (the audit paragraph and release step 4) and the Purpose of the `continuous-integration` spec say so.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `continuous-integration`: a new requirement that every action the workflow uses is pinned to an exact release tag, so that a tag an upstream project removes or never publishes can't silently break every job.

## Impact

- `.github/workflows/ci.yml`: the eleven `uses:` lines across the `test`, `openspec-releases`, `minimum-dependencies` and `audit` jobs.
- `tests/unit/test_ci_workflow.py`: one check function and two tests.
- No source code, package metadata, bundled asset or document changes. The CI jobs run the same commands as before.
- Once CI gets past setup, the test suite runs on GitHub for the first time. Failures that show up there (macOS, Python 3.14, the minimum-dependency or audit jobs) are outside this change and are handled separately.
- Exact tags have to be raised by hand to get action updates. That is the intended trade-off.

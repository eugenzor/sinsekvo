# Design

## Context

`.github/workflows/ci.yml` has four jobs (`test`, `openspec-releases`, `minimum-dependencies`, `audit`), and they use three actions: `actions/checkout`, `astral-sh/setup-uv` and `actions/setup-node`. All three are referenced by floating major tags. `tests/unit/test_ci_workflow.py` reads the workflow as data. Each check there is a `*_problems` function that returns a list of messages, and a companion test shows that the check fails on an altered copy. Tests cannot use the network (`tests/unit/test_security_static.py`, `tests/integration/test_no_network.py`), so no test can ask GitHub whether a tag exists.

The upstream tags were checked with `gh api repos/<owner>/<repo>/git/ref/tags/<tag>` on 2026-12-08:

| Action | Floating tag in use | Exact tag to pin | Commit |
| --- | --- | --- | --- |
| `astral-sh/setup-uv` | `v10` (does not exist) | `v10.4.2` | `36300bab3f61` |
| `actions/checkout` | `v7` | `v7.0.1` | `3d3c42e5aac5` |
| `actions/setup-node` | `v7` | `v7.2.0` | `8fccf151e3ba` |

## Goals / Non-Goals

**Goals:**
- Every job resolves its actions and reaches its commands.
- A static check catches a reference that isn't an exact release tag before it is pushed.

**Non-Goals:**
- Checking in a test that a tag exists upstream. That needs the network, and the static rule together with a real CI run covers it.
- Fixing test failures that show up once the jobs run on GitHub's machines for the first time.
- Automating action updates (Dependabot or Renovate). That can be added later without changing this requirement.

## Decisions

**Exact release tags rather than floating major tags.** A floating tag depends on the upstream project continuing to move it, and `astral-sh/setup-uv` stopped doing that, which caused this outage. Exact tags resolve as long as the release exists, and every upgrade becomes a reviewed diff.

**Exact release tags rather than commit SHAs.** A SHA is immune to a tag being moved and is the strictest supply-chain option. But it hides the version from a reader, needs a `# vX.Y.Z` comment to stay legible, and the check would then have to parse comments. The workflow is read-only (`contents: read`, no secrets, nothing published, all enforced by `publishing_problems`), so the risk of a moved tag is small. If a later change wants SHAs, the check's pattern is the one place to tighten.

**Same check pattern as the rest of the file.** An `action_pin_problems(workflow)` function walks `jobs.*.steps[*].uses` and returns `job <name> uses <ref>, not an exact release tag` for each step that doesn't match `^[\w.-]+/[\w.-]+@v\d+\.\d+\.\d+$`. One test asserts it returns `[]` for the committed workflow. Another alters a copy (setup-uv back to `@v10` in `test`, a reference without a version in `audit`) and asserts the exact messages. Regular expressions are fine here because the ban on them applies only to `src/sinsekvo/plans/`.

## Risks / Trade-offs

- [Pinned actions fall behind upstream and miss fixes] → Raising them is a one-line diff that the check still accepts. A bot can raise them later.
- [An exact tag that doesn't exist upstream passes the static check] → The check enforces the form only. The first CI run after a change shows whether the tag resolves, and the tags in this change were checked against the GitHub API.
- [CI reaches the tests for the first time and other jobs fail] → Expected. Those failures are triaged as their own changes and don't block this one.

## Migration Plan

Edit the workflow and the test, run the four gates locally, then the owner pushes. Rollback is reverting the commit, but the previous state cannot run at all, so in practice nothing would be rolled back.

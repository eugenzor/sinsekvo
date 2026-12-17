# Proposal

## Why

A review of `adaptive-repair-and-amendment` after its implementation found one behavior that
breaks its own requirement, one scenario that no implementation can satisfy, one behavior that
exists without a scenario or a test, and one step its design names that nothing carries out.
They are small, but the first loses an instruction to a worker and the second would enter the
base specifications as written when that change is archived.

- **The amendment hint is lost by a later approval.** `run context` reports `amended` only from
  the current approval. When an amended item waits at Propose and the plan is approved once more
  for an unrelated edit, `amended` turns `false` although the item's change was never brought in
  line. The requirement says `true` until a Propose attempt passes.
- **A scenario of `status` contradicts the contract it extends.** It asks for empty `approvals`
  under `persisted` for a plan without state, where `persisted` is `null`, and the apply skill
  tells a never-approved plan from a withdrawn approval by that `null`.
- **The commit that `run start` names was specified from a wrong premise.** Its design assumed
  that no item work exists when a run starts. A blocked item always has uncommitted work, so in
  the two cases that motivated the commit (an amended plan, a raised attempt limit) `run start`
  names none and the files go into the item's commit. Where it does fire most often, the first
  start of a plan that was never committed, there is no scenario, no test and no word in the
  apply skill.
- **An amendment is not recorded in `metadata.json`.** The design of the amendment lists
  `plan record --activity proposal` among its fixed steps; no requirement and no skill has it, so
  `proposalRevisions` skips every amended revision.

## What Changes

- `run context` reports `amended` as `true` from the approval that returned an item to Propose
  until a Propose attempt of that item passes, whatever approvals are recorded in between. An
  item amended before its first Propose passed stays `false`, as implemented.
- The `status` scenario for a plan without recorded state is corrected: `persisted` is `null`
  and neither approvals nor adaptive repairs are reported. No behavior changes.
- The commit of Sinsekvo's own files keeps its behavior and gains the missing scenarios: the
  first start of a plan whose directory was never committed names `Plan <plan-id> revision <n>`,
  and an amended plan or a changed configuration beside the work of an unfinished item names no
  commit and is committed with that item.
- The apply skill says the same: what the commit of `run start` covers, and, when `run start`
  names none although Sinsekvo's own files are uncommitted, that the agent commits nothing and
  tells the developer that they go into the item's commit.
- The apply skill records an amended plan with `sinsekvo plan record <plan-id> --activity
  proposal` between its validation and its approval. Its version is raised to 4.

Nothing is breaking: no persisted format, no exit code and no option changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

All four deltas change requirements that `adaptive-repair-and-amendment` adds or modifies. That
change is implemented and not yet archived, so this change is applied on top of it and archived
after it; `scope-amendment` exists in `openspec/specs/` only from that archive on.

- `scope-amendment`: "Propose continues the owned change of an amended item" states for how long
  `amended` holds and that later approvals do not end it.
- `plan-status`: "Status reports approvals and adaptive repairs" states what a plan without
  recorded state reports.
- `progress-commits`: "Run start names the commit of Sinsekvo's own files" gains the scenarios of
  the first start and of own files beside unfinished item work.
- `apply-workflow`: "An approved amendment is written exactly as approved" gains the record in
  `metadata.json`; "Completed work is committed" gains the start that names no commit although
  Sinsekvo's own files are uncommitted.

## Impact

- Code: `src/sinsekvo/execution/dispatch.py` (`is_amended`). Nothing else in the engine changes.
- Bundled assets: `resources/skills/sinsekvo-apply/SKILL.md` (version 4), `resources/index.json`,
  `tests/fixtures/released_assets.json`, `tests/fixtures/release.py`.
- Real session: unchanged. Its phases perform no amendment, so its allow-lists gain no rule.
- Tests: `tests/fixtures/agent.py` (the simulated amendment records the plan), run dispatch,
  plan approval, status, progress commits, the apply skill, the end-to-end amendment scenario.
- Documents: `README.md` (the `run start` row, continuation), `CHANGELOG.md`, `CLAUDE.md`.
- No dependency, schema or configuration change.

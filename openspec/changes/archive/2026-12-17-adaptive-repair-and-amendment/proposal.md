# Proposal

## Why

Running the 50-item plan `scholar-radar` with Sinsekvo 0.1.0 stopped four times on problems that
needed no product decision: a routine repair after a failed verification had no attempt left, a
re-approved plan verified unrepaired work, and a flaky test of an archived item blocked the
current item twice. Each time the developer had to edit `plan.md` and the OpenSpec change by hand.
A fifth problem was a commit with an attribution trailer, made outside the two moments the apply
skill covers. The engine should repair what is repairable within recorded bounds, and ask the
developer only for decisions.

## What Changes

**The attempt budget and the resume of a blocked item**

- Apply attempts are counted per round. A round begins each time an item enters `apply`, so a
  failed verification always leaves room for its repair. The Verify budget bounds the number of
  repair rounds.
- An item that was blocked after a failed verification resumes at `apply` with the findings, not
  at `verify` on unrepaired work.
- Starting Verify while the change has open tasks returns the item to `apply` without using an
  attempt.
- The `attempts.exhausted` blocker and the `run.blocked` refusal name the stage, the attempts
  used and allowed, and both remedies: an approved plan revision or a raised
  `execution.max_attempts_per_stage`.

**Adaptive repair, on by default**

- New settings `execution.adaptive_repair.paths` (path patterns, by default common test
  locations) and `execution.adaptive_repair.max_per_plan` (default 5). An empty list turns the
  feature off.
- The verifier classifies each failing check as caused by the item or not. A failure the item
  did not cause, in a file the patterns allow, goes through the existing repair loop: the apply
  worker repairs it, records it as a task of its change and reports it.
- The command line checks every named file against the patterns and the limit, records the repair
  in the attempt and the event, and `status` and the final report list it. A repair outside the
  patterns or beyond the limit blocks the item.

**Scope amendment with the developer's approval**

- When a remedy lies outside the item's scope and outside the repair policy, the apply skill ends
  the run and proposes the exact text to add to the item's prompt. After the developer's explicit
  yes it writes that text, raises the revision and approves the new digest with a recorded note.
- `plan approve` takes `--note`, records the amended items, and sends an amended started item
  back to Propose, so that the propose worker brings the OpenSpec change in line before Apply
  continues. `openspec-update-change` is used for that when it is installed.

**Commits**

- The rule against attribution lines covers every commit an agent makes in the repository, also
  one the developer asks for outside a skill's own steps.
- `run start` announces a commit when the only uncommitted files are Sinsekvo's own
  (configuration, manifest, managed assets, the plan directory), with a fixed one-line message.

**Formats**

- **BREAKING**: `state.json` is written with `schemaVersion` 2. Version 1 is still read and is
  upgraded by the next state-changing command; an earlier Sinsekvo release cannot read a
  version 2 state.
- Evidence files may declare `schemaVersion` 2, which adds the origin of a finding and the list
  of adaptive repairs. Version 1 files are still accepted.
- Every bundled skill and the apply and propose worker templates get a new version.

Not part of this change: a `run retry` command. With the per-round budget the reported dead end
cannot occur, and a raised attempt limit is already recorded through the provenance
acknowledgement of the next `run start`.

## Capabilities

### New Capabilities

- `adaptive-repair`: the bounded repair, inside an item's Apply stage, of a failure the item did
  not cause: which files the configuration allows, how a repair is admitted or refused at a
  transition, the limit per plan, and what `run context` tells the workers.
- `scope-amendment`: how the definition of a started item is changed by a newly approved plan
  revision: the recorded definition, the return to Propose, and what the approval records.

### Modified Capabilities

- `stage-transitions`: Apply attempts are counted per round; a failed verification needs only
  Verify budget; Verify starts only on a change without open tasks; the exhausted budget is named
  with its counts.
- `run-session`: a failed verification resumes at Apply; the refusal of a blocked plan names the
  remedies; a raised attempt limit applies to a blocked item.
- `verification-evidence`: schema version 2 with the origin of a finding and the adaptive repairs
  of implementation evidence.
- `project-configuration`: the two adaptive repair settings, their defaults and validation.
- `execution-state`: state schema version 2, the upgrade of version 1 documents, and the new
  members of item, attempt and approval records.
- `plan-approval`: `plan approve --note`.
- `plan-status`: `status` reports the approval history and the adaptive repairs.
- `apply-workflow`: the amendment proposal, the inspection of adaptive repairs, the report's
  deviations, and the commit that `run start` announces.
- `verify-workflow`: classification of failing checks by origin, the review of adaptive repairs,
  and the verdict rule for failures outside the item.
- `stage-workers`: the apply worker's adaptive repairs, the propose worker's revision of an
  amended change, and the optional update skill.
- `workflow-safety`: no attribution in any commit; the approved scope is widened only by the
  configuration or by an approved amendment.
- `progress-commits`: `run start` names the commit of Sinsekvo's own files; two new message
  forms.
- `propose-workflow`: revising the prompt or criteria of a started item.
- `openspec-integration`: `openspec-update-change` is discovered as an optional skill.

## Impact

- **Code**: `execution/policy.py`, `transitions.py`, `session.py`, `dispatch.py`, `approval.py`,
  `bookkeeping.py`, `commits.py`, `worktree.py`; `persistence/state.py` and `events.py`;
  `verification/evidence.py`; `config.py` and `resources/templates/config.yaml`;
  `reporting/status.py`; `reconcile/rebuild.py`; `openspec/workflows.py`; `cli.py`.
- **Bundled assets**: the six skills, the apply and propose worker templates, `index.json`,
  `tests/fixtures/released_assets.json`, the rules in `tests/fixtures/bundle_rules.py`, and the
  JSON Schemas in `resources/schemas/`.
- **Existing projects**: a configuration without the new keys resolves to the defaults, so
  adaptive repair is active after the upgrade. The configuration digest and the skill versions
  change, so the next `run start` of a plan in progress asks for
  `--acknowledge-provenance`. A plan in progress keeps its records.
- **Documents**: the README (command reference, configuration reference, known limitations),
  `docs/spec-review.md` (adaptive repair departs from sections of specification v0.5 that stop
  on any change outside the item), `docs/acceptance.md`, `CHANGELOG.md` and `CLAUDE.md`.
- **Not affected**: Git stays read-only for the command line (`status`, `ls-files`,
  `rev-parse`); no new dependency; no change of the plan grammar or the plan digest.

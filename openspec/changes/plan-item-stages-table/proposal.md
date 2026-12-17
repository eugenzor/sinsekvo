# Proposal

## Why

After a plan has run, nothing in the plan shows what each item took: which model worked on each stage, how long it ran and roughly what it cost. The times, models and efforts are already recorded per attempt in `state.json`, but they are visible only in the JSON form of `sinsekvo status`, and token use and cost are not recorded at all. A developer who reviews a finished item in `plan.md` should see these figures beside it.

## What Changes

- **Stages table in the plan.** When an item completes, Sinsekvo writes a `#### Stages` section as the last section of that item in `plan.md`, in the same atomic write that ticks its checkbox. The table has one row per stage the item ran (explore, propose, apply, verify, archive) with the columns action, model, effort, tokens, price, started at and duration.
- **The table is optional and never blocks.** A value that cannot be obtained leaves its cell empty; a table that cannot be written is left out and only the checkbox is ticked. No failure to obtain or write these figures fails a transition, blocks an item or ends a run.
- **Token use from the host's worker transcript.** `run transition` accepts the identifier of the worker that ran the stage (`--worker-id`, repeatable). On Claude Code the command line reads that worker's transcript under the user's Claude Code directory and sums the tokens of its model calls: input, output, cache write and cache read, per model. On Codex, or when the transcript is missing or unreadable, the usage stays unknown.
- **Rough price from configured rates.** A new optional `pricing` mapping in `sinsekvo/config.yaml` holds rates per model in USD per million tokens. The price of an attempt is computed when it closes and stored with it; a model without rates leaves the price unknown. No rate is bundled.
- **Usage is stored on the attempt.** `state.json` moves to schema version 3: every attempt records `usage`, or `null`. Versions 1 and 2 are still read and are upgraded by the next write.
- **Digest version 2.** The approval digest leaves the `#### Stages` sections out, as it already disregards the checkbox bytes, so writing a table does not invalidate the approval. A plan approved under digest version 1 keeps that version and gets no table until it is approved again.
- **The section belongs to the command line.** It is accepted only in a checked item. On a completed item, a section that differs from what the records render is reported as `plan.stages_mismatch` and restored by the existing repair path; a missing section is not a finding.
- **Status shows the same rows.** `sinsekvo status` reports the stage rows of every item and of the final verification in its JSON form, and the rows of the item in progress in its text form.
- **The apply skill passes the worker identifier.** `sinsekvo-apply` gets a new version that passes the identifier the host returned for a delegation, and nothing when the host returned none.
- **Recorded deviation from the specification.** Sections 9 and 10 of the specification allow only the checkbox character of an approved plan to change. This change adds one more command-line-owned region; `docs/spec-review.md` and the README's known limitations record it.

## Capabilities

### New Capabilities

- `stage-usage`: how the token use and the rough cost of a stage attempt are obtained from the host, priced, recorded and left unknown when they cannot be obtained.
- `plan-stages-table`: the `#### Stages` section of a completed item in `plan.md`: its rows and formats, when it is written, when it is left out, and that it never blocks.

### Modified Capabilities

- `plan-format`: an item may hold a third level-4 section, `Stages`, last and only when its checkbox is checked.
- `plan-approval-digest`: digest version 2 leaves the `Stages` sections out of the `plan.md` input; a recorded approval is compared in its own digest version.
- `stage-transitions`: `run transition` accepts `--worker-id`; item completion writes the checkbox and the table in one replacement of `plan.md`.
- `execution-state`: `state.json` schema version 3 with `usage` on every attempt; version 2 is read and upgraded like version 1.
- `project-configuration`: the optional `pricing` mapping, empty by default, validated strictly and left out of the configuration digest.
- `plan-status`: the stage rows in the JSON and text forms.
- `reconciliation`: the finding `plan.stages_mismatch` with the action `repair`.
- `apply-workflow`: the skill passes the worker identifier of a delegation and never invents one.

## Impact

- **Plan grammar and digest** (`src/sinsekvo/plans/`): the parser records the byte range of a `Stages` section, a new diagnostic code rejects it in an unchecked item, `digest.py` gains version 2 while version 1 stays computable, and `completion.py` gains the combined write beside `write_marker`.
- **State and transitions** (`persistence/state.py`, `execution/transitions.py`, `execution/bookkeeping.py`, `cli.py`): schema version 3, the `--worker-id` option, usage attached when an attempt closes, and the table rendered at item completion.
- **Agent adapters** (`agents/adapters/`): the Claude Code adapter reads a worker transcript; this is a read under the user's home directory, as the host override check already does for the settings file.
- **Configuration** (`config.py`, `resources/templates/config.yaml`): the `pricing` key and its exclusion from the configuration digest.
- **Reporting and reconciliation** (`reporting/status.py`, `reconcile/`): the stage rows, the new finding and its repair.
- **Bundled assets**: a new version of `sinsekvo-apply`, with its digest in `tests/fixtures/released_assets.json`; regenerated JSON Schemas for the state and the configuration.
- **Documents**: README (option reference, configuration reference, known limitations), `docs/spec-review.md`, `docs/acceptance.md`, `CHANGELOG.md`, and the plan and execution conventions in `CLAUDE.md`.
- **Compatibility**: a state written as version 3 is not readable by an earlier Sinsekvo release. Plans approved earlier keep working unchanged and without a table.
- **No new dependency, no network access, no new command.**

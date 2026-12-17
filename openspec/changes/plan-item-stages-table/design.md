# Design

## Context

See `proposal.md` for the motivation. The facts that shape the approach:

- **What is recorded today.** Every attempt in `state.json` holds its stage, `startedAt`, `finishedAt`, the requested model and effort, and the observed model and effort when the worker reported them. Token use and cost are recorded nowhere.
- **`plan.md` is approved byte for byte.** Digest version 1 covers every byte except the completion markers, and `write_marker` is the only writer: it changes one byte. An approval is compared as the pair of digest value and digest version (`check_approval`).
- **Item completion is already a plan write.** `complete_item` writes the completion intent, the state and the event, then `tick_checkbox` re-validates the plan and sets the marker. Reconciliation repairs a completed item whose box is unchecked (`plan.checkbox_missing`, action `repair`) by running `tick_checkbox` again.
- **The command line calls no model.** Only the orchestrating agent sees a worker return. The host hands the orchestrator one token figure with a delegation result; measured in one session it was the size of the worker's last context (68,954), not the sum over its model calls (209,553), and the host's documentation does not describe it.
- **Claude Code keeps a transcript per worker** at `~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl`. The location is documented; the line format is not. In the sample every model call appears on one line per content block, each line repeating the same `message.id`, `message.model` and `message.usage` (input, output, cache creation and cache read tokens). Transcripts are deleted after 30 days by default.
- **The command line already reads under the user's home directory**: the host override check reads `~/.claude/settings.json`.
- **The developer's rule for this change**: the table is optional. Whatever cannot be obtained is left out, and nothing about it blocks.

## Goals / Non-Goals

**Goals:**

- One write of `plan.md` per item, at the moment the checkbox is ticked, with the existing crash recovery covering it.
- Every byte of an approved `plan.md` stays either approved or derived from the records by the command line.
- A price that follows the real token use of the workers, with the input, output and cache split.
- No failure of usage collection, pricing, rendering or the table write changes the outcome of a transition.

**Non-Goals:**

- A table for an item in progress or for the final verification in `plan.md`; `sinsekvo status` shows those rows.
- The tokens of the orchestrating session, which belong to no stage.
- The tokens of subagents that a worker starts itself; their transcripts are separate files.
- Token use on Codex. The adapter reports none until a documented source exists.
- Bundled prices, a price lookup, or any network access.
- Using the transcript's model as the attempt's observed model. The provenance gate keeps its current input.
- Moving a plan approved under digest version 1 to version 2 automatically.

## Decisions

### 1. The table is a third item section, written with the checkbox

`#### Stages` is the last level-4 section of an item, after `Prompt`. At item completion the plan is re-validated as today, and one atomic replacement sets the marker byte and inserts the section directly after the line ending of the item's last non-blank line. The order stays intent, state, event, then `plan.md`.

The new writer lives in `plans/completion.py` beside `write_marker` and shares its guard: the file on disk must still equal the validated bytes. `write_marker` and its one-byte guarantee are unchanged and are what the fallback uses.

*Alternatives considered.* Updating the table after every stage means five or more plan writes per item, each a crash point with its own recovery; the developer chose one write at completion. A separate file beside `plan.md` needs no grammar or digest change, but the developer wants the figures in the plan.

### 2. Digest version 2 leaves the sections out

In digest version 2 the `plan.md` input is the file with every validated marker byte set to a space and every `Stages` section removed: the blank line directly above its heading, if there is one, through its last non-blank line, each with its line ending. The header line of the framing names version 2. Version 1 stays computable.

Which version is computed: version 1 when the current recorded approval has version 1 and still matches in version 1; version 2 in every other case. So a plan approved by an earlier release keeps matching, and a plan that needs an approval anyway is approved under version 2. The table is written only under a version 2 approval, because under version 1 it would change the digest.

*Alternative considered.* Re-keying a matching version 1 approval to version 2 at `run start` would give earlier plans a table, but it adds an approval the developer did not give and a migration of `metadata.json`; left out.

### 3. The section is derived, and the records decide its bytes

Leaving bytes out of the digest must not open a region of an approved plan that anyone can write. Three rules close it:

- **Grammar.** The section is accepted only in an item whose checkbox is checked; in an unchecked item it is a diagnostic with a new code. Its content is not interpreted by the parser, which records only its byte range.
- **Equality.** For a completed item, reconciliation renders the section from `state.json` and compares it with the bytes in the plan, literally. A difference is the finding `plan.stages_mismatch`.
- **Repair, not review.** The finding has the action `repair`: the commands that already repair `plan.checkbox_missing` replace the section with the rendered bytes, under the lock and with the changed-on-disk guard. A missing section is never a finding.

Everything the rendering needs is in `state.json`, including tokens and cost (decision 6), so the expected bytes never depend on the transcript, the configuration or the clock.

*Alternatives considered.* The action `resolve` would stop the run until a human restored the table, which contradicts "never blocks". Validating the table's shape in the parser needs a table grammar without regular expressions and still accepts wrong figures.

### 4. Containment: where a failure stops

Two boundaries implement "never blocks":

- **Usage collection** runs when an attempt is closed and returns a usage record or nothing. Every failure inside it (no worker identifier, a malformed one, no transcript, an unreadable or unexpected file, an adapter without support) yields nothing and a diagnostic on stderr. The transition proceeds and exits as it would have without the option.
- **The table write** falls back to `write_marker`. When the approval has digest version 1, the item's last line has no line ending, or the rendering or the combined update cannot be produced, only the marker is written.

What still blocks is what blocks today and is not about the table: a plan that changed on disk between validation and the write (`plan.changed_on_disk`).

### 5. Usage comes from the worker transcript, through the adapter

`run transition` gains `--worker-id`, repeatable because one attempt can delegate more than once (a verifier asked to correct its own document). The orchestrator passes the identifier the host returned for the delegation. The option is read only when the transition closes an attempt.

The adapter of the configured provider answers "the usage of these workers". The Claude Code adapter:

- validates each identifier through `core/identifiers.py` (ASCII letters, digits, `-` and `_`, bounded length) before any file system access;
- finds the file by listing the `subagents` directories below `<home>/.claude/projects` and comparing entry names literally with `agent-<id>.jsonl`, so that an identifier never becomes part of a path; exactly one regular file must match;
- reads the file line by line and takes from it only non-negative integers, the message identifier and the model name;
- counts one model call per distinct `message.id`, the last line winning, and skips a call whose four counts are all zero;
- returns nothing if any counted call is malformed, if no call is counted, or if any of the given workers yields nothing. A partial sum would understate silently.

The Codex adapter and the base class return nothing.

*Alternatives considered.* The host's figure in the delegation result needs no file access but measures the last context, not the spend, and is undocumented. A `SubagentStop` hook receives the transcript path but requires writing the host's settings, which Sinsekvo never does. OpenTelemetry metrics carry the worker type, not the delegation.

### 6. Usage and cost are stored on the attempt; `state.json` version 3

An attempt gains `usage`, `null` or an object: the source, the worker identifiers, the number of model calls, the four token counts per model in order of first use, and `costMicroUsd`, an integer or `null`. Storing the cost freezes it: a later change of the rates changes no recorded attempt and no rendered table.

A new member needs a new schema version, because unknown members are rejected. The mechanism of version 2 is generalized: the members each version added are listed by record kind; a state of an older version is read with the later members at their initial values, is written back unchanged by a read-only command, and is written as version 3 by the first transition. The evidence-backed reconstruction builds attempts with `usage: null`. The event schema is unchanged; usage is not event data.

*Alternative considered.* A separate usage file in the plan's runtime directory avoids the version, but the rendering would then depend on two files, and losing the second would make the repair of decision 3 erase figures from the plan.

### 7. Rates live in the configuration and stay out of its digest

`pricing` maps a model identifier, exactly as the transcript states it, to four rates in USD per million tokens: `input`, `output`, `cache_write`, `cache_read`. Every entry holds all four, each zero or greater. The bundled default is an empty mapping, so no price ships that could go stale.

The cost of an attempt is the sum over its models of tokens times rate, computed in decimal arithmetic and rounded half up to a whole micro-USD. If one of its models has no entry, the cost is `null`: a price that leaves a model out would read as a lower price.

`pricing` is excluded from the configuration digest. The digest is part of the provenance snapshot, and a change of it must be acknowledged at `run start`; rates do not affect how a stage executes, so entering them during a plan must not demand that.

### 8. One rendering, two readers

A single function renders the rows of a target from its attempts; the plan writer, the reconciliation comparison and `status` all use it. The formats are in `specs/plan-stages-table/spec.md`. Points that are decisions:

- **One row per stage**, with the attempt count in the action cell when there are several (`apply x3`); durations and figures are summed.
- **Model**: the models the transcripts name, or the requested model when no attempt of the stage has usage. **Effort**: the requested effort.
- **A sum that misses an attempt is marked** with a trailing `+`; a cell with nothing known is empty.
- **Times in UTC**, since the file is committed and the bytes must not depend on the machine. **Duration** is the wall-clock time of the attempts from the command line's own records.
- **Cells are padded** to the column width so that the table reads in an editor; the line ending is that of the item's completion line.

### 9. The deviation from the specification is recorded, not hidden

Sections 9 and 10 of the specification allow only the checkbox character to change and require re-approval for any other edit. The specification text is not edited. `docs/spec-review.md` gains the deviation with its reason on the rows of those sections, and the README names it among the known limitations, as the release conventions require for a user-visible deviation.

## Risks / Trade-offs

- **The transcript line format is undocumented** and may change with a Claude Code release → the reader accepts only the exact members it needs and returns nothing otherwise, so a change empties the tokens and price cells and breaks nothing. The real-session harness compares the recorded usage with the stream of the same session, so a silent miscount shows up there.
- **A worker's own subagents are not counted** → stated in the README. The bundled worker templates do not ask a worker to delegate.
- **The Claude Code directory can be relocated** (`CLAUDE_CONFIG_DIR`) → the transcript is then not found and the usage is unknown, as the host override check already assumes `~/.claude`.
- **A large transcript slows the closing transition** → the file is read as a stream, line by line, and only once per worker.
- **Duration includes idle time** when a session died during an attempt and the attempt was continued later → stated in the README; the figure is labelled duration, not compute time.
- **An attempt that ended with its session has no usage** → the row's sums carry the `+` mark.
- **A hand edit of the table is overwritten by the repair** → the section is documented as the command line's; the finding names the item before the repair runs.
- **A state written as version 3 cannot be read by an earlier release** → the same trade-off as version 2; recorded in the changelog.
- **Plans approved under digest version 1 get no table** → stated in the README; the next approval of such a plan is recorded under version 2.
- **The identifier is self-reported by the orchestrator** → a wrong identifier can attribute another worker's tokens to the attempt. It can affect only the figures, never a gate.

## Migration Plan

No step is required of a user. An existing state is upgraded by its next transition, an existing configuration resolves `pricing` to the empty mapping without being rewritten, and an existing approval keeps its digest version. `sinsekvo update` installs the new version of `sinsekvo-apply`; until then the orchestrator passes no worker identifier and the tables hold times, models and efforts only.

Rollback is the previous release, for repositories whose states are still version 2. A plan that already holds a `Stages` section does not validate under an earlier release until the section is removed.

## Open Questions

- Whether a later change should re-key matching version 1 approvals so that plans in flight gain tables.
- Whether a worker's nested subagents should be followed through the transcript metadata once that layout is documented.

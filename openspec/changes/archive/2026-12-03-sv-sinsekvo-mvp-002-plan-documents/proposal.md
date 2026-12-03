# Proposal

## Why

Sinsekvo's unit of work is an initiative plan, and specification section 8 makes one Markdown file, `sinsekvo/plans/<plan-id>/plan.md`, the only canonical form of it. Item 001 delivered the package, the CLI conventions and the OpenSpec adapter, but nothing can read a plan yet. Approval, execution, status and listing (items 003 and 004) all need the same deterministic answers first: is this plan valid, what are its items and prompts, which bytes are approved, and where exactly is each completion checkbox. This change is item 002 of `plan.md` and delivers those answers.

## What Changes

- Add a plan parser built on markdown-it-py CommonMark tokens that implements the grammar of specification section 8.2 and nothing more lenient: one H1 title, three metadata entries, the `Goal`, `Acceptance criteria` and `Items` sections in order, and per item a completion line, a `Change ID`, a `Depends on` entry, criteria and one fenced `text` prompt. Everything inside a fence is literal text.
- Extract every prompt as the exact bytes between its delimiter lines, and record the byte offset of every item completion marker.
- Validate every rule of section 8.2 and report all problems in one run, each with a stable code and a line number: structure and order, heading format, completion lines, fields, safe identifiers, plan ID equal to the directory name, unique item and change IDs, dependencies that exist, precede their dependents and form no cycle, non-empty criteria and prompt fences.
- Reject change IDs that collide with another known plan, active or archived, or with an OpenSpec change that the plan does not own, active or archived.
- Reject companion files that leave the plan directory through a symbolic link.
- Add the approval digest: SHA-256 over `plan.md` with only the validated completion marker bytes normalized, plus `proposal.md`, framed with paths and lengths, reported with its algorithm and digest version.
- Add a completion-marker primitive that changes exactly one byte of a validated plan and writes the result by atomic replacement, for the execution engine of item 003 to call under its lock.
- Add `metadata.json`, a versioned record of plan creation, proposal revision activity and final completion that is never part of the digest.
- Add `sinsekvo plan validate <plan-id> [--json]`: read-only; reports validity, all diagnostics, the plan revision, the ordered item summary and the digest; exits with code 2 when the plan is invalid.
- Add `sinsekvo plan record <plan-id> --activity exploration|proposal [--json]`, the one command through which the explore and propose skills record creation and revision activity. Specification section 10 names no command for this; the decision is documented in `design.md`.
- Detect legacy JSON plans and Markdown plans without completion checkboxes, report them as requiring explicit migration and review, and never rewrite them.
- Extend the OpenSpec on-disk inspection so that all archived change identifiers can be listed in one pass.
- Add tests: a corpus of valid and invalid fixture plans, byte-preservation and one-byte-difference tests, digest invariance tests, the section 8.1 example and this repository's root `plan.md` as valid inputs, and a 500-item size test.

Not part of this change: recording approval, runtime state and the repository lock (item 003); `status` and `list` output (item 004). No JSON plan mirror and no separate prompt files are created, by any code path.

## Capabilities

### New Capabilities

- `plan-format`: the grammar of the canonical Markdown plan, how prompts and completion markers are located in it, and which older plan formats are recognized as legacy.
- `plan-validation`: the rules a plan must satisfy beyond its grammar, how problems are reported, and the `sinsekvo plan validate` command.
- `plan-approval-digest`: which bytes the approval digest covers, how they are framed and which edits change it.
- `plan-completion-marker`: how one item's completion checkbox is changed without touching any other byte.
- `plan-metadata`: the `metadata.json` record of creation, proposal revisions and completion, and the `sinsekvo plan record` command that maintains it.

### Modified Capabilities

- `openspec-integration`: adds a requirement to enumerate every archived change with the identifier its directory name carries, so that collision checks do not query the archive once per change ID.

## Impact

- **Code**: new package `src/sinsekvo/plans/` (source text and line index, token blocks, grammar parser, models, rules, companions, collisions, digest, completion marker, metadata, validation service); `src/sinsekvo/cli.py` gains the `plan` command group with `validate` and `record`; `src/sinsekvo/openspec/inspect.py` gains the archive enumeration.
- **Tests**: new plan fixtures under `tests/fixtures/plans/`, a plan-writing helper in `tests/fixtures/`, unit tests for every module and integration tests for both commands.
- **Project files**: `CLAUDE.md` gains the plan conventions (where plan knowledge lives, how diagnostics are added).
- **Dependencies**: none added. markdown-it-py, declared by item 001, is used for the first time (4.3.0 in `uv.lock`).
- **External systems**: reads `openspec/changes/` on disk through the item 001 inspection module. The OpenSpec executable is not started by either new command. No network access.
- **Later items**: 003 builds approval, `run context` and the completion transition on the validated plan model, the digest and the marker primitive, and supplies the set of change IDs a running plan owns; 003 also writes the completion record and brings `plan record` under the repository lock. 004 reads `metadata.json` for `list`; 005 reuses the legacy detection in `update`; 006 calls both commands from the skills.

# Design

## Context

See proposal.md for the four findings. The state they start from:

- `adaptive-repair-and-amendment` is implemented, with all gates passing, and is not archived.
  Its delta specifications are therefore not in `openspec/specs/` yet.
- `is_amended` in `execution/dispatch.py` answers from the current approval alone: the item is
  named in its `amendedItems`, one of the item's Propose attempts passed before, and none passed
  under the current digest. Nothing about an amendment is stored on the item.
- `status --json` holds `persisted` as `null` for a plan without state. `sinsekvo-apply` reads
  that `null` as "never approved" and approves such a plan without a question, while a state
  without an approval means "approval withdrawn" and needs the developer's confirmation.
- `run start` names the commit of Sinsekvo's own files only when nothing else is uncommitted.
  The first start refuses any uncommitted change outside the plan's directory with
  `worktree.dirty` before that decision is made.
- The agent commits with two fixed commands, `git add -A` and `git commit -m "<message>"`. The
  bundle rules allow no other writing Git command.

Three statements of the earlier change's design are superseded here and are not edited there:
its rule for `amended` (decision 8), the amendment steps that include `plan record` without a
requirement (decision 9), and the premise that `run start` runs before any item work exists
(decision 10).

## Goals / Non-Goals

**Goals:**

- `amended` holds for exactly as long as the item's change has not been brought in line.
- Every scenario of the four requirements is true of the implementation.
- The apply skill says what the developer will see in the history after an amendment.

**Non-Goals:**

- A separate commit for an amended plan or a changed configuration while an item's work is
  uncommitted.
- A new member of `state.json`, a new schema version, a new command or option.
- Any change of what `amendedItems` holds: an approval still names every started, unfinished
  item whose definition it changed, at whatever stage.
- Corrections of the earlier change's own design and task texts.

## Decisions

### 1. `amended` is derived from the approvals after the item's last passed Propose

An item is amended when it has a passed Propose attempt and at least one approval recorded after
the approval of its last passed Propose names it in `amendedItems`.

"After" is a position in `state.approvals`: behind the last entry whose digest equals the
`approvalDigest` of that attempt. A digest covers every item's definition, so two approvals with
the same digest describe the same item, and the last of them is the right anchor. If no entry has
that digest, every approval counts; the answer is then `true` as soon as one names the item,
which errs toward telling the worker to check.

```
approvals:   r1 ---- r2 (names 033) ---- r3 (names nothing)
Propose:     passed under r1                                   passed under r3
amended:     false   true                true                  false
                                         ^ today: false
```

This keeps both properties the earlier design wanted: nothing new is stored, and a passed
Propose ends the state by itself. An item amended before its first Propose passed has no passed
Propose and is never amended in this sense; its first Propose writes the change from the current
prompt anyway.

Alternatives considered:

- Keep the rule of the current approval. Rejected: an unrelated approval silently ends an
  instruction to a worker, and the requirement already says "until a Propose attempt passes".
- Store a flag on the item, set by the approval and cleared by a passed Propose. Rejected: a new
  member of `state.json` needs schema version 3 one change after version 2, for a fact the
  recorded approvals and attempts already determine.
- Compare the time of an approval with the time the attempt finished. Rejected: timestamps have a
  resolution of one second, and an approval can follow a passed stage within it.

### 2. `status` keeps `persisted` as `null`; the scenario is corrected

The behavior stays. The scenario for a plan without state now says what happens: `persisted` is
`null` and neither form reports an approval or a repair.

Alternatives considered:

- An object with empty `approvals` and `used` 0 for a plan without state. Rejected: the apply
  skill tells a never-approved plan from a withdrawn approval by `persisted` being `null`, and an
  object there would make it ask for a confirmation the invocation already gave, or the reverse.
- `approvals` and `adaptiveRepairs` beside `persisted`, at the top level. Rejected: both are
  recorded state, which is what `persisted` is for, and the skills already name them there.

### 3. The commit of `run start` keeps its condition; its scope is stated honestly

`run start` names a commit only when every uncommitted file is Sinsekvo's own. Where that holds:

| At `run start` | Uncommitted | `commit` |
| --- | --- | --- |
| First start, plan directory never committed | the plan's directory | `Plan <plan-id> revision <n>` |
| Paused between two items, plan or configuration changed | own files | named |
| Every item completed, before the final verification | own files | named |
| Item blocked at Apply or Verify, then amended | plan and item work | `null` |
| Item blocked on its attempt limit, limit raised | configuration and item work | `null` |
| First start with a changed configuration | refused with `worktree.dirty` | none |

The last three rows are the existing behavior and stay. In the two blocked cases the files are
committed with the item, by the `git add -A` of its commit. For an amendment that is a coherent
commit: the item as amended, with the prompt that widened it.

The work is the three missing scenarios with their tests, and the apply skill's text: it names an
amended plan as the example of this commit, which is the case where it does not occur. The skill
will describe the first start and a pause between items, and have the agent say, when `commit` is
`null` although own files are uncommitted, that they go into the item's commit.

This decision assumes that a separate commit is not wanted in the blocked cases. The developer
was asked and gave no other instruction; the alternatives below are what the other answer costs.

Alternatives considered:

- A third commit command that stages only the plan's directory and the configuration. Rejected:
  the skills hold exactly two writing Git commands in a fixed form, hosts match permission rules
  against them, and a path list in a command is what those rules were written to exclude.
- Commit at the moment of the amendment, before `run start`. Rejected: the worktree holds the
  same item work then, and the command line names a commit only when it knows whether the plan is
  committed, which `run start` decides.

### 4. An amendment is recorded like any other revision

The amendment steps become: edit, `plan validate`, `plan record --activity proposal`,
`plan approve --note`, `run start`. `plan record` is a one-shot command under a `command` lock
and the run is ended before an amendment, so no lock conflicts. `metadata.json` is outside the
approval digest and inside the plan's directory, so it changes neither the digest that was
validated nor the decision of decision 3.

The allow-lists of the real session (`tests/smoke/phases.py`) stay as they are: its phases
perform no amendment, and a rule for a step that never runs would only widen them.

Alternative considered: leave `metadata.json` as it is and strike the step from the earlier
design. Rejected: `proposalRevisions` is the durable list of a plan's revisions, and a list that
omits exactly the revisions an agent wrote is the wrong one to leave incomplete.

### 5. `sinsekvo-apply` becomes version 4

Its bytes change (decisions 3 and 4), and version 3 has a recorded digest. The version is raised
in `index.json` and the frontmatter, and the digest of version 4 is added. No other asset changes.

### 6. Order with the earlier change

This change is applied on a worktree that holds the earlier change and is archived after it. Its
deltas use `MODIFIED` for requirements that the earlier change adds, with their full text, so
that the archive of this change replaces them in the base specifications.

## Risks / Trade-offs

- [This change is archived before the earlier one] → Its `MODIFIED` requirements have no target
  in the base specifications and the archive fails. The order is stated in the proposal and in
  the workflow follow-up of tasks.md.
- [A conservative `true`] → An item whose definition was amended and then restored is reported
  as amended although its change already matches. The propose worker then finds nothing to add
  and reports `passed`, which the worker template already describes.
- [The first commit of every plan is new to developers] → A plan applied without committing its
  directory now starts with `Plan <plan-id> revision 1`. That exists since the earlier change;
  this change tests and documents it. It is one more commit, with the plan's own documents only.
- [An item's commit holds a configuration change] → After a raised limit the item's commit holds
  `sinsekvo/config.yaml`. The skill says so when the run starts; the developer who wants it
  apart commits it before invoking apply, and `run start` then finds a clean worktree.
- [No real session has performed an amendment] → Its steps are shown only by the simulated agent,
  here as in the earlier change: the apply phase of the real session allows neither the edit of
  `plan.md` nor `sinsekvo plan record`. A phase that amends a plan is its own piece of work and
  is not part of this change.

## Migration Plan

None for users: no persisted format changes, and a state written before this change gives the
same or a more accurate `amended`. Installations get version 4 of the apply skill through
`sinsekvo update`; a run started before it asks for `--acknowledge-provenance`, as after every
changed skill.

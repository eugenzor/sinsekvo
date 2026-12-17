# Design

## Context

See `proposal.md` for the motivation. The five reported problems map to these places in the code
as it is today:

| Problem | Cause |
| --- | --- |
| A failed verification has no repair attempt | `used_budget` in `execution/policy.py` counts every attempt of a stage under the approval. `_apply_failure_rule` in `execution/transitions.py` repairs only if `verify` and `apply` both have budget. |
| The blocker names the wrong stage | `_exhausted` builds the text from the stage that just closed. |
| A re-approved plan verifies unrepaired work | `_resume_blocked` in `execution/session.py` only clears the blocker; a blocked item keeps its stage. |
| A failure outside the item blocks the plan | Scope exists only in the instructions, and they answer every out-of-scope remedy with `blocked`. A corrective item cannot help: it must come after the started item, which cannot complete while the check fails. |
| A commit with an attribution trailer | The rule is attached to the commits the command line announces. The apply skill forbids any other commit, so a commit the developer asked for had no rule. |

Constraints that shape the approach:

- The command line is deterministic and runs only read-only Git and OpenSpec commands. Workers do
  all work on source and on OpenSpec changes.
- `plan.md` is changed by the command line only through `write_marker`, one byte. Agents write the
  plan (the propose skill).
- `state.json`, evidence files and the configuration are strict, versioned documents. A plan in
  progress (scholar-radar is at item 035) must keep running after the upgrade.
- Repository text cannot widen a permission. Any wider scope must come from the developer.
- Specification v0.5 stops on every change outside the item. Adaptive repair departs from that,
  so it is recorded as a deviation.

## Goals / Non-Goals

**Goals:**

- A failed verification always has room for its repair, within a bound that the existing
  setting expresses.
- No verification runs on work that is known to be unfinished.
- A failure the item did not cause is repaired without the developer when the developer's
  configuration allows the files, and every such repair is bounded, checked and listed.
- A wider scope needs one yes from the developer and no hand edits.
- Existing plans, states and evidence files keep working.

**Non-Goals:**

- A `run retry` or `plan amend` command.
- Telling flaky from broken by running a test against an earlier commit. No agent writes Git, and
  a checkout or a second worktree is a Git write.
- Adaptive repair in the final stage. A failed final verification still needs a corrective item.
- Enforcing an item's scope in the command line. It still cannot tell which changed file belongs
  to an item; it checks what is reported.
- A configuration switch for attribution lines.

## Decisions

### 1. Apply attempts are counted per round

Each item records `applyRoundStart`, the number of the first Apply attempt of its current round.
The Apply budget counts the attempts under the current approval whose number is at least that
value and whose result is not `interrupted`. One helper, `enter_apply`, sets the stage to
`apply`, clears the verification and sets `applyRoundStart` to the next Apply attempt number.
The four ways into `apply` all call it: a passed Propose, a failed verification, a Verify start
with open tasks (decision 3) and the resume of decision 2.

The Verify budget is unchanged and counts across rounds, so it bounds the number of rounds. With
the default limit of 2 an item has at most 4 Apply and 2 Verify attempts per approval.

Alternatives considered:

- A separate `max_repair_rounds` key. Rejected: the Verify budget already is that number, and a
  second key would have to be explained against the first.
- Deriving the round from the order of the attempts ("Apply attempts after the last Verify
  attempt"). Rejected: a return for open tasks opens no Verify attempt, so the round would not
  restart and the item would dead-end the same way.
- Not counting a failed Apply attempt that made progress. Rejected for now: it needs its own
  bound, and the per-round count already removes the reported dead end.

### 2. Resuming after a failed verification goes to Apply

`_resume_blocked` clears the blocker as today. If the item's stage is `verify` and its last
Verify attempt has the result `failed` with the reason `stage.failed` (the verifier's verdict,
not a gate code), it then calls `enter_apply`. `_failed_verification` in `dispatch.py` already
finds that evidence for an item at `apply`. The return is part of the one `run.started`
transition, whose data and output gain `returnedToApply`.

`is_resumable` no longer asks for Apply budget on a Verify block: a new round always has it.

A `blocked` verdict and a failed gate still resume at `verify`. The developer resolved something
outside the item there, and decision 3 covers the case that tasks were added.

Alternative: move the item to `apply` when it is blocked. Rejected: "a blocked target keeps its
stage" is specified and shown by `status`, and what the developer did while it was blocked is
known only at the resume.

### 3. Verify does not start on open tasks

The entry gate of Verify reads the task progress with the adapter's existing read-only query.
With a remaining task, a new `return_to_apply` in `execution/bookkeeping.py` (the counterpart of
`return_to_verify`) calls `enter_apply`, records the new event type `stage.returned` and the
command exits with code 3 and the new code `verify.tasks_open`. No attempt is opened. The apply
skill already goes back to the start of its cycle after exit code 3, as it does for
`verification.stale`.

This costs one more `openspec instructions apply` call per Verify start. It saved a 35-minute
check run in the reported case.

### 4. The exhausted budget is named with its counts

`_exhausted` receives the stage whose budget ran out and writes
`` `<stage>` used <n> of <m> attempts under the current approval; last: [<code>] <message> ``.
The `run.blocked` refusal lists every stuck target and builds its remediation from the blocker
codes: plan revision or raised limit for `attempts.exhausted`, plan revision alone for the codes
in `NEEDS_DECISION`. `status` builds its next action the same way.

Raising `execution.max_attempts_per_stage` already unblocks an item, because every budget is
measured against the current configuration. This change only says so, in the refusal and in the
README.

### 5. The repair policy is a list of path patterns in the configuration

```yaml
execution:
  adaptive_repair:
    paths: ["tests/**", "test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"]
    max_per_plan: 5
```

A new module `execution/repair_policy.py` holds everything about the policy: the matcher, the
protected roots, the count and the admission check. `transitions.py`, `session.py`,
`dispatch.py` and `reporting/status.py` call it and hold no rule of their own.

- **Patterns, not a keyword such as `tests`.** Sinsekvo does not know a project's layout. The
  defaults follow common conventions, and a project with another layout writes its own list.
- **The matcher** splits pattern and path at `/` and compares segment by segment: `**` matches
  any number of segments, `*` any characters inside one segment. It needs no regular expression.
- **Protected roots.** A path under `sinsekvo/` or under the OpenSpec root is never repairable,
  whatever the patterns say. A repair must not touch a plan, a specification or another change.
- **The count** is the number of Apply attempts in the state with a non-empty `adaptiveRepair`.
  Counting attempts, not files, keeps a repair that needs a test and its fixture at one.
- **On by default** was the developer's decision. A configuration without the keys resolves to
  the defaults, so existing projects get the feature with the upgrade.

The authority is the configuration because it is the developer's file and its digest is part of
the provenance: a widened pattern is acknowledged at the next `run start`. Repository text still
grants nothing.

### 6. An adaptive repair goes through the existing repair loop

```
failing check or finding
   |
   +-- caused by the item -----------------> origin "item"    --> repair loop, as today
   |
   +-- not caused by the item
         |
         +-- file matches the patterns ----> origin "outside" --> same loop, recorded as a repair
         |
         +-- file outside the patterns ----> blocked: repair.outside_policy --> amendment (decision 8)
         |
         +-- limit used up ----------------> blocked: repair.limit_reached
```

There is no second kind of attempt. The verifier marks a finding with `origin` `outside` and the
file to repair. On a failed Verify the command line admits the named files against the policy and
either returns the item to `apply` or blocks it. The apply worker repairs within the paths that
`run context` reports, adds a task to its own change and reports the files. The orchestrating
agent writes them into the implementation evidence, and the closing transition admits them again
and records them in the attempt and the event.

The apply worker may also repair on its own when a configured check fails during Apply on
something its change did not cause. That saves a verification that could only fail. The next
verification reviews every recorded repair, so the classification is still made independently.

The command line checks reported files, not the worktree. It cannot tell which changed file
belongs to the item. The orchestrating agent compares `git status` with the report, as it does
today for "the changed files belong to the item"; the command line is the second gate.

A repair blocker is in `NEEDS_DECISION` with one addition: `run start` admits the named files
again against the current configuration and resumes the item when they now pass, so widening the
patterns or the limit works without a plan revision.

### 7. Evidence schema version 2, state schema version 2

Both documents keep one set of models. The new members have defaults, and the loaders accept
version 1 and 2.

| Document | Version 2 adds | Reading version 1 |
| --- | --- | --- |
| Evidence | `origin` on a finding; `adaptiveRepairs` on implementation evidence (required in version 2) | Accepted everywhere, also when reconciliation and recovery read stored files. A version 1 file with a version 2 member is refused. |
| State | `applyRoundStart` on an item; `adaptiveRepair` on an attempt; `note` and `amendedItems` on an approval | Read with the initial values. Read-only commands do not rewrite. The next persisted transition writes version 2. |

`EVIDENCE_SCHEMA_VERSION` becomes 2 and names the version the skills write. The refusal of
version 2 members in a version 1 document is a check on the parsed JSON before the model runs,
so that "unknown member" stays true for each version.

The state version is raised, although optional members would load without it, because an older
release must refuse the file with `state.unsupported_schema_version` and not with an unknown
member. `reconcile/rebuild.py` writes version 2.

The event schema version stays 1. `stage.returned` is a new value of `type`, and the two new data
members ride in the free `data` object.

### 8. An amendment is an approved revision that returns the item to Propose

`definitionDigest` exists today and is set at completion. It is now also set when the first
attempt of an item starts. `_approved_again` compares it with the plan for every started,
unfinished item:

- no recorded digest (a state from before this change): record the current one, nothing else;
- equal: nothing;
- different: record the new one and name the item in `amendedItems`. If the item is at `apply`,
  `verify` or `archive`: stage `propose`, status `running`, no blocker, no verification, an open
  attempt closed as `interrupted`.

`run context` reports `amended` as true while the item is named in the current approval's
`amendedItems` and has no passed Propose attempt under that approval. Nothing new is stored for
it.

The Propose stage needs no change in the engine: the plan owns the change, so no collision is
reported, the intent records that the change exists, and the gate (artifacts ready, strict
validation) is the right one. A passed Propose calls `enter_apply`, and the new tasks are open.

Alternatives considered:

- A `plan amend` command that edits the prompt. Rejected: the command line changes `plan.md`
  only through `write_marker`.
- Letting the orchestrating agent edit the OpenSpec change. Rejected: changes belong to the
  workers, and proposal, design, specifications and tasks have to stay coherent.
- A separate `update` stage. Rejected: Propose already continues an existing change.

`openspec-update-change` becomes an optional skill in `openspec/workflows.py`, beside
`openspec-sync-specs`. The propose template names it for an existing change and falls back to
`openspec-propose`. Whether OpenSpec 2.2.0 ships the skill does not matter for that reason.

### 9. The apply skill proposes the amendment, the developer approves the text

The skill gains one permitted write: the prompt of one unfinished item and the `Revision` entry
of `plan.md`, after the developer approved the exact text. The steps are fixed: end the run,
show the item, the text and the reason, wait for a yes, append the text at the end of the prompt,
raise the revision, `plan validate`, `plan record --activity proposal`,
`plan approve --digest <d> --note "<reason>"`, `run start`.

One confirmation covers the edit and the approval, because the developer approved the exact
bytes that change. This is the existing approval rule ("ask for explicit confirmation before
approving changed content") with the content shown before it is written.

An amendment only adds text to a prompt. A change of criteria, of another item or of the order is
a plan revision through the propose skill, whose "Revising an existing plan" section now allows
a started item's definition to change on the developer's request.

### 10. `run start` announces the commit of Sinsekvo's own files

`execution/worktree.py` gets a second status query without the exclusion of the plan directory.
It is still `git status`. `execution/commits.py` decides from the entries:

- the plan is not committed, or nothing is uncommitted: `null`;
- every path is `sinsekvo/config.yaml`, `sinsekvo/.installation.json`, under the plan directory,
  or a path the manifest records: a message;
- anything else is uncommitted: `null`.

The message is `Plan <plan-id> revision <n>` when all paths lie under the plan directory, else
`Update Sinsekvo configuration`. The command line cannot name old and new values, because it
never reads the history.

`run start` is the place because it knows whether the plan is committed, it runs after every
configuration change and every amendment, and it runs before any item work exists that
`git add -A` would sweep in. The dirty-worktree rule of the first start is unchanged and runs
first.

The attribution rule becomes a section of its own in the five skills a developer's session
follows. `tests/fixtures/bundle_rules.py` gets a rule for that section, and `commit_problems`
is adjusted: a skill other than apply and archive still names no Git command that writes and
has the agent make no commit of its own, but it may state the rule for a commit the developer
asks for.

### 11. Versions of the bundled assets

All six skills and the apply and propose worker templates change, so each gets its next version
in `resources/index.json` and its frontmatter, and its new digest in
`tests/fixtures/released_assets.json`. The evidence examples in the skills move to
`schemaVersion` 2. The command wrappers and the other three templates are unchanged.

## Risks / Trade-offs

- [A repair hides a regression: a worker "repairs" a test that fails because the item broke
  behavior] → The verifier classifies independently, a failure with an unclear cause counts as
  the item's, every recorded repair is reviewed for weakened assertions in the next
  verification, the templates forbid weakening, the count is limited per plan, and the report
  lists every repair.
- [The default patterns miss a project's layout, for example `*_test.go` or `test_*.py` beside
  the source] → Such a failure takes the amendment path, which works without hand edits. The
  README shows how to set the patterns.
- [A default pattern matches a file that is not a test, for example `notes.spec.md`] → The
  protected roots cover plans and specifications, the verifier reviews the change, and the
  project can narrow the list.
- [The agent approves its own amendment] → Same trust as the existing approval rule: the skill
  requires the developer's explicit yes to the exact text. The amendment is recorded with its
  note, shown by `status`, listed in the report and visible as its own commit.
- [More attempts per item] → Bounded by `max * (max + 1)` Apply attempts and `max` Verify
  attempts per approval.
- [Upgrade in the middle of a plan] → The configuration digest and the skill versions change, so
  `run start` asks once for `--acknowledge-provenance`; an open attempt is closed as
  `interrupted`, as today. The first write makes the state version 2, which the earlier release
  cannot read.
- [A rebuilt state loses the recorded repairs of completed items, because their attempts are not
  rebuilt] → The plan's count restarts from the repairs of unfinished items. The events and the
  evidence files still hold every repair. Accepted for a rare recovery path.
- [The repair is still a judgment of agents] → The command line checks paths, the limit and the
  record. It does not prove that a failure was not caused by the item.

## Migration Plan

1. Upgrade the package and run `sinsekvo update` in each project to install the new skill and
   worker versions.
2. Invoke apply. For a plan with an earlier run, `run start` reports `provenance.changed`;
   confirm it. The state is written as version 2 by that start.
3. A project that does not want adaptive repair sets `execution.adaptive_repair.paths: []`.
4. Rollback: reinstall the earlier release before the first `run start` under the new one.
   Afterwards the state is version 2 and the earlier release refuses it.

## Open Questions

- `docs/smoke/` holds the record of a real agent session with the earlier skill versions. A new
  record needs a real session, which consumes model usage and is the owner's step. The
  simulated-agent scenarios of this change cover the new paths until then.

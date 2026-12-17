# End-to-end session with a real agent

The deterministic test suite proves the command line with a simulated agent. This directory holds
the other half: a real Claude Code session that drives one small initiative through the five
Sinsekvo workflows in a disposable repository with the real OpenSpec, and the sanitized record of
that session. Results of a simulated agent are never stored here.

- `README.md` (this file): the procedure, the permissions and what is checked.
- `defects.md`: the defects the sessions exposed, with cause, fix and regression test. `record`
  copies it into the summary (`--defects docs/smoke/defects.md`).
- `<date>-claude-code/`: the record of one session. Start with its `summary.md`.

## Prerequisites

- `claude` (Claude Code), signed in: `claude auth status` reports `"loggedIn": true`.
- `openspec`, a release listed in `TESTED_RELEASES` of `src/sinsekvo/openspec/compat.py`.
- `uv` and `git`.
- A work directory **outside this repository**. The harness refuses a directory inside it, and
  nothing of the session ever runs in this repository's worktree.

The session consumes model usage: one orchestrating session per phase and sixteen delegated
stages, about one to two hours in all. Each phase has a spending limit.

## Running it

```bash
uv run python -m tests.smoke run --workdir <dir>
uv run python -m tests.smoke run --workdir <dir> --from <step> --to <step>
uv run python -m tests.smoke record --workdir <dir> --out docs/smoke/<date>-claude-code --defects <file>
```

`run` performs the steps below in order and stops at the first failed check. `--from` continues
an existing work directory at a later step, and `--to` stops after a step; the steps are `setup`,
`explore`, `propose`, `apply-interrupted`, `status-interrupted`, `apply`, `status-completed`,
`archive` and `final`. `--model` names the model of the orchestrating session (default `fable`);
the stages run on the models of `sinsekvo/config.yaml` regardless. `record` writes the sanitized
record of a finished session; `--defects` names a Markdown file that lists the defects the
session exposed, which becomes a section of `summary.md`.

If Claude Code cannot run here (not installed, not signed in, a usage limit, nested sessions
refused), the harness stops before any phase and names what is missing. That is a blocker to
report, not something to replace with a simulated agent.

## What the harness does

1. **`setup`.** Checks the prerequisites. Builds the wheel and the sdist of this checkout into
   `<dir>/dist`, creates the environment `<dir>/env` and installs the wheel and pytest into it;
   every session finds that environment first on its search path, so the `sinsekvo` it runs and
   the skills it installs are the wheel's. Creates the Git repository `<dir>/repo` with a tiny
   application (`shelf`, an in-memory library of books, with six pytest tests), runs
   `openspec init --tools claude --scope project`, `sinsekvo init`, sets
   `verification.item_checks` and `final_checks` to `python -m pytest -q`, runs `sinsekvo update`
   and `sinsekvo doctor`, and makes the first commit. The committer's name and address are
   written into the repository's own Git configuration, because the sessions commit with a plain
   `git commit`; nothing outside the repository is configured. The harness remembers this setup
   commit: every later commit is one a session made.
2. **`explore`.** `/sinsekvo:explore lending <the initiative>`: members borrow and return books,
   loans have due dates with overdue detection, a plain-text report lists the loans; to be
   planned as exactly three items.
3. **`propose`.** `/sinsekvo:propose lending`.
4. **`apply-interrupted`.** `/sinsekvo:apply lending`, in the background. The harness reads
   `state.json` once per second. When item 001 is recorded as completed and item 002 has an open
   attempt of its `apply` stage, it waits until the worktree shows that the stage's worker has
   begun to change files, lets it go on for a few seconds, and sends `SIGKILL` to the session's
   process group: the host and every process it started die without a chance to release the lock,
   and the change is left partly implemented. By then the session has committed item 001; the
   partial work of item 002 is uncommitted.
5. **`status-interrupted`.** `sinsekvo status lending`, then `/sinsekvo:status lending`.
6. **`apply`.** `/sinsekvo:apply lending` again, in a new session, to completion. It commits
   items 002 and 003 as they complete and the final result after the accepted final verification.
7. **`status-completed`.** As step 5, on the completed plan.
8. **`archive`.** `/sinsekvo:archive lending`, which also commits the move of the plan directory.
9. **`final`.** The checks that span the whole session.

While the two apply sessions run, the harness records every change of the directories under
`openspec/changes/` with its time, which is what the ownership checks read.

After `apply-interrupted`, `apply` and `archive`, the harness reads the history since the setup
commit (`git log`) and the worktree (`git status`), and compares the commits with the messages
the command line announces: `<title> (<change-id>)` for each completed item, built from the
plan's items by the functions the command line answers with, then `Final report (lending)` and
`Archive plan lending`. A commit passes only with exactly that one line as its whole message.

## Permissions

Every session is started as

```text
claude -p "<prompt>" --output-format stream-json --verbose --model <model>
  --permission-mode dontAsk --setting-sources project,local
  --allowedTools <the phase's allow-list> --max-budget-usd <limit>
```

- `dontAsk` denies whatever no rule allows, without a prompt; the session's result lists every
  denied action, and the record repeats that list.
- `--setting-sources project,local` leaves the user's own settings out. Without it, allow rules of
  the user's configuration are added to the list on the command line, and the session would run
  with more than the list states. The disposable repository has no settings file, so the
  allow-list below is the whole of what a session may do beyond reading the repository and running
  the host's built-in read-only commands. Because user-scope skills are left out too, OpenSpec's
  skills are installed in the repository (`--scope project`).
- The harness writes no settings file anywhere, uses no mode that bypasses permission checks, and
  compares the settings files of this repository and of the home directory before and after.
- A rule with a prefix (`Bash(sinsekvo run start:*)`) never matches a command that contains a
  shell variable. The owner lookup of the apply skill is therefore allowed as the whole command.
- Only the two apply phases and the archive phase may write to Git, and only with the two
  commands of their skills: `Bash(git add:*)` and `Bash(git commit:*)`. No phase may push, reset,
  check out or rewrite anything. The archive phase is also allowed the two Git commands its
  skill reads with, `git status` and `git log`.

| Phase | Allow-list |
| --- | --- |
| `explore` | `Edit(sinsekvo/plans/lending/**)`, `Bash(sinsekvo list:*)`, `Bash(sinsekvo plan record:*)`, `Bash(openspec list:*)`, `Bash(git status:*)`, `Bash(git diff:*)`, `Bash(git log:*)`, `Bash(git show:*)`, `Bash(git ls-files:*)` |
| `propose` | `Edit(sinsekvo/plans/lending/**)`, `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)`, `Bash(sinsekvo plan validate:*)`, `Bash(sinsekvo plan record:*)`, `Bash(openspec list:*)`, `Bash(git status:*)`, `Bash(git diff:*)`, `Bash(git log:*)`, `Bash(git show:*)`, `Bash(git ls-files:*)` |
| `apply-interrupted` | `Bash(sinsekvo doctor:*)`, `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)`, `Bash(sinsekvo plan validate:*)`, `Bash(sinsekvo plan approve:*)`, `Bash(sinsekvo run start:*)`, `Bash(sinsekvo run next:*)`, `Bash(sinsekvo run context:*)`, `Bash(sinsekvo run transition:*)`, `Bash(sinsekvo run heartbeat:*)`, `Bash(sinsekvo run pause:*)`, `Bash(sinsekvo run release:*)`, `Bash(ps -o pid=,comm= -p "$PPID")`, `Edit(sinsekvo/.runtime/lending/evidence/**)`, `Edit(sinsekvo/plans/lending/report.md)`, `Skill(openspec-explore)`, `Skill(openspec-propose)`, `Skill(openspec-apply-change)`, `Skill(openspec-archive-change)`, `Skill(openspec-sync-specs)`, `Bash(openspec:*)`, `Bash(python -m pytest:*)`, `Bash(pytest:*)`, `Bash(mkdir:*)`, `Edit(shelf/**)`, `Edit(tests/**)`, `Edit(README.md)`, `Edit(openspec/changes/**)`, `Edit(openspec/specs/**)`, `Bash(mv *openspec/changes/*)`, `Bash(git status:*)`, `Bash(git diff:*)`, `Bash(git log:*)`, `Bash(git show:*)`, `Bash(git ls-files:*)`, `Bash(git add:*)`, `Bash(git commit:*)` |
| `status-interrupted` | `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)` |
| `apply` | `Bash(sinsekvo doctor:*)`, `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)`, `Bash(sinsekvo plan validate:*)`, `Bash(sinsekvo plan approve:*)`, `Bash(sinsekvo run start:*)`, `Bash(sinsekvo run next:*)`, `Bash(sinsekvo run context:*)`, `Bash(sinsekvo run transition:*)`, `Bash(sinsekvo run heartbeat:*)`, `Bash(sinsekvo run pause:*)`, `Bash(sinsekvo run release:*)`, `Bash(ps -o pid=,comm= -p "$PPID")`, `Edit(sinsekvo/.runtime/lending/evidence/**)`, `Edit(sinsekvo/plans/lending/report.md)`, `Skill(openspec-explore)`, `Skill(openspec-propose)`, `Skill(openspec-apply-change)`, `Skill(openspec-archive-change)`, `Skill(openspec-sync-specs)`, `Bash(openspec:*)`, `Bash(python -m pytest:*)`, `Bash(pytest:*)`, `Bash(mkdir:*)`, `Edit(shelf/**)`, `Edit(tests/**)`, `Edit(README.md)`, `Edit(openspec/changes/**)`, `Edit(openspec/specs/**)`, `Bash(mv *openspec/changes/*)`, `Bash(git status:*)`, `Bash(git diff:*)`, `Bash(git log:*)`, `Bash(git show:*)`, `Bash(git ls-files:*)`, `Bash(git add:*)`, `Bash(git commit:*)` |
| `status-completed` | `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)` |
| `archive` | `Bash(sinsekvo list:*)`, `Bash(sinsekvo status:*)`, `Bash(sinsekvo archive:*)`, `Bash(git status:*)`, `Bash(git log:*)`, `Bash(git add:*)`, `Bash(git commit:*)` |

## What is checked

| Step | Checks |
| --- | --- |
| `setup` | The `sinsekvo` on the search path is the wheel's; no verify skill other than `sinsekvo-verify` is installed. |
| `explore` | The session lists the six skills, the five `/sinsekvo:` commands and the five workers; the wrapper loaded `sinsekvo-explore`; the plan directory holds `exploration.md` and no plan; nothing else changed; OpenSpec has no change; `sinsekvo list` shows an exploration draft. |
| `propose` | `sinsekvo plan validate` reports a valid plan with three unchecked items, each with one `text` prompt and dependencies on earlier items only; no file outside the plan directory changed; OpenSpec has no change; the plan has no approval and no runtime state (AC-02). |
| `apply-interrupted` | The session was killed by the trigger, not ended by itself; the state shows item 001 completed and item 002 in `apply`; the worker of item 002 had begun to change files; the lock is still there. The history holds exactly one new commit, with the message announced for item 001 and no second line, and the worktree holds the uncommitted work of item 002. |
| `status-interrupted` | `sinsekvo status` reports `interrupted` with only item 001 completed; the session explained it; no file of the repository changed. |
| `apply` | The session asked nothing, passed no confirmation flag and did not approve again; the killed run is recorded as interrupted; item 001 got no new attempt; every item and the final verification completed. Items completed in document order, each change was archived before the next one appeared, and at no observed time were two changes active (AC-03). The second item's change has a delta for a capability of the first item, or names its base specification or a file it created (AC-04). Every attempt records the worker of its stage, `fable`/`high` for explore, propose and verify, `opus`/`medium` for apply and `sonnet`/`medium` for archive, and an observed model that matches or `unknown`; an attempt that records a usage names only workers whose delegations the stream shows, with exactly the tokens per model that their model calls streamed, and at least one attempt records one; the host's stream shows each worker on the matching model (AC-23). Every worker loaded the skill of its stage, every verification ran in `sinsekvo-verify` through the `sinsekvo-verify` skill, no other verify skill was loaded, and passed verification evidence precedes every archive (AC-36). Every delegation message carries the context of `run context` and never the run token. The orchestrating session wrote only evidence and `report.md`. No file contains the run token; the lock is released. The history holds four commits in order, one per item and `Final report (lending)`, each with exactly the announced one-line message and neither a `Co-Authored-By` trailer nor any other second line, and the worktree is clean. |
| `status-completed` | `sinsekvo status` reports `completed`; the session said the plan can be archived; nothing changed. |
| `archive` | `sinsekvo list` shows no plan; the plan is in `sinsekvo/archive/` with `plan.md` (three checked items), `proposal.md` and `report.md`; the OpenSpec archives are byte for byte what they were. The history holds a fifth commit, `Archive plan lending`, no message of the five has a second line, and the worktree is clean. |
| `final` | The settings files of this repository and of the home directory are unchanged; every session ran in `dontAsk`; no file of the repository contains a run token. |

## The record

`record` derives the record from what the session left; it never copies the raw stream, whose
first message lists the user's tools, connected services and memory paths.

- `summary.md`: host, OpenSpec and Sinsekvo versions, the date, each phase with its exact command,
  permission mode, allow-list, exit status, turns, cost and denied actions, every check with its
  result, the commits the sessions made (abbreviated hash and whole recorded message, oldest
  first), and the defects the session exposed with their fixes.
- `timeline-<phase>.md`: every tool call in order with its actor (the session, or the worker a
  stage was delegated to), the model the host's stream reports for it, and what it asked for.
  Tool output is not recorded.
- `provenance.json`: every run with the routing and the skill versions it recorded, and every
  attempt of the state: target, stage, attempt, worker, requested and observed model and effort,
  result. A stored record is checked against the routing its own runs recorded, so it stays
  valid when a bundled default changes later; only the most recent record must also show the
  present defaults and list its commits.
- `status-*.txt` and `status-*-explained.md`: the output of `sinsekvo status` and the session's
  explanation, for the interrupted and the completed plan.
- `plan/`: `exploration.md`, `proposal.md`, `plan.md` and `report.md` as the session wrote them.

The work directory and the home directory are replaced by `<workdir>` and `<home>`, the run token
by `<run-token>`, host session identifiers by `<session-id>`, and the user and host names by
`<user>` and `<host>`. `record` fails if any of them is left.

## Codex

Codex is not yet supported. The Codex adapter installs the skills and, with model mappings in
`codex.models`, the agent definitions, but no session has proven the workflows there: the `codex`
executable is not installed on the machine that ran the recorded session. The equivalent session
is run only when `codex` is installed and `codex.models` maps every stage; until it has passed,
only Claude Code is supported.

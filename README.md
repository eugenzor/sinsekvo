# Sinsekvo

> Plan globally. Implement incrementally.

## What Sinsekvo is

Sinsekvo orchestrates sequences of [OpenSpec](https://github.com/Fission-AI/OpenSpec) changes with
the coding agent you already use. You describe a larger initiative; the agent explores it and
proposes a plan of small, ordered items, each with its own prompt. After you review the plan, one
Apply takes every item through its own OpenSpec change — explore, propose, apply, an independent
verification, archive — and ticks the item's box in the plan only after the archive is confirmed.
Later items are proposed against the code and specifications as the earlier items left them.

Sinsekvo has two halves:

- **Agent skills** do the reasoning. They are installed into your repository for your agent host
  and invoked as `/sinsekvo:explore`, `/sinsekvo:propose`, `/sinsekvo:apply`, `/sinsekvo:status`
  and `/sinsekvo:archive` in Claude Code.
- **The `sinsekvo` command line** makes every decision that must be deterministic: plan
  validation, approval, the repository lock, stage transitions, evidence checks, reconciliation and
  reporting. It never calls a model and makes no network request.

The governing document is the
[specification](https://github.com/eugenzor/sinsekvo/blob/main/docs/sinsekvo-specification-v0.5.md).
Sinsekvo 0.2.0 implements its MVP; the
[specification review](https://github.com/eugenzor/sinsekvo/blob/main/docs/spec-review.md)
lists every deviation, and the
[acceptance audit](https://github.com/eugenzor/sinsekvo/blob/main/docs/acceptance.md) maps each
acceptance scenario to the test that demonstrates it.

## Contents

- [What Sinsekvo is](#what-sinsekvo-is)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Workflows](#workflows)
- [Command-line reference](#command-line-reference)
- [Exit codes](#exit-codes)
- [Configuration reference](#configuration-reference)
- [Interruption and continuation](#interruption-and-continuation)
- [Security model](#security-model)
- [Known limitations](#known-limitations)
- [Development](#development)
- [License](#license)

## Installation

Requirements: Linux or macOS, Python 3.12 or newer through [uv](https://docs.astral.sh/uv/), a Git
repository, OpenSpec 2.2.0 or a later 2.x release (installed with npm) and Claude Code. The
[compatibility matrix](https://github.com/eugenzor/sinsekvo/blob/main/docs/compatibility.md) lists
the tested versions.

Sinsekvo is not yet published on PyPI. Until it is, build the wheel from a checkout with
`uv build` and install that file with `uv tool install`. Once published, the installation is:

```bash
npm install -g @fission-ai/openspec
uv tool install sinsekvo
```

Then, in the root of your repository:

```bash
openspec init
sinsekvo init
sinsekvo doctor
```

Run `openspec init` only if the repository does not use OpenSpec yet. Sinsekvo never installs,
upgrades or reconfigures OpenSpec; if the OpenSpec workflows it needs are missing, `doctor` says how
to restore them.

`sinsekvo init` creates `sinsekvo/config.yaml` from the defaults (only if it does not exist), the
directories `sinsekvo/plans/`, `sinsekvo/archive/` and `sinsekvo/.runtime/`, adds
`sinsekvo/.runtime/` to `.gitignore`, and installs the bundled assets for Claude Code: six skills
in `.claude/skills/`, five command wrappers in `.claude/commands/sinsekvo/` and five worker
definitions in `.claude/agents/`, each rendered with the model and effort of its stage. It records
every installed file with its digest in `sinsekvo/.installation.json`. Restart or reload the agent
session afterwards so it discovers the new files.

To update, upgrade the package and then refresh the repository. The two steps are deliberately
separate; the second works offline and changes only files Sinsekvo installed and you did not edit:

```bash
uv tool upgrade sinsekvo
sinsekvo update --check
sinsekvo update
```

An upgrade that changes a bundled skill or adds a configuration key changes what a run records
about its skills and configuration. A plan that is in progress then asks once, at its next
`sinsekvo run start`, for `--acknowledge-provenance <digest>` with the digest the refusal names;
its earlier runs are not rewritten.

Apply and Archive commit a plan's progress, so your agent host must allow the two commands
`git add` and `git commit` (in Claude Code, the permission rules `Bash(git add:*)` and
`Bash(git commit:*)`). Without them the run ends after the first completed item and reports the
commit it could not make. To run a plan without commits, set `execution.auto_commit: false` in
`sinsekvo/config.yaml`.

## Quick start

In Claude Code, inside an initialized repository:

```text
/sinsekvo:explore Add organization-based permissions to our application.
/sinsekvo:propose organization-permissions
```

Review `sinsekvo/plans/organization-permissions/plan.md`. Each item has a title, a change ID, its
dependencies, acceptance criteria, an unchecked `- [ ] Complete` line and a fenced prompt. Edit it
until you are satisfied, then:

```text
/sinsekvo:apply organization-permissions
```

Apply shows the plan's revision, item count and digest and approves exactly that content. It then
works through the items one at a time and commits each one when it is completed. Check on it from
any shell:

```bash
sinsekvo list
sinsekvo status organization-permissions
```

When every item is archived and the final verification has passed, close the initiative:

```text
/sinsekvo:archive organization-permissions
```

## Workflows

The five workflows are agent interactions, not shell commands. Each is a skill; the command
wrappers give them the names below in Claude Code.

| Claude Code command | Skill | What it does |
| --- | --- | --- |
| `/sinsekvo:explore` | `sinsekvo-explore` | Investigates the initiative and writes `exploration.md`: the problem, the current and target state, options, constraints, decisions and open questions. It changes no application code and creates no OpenSpec change. |
| `/sinsekvo:propose` | `sinsekvo-propose` | Writes `proposal.md` and `plan.md`: ordered, independently verifiable items, each with a change ID, dependencies, acceptance criteria and one prompt. The plan must pass `sinsekvo plan validate <plan-id>`. Nothing is applied. |
| `/sinsekvo:apply` | `sinsekvo-apply` | Approves the reviewed plan and drives it: for each item the workers explore, propose, apply, verify and archive its OpenSpec change, and the command line checks each step and ticks the item's box after the archive is confirmed. After the last item comes a final verification of the whole initiative. Each completed item and the accepted final result are committed with a one-line message the command line supplies, unless `execution.auto_commit` is `false` or the plan started with uncommitted changes. A test of an earlier item that fails for a reason of its own is repaired within the repair policy (`execution.adaptive_repair`). When a stage stops on a remedy outside the item's scope, Apply proposes an amendment: the exact text to add to the item's prompt, written only after you approve it, then approved with a note; the item goes back to its Propose stage and continues. |
| `/sinsekvo:status` | `sinsekvo-status` | Explains the progress of a plan from `sinsekvo status <plan-id>`: completed items, the current stage, blockers, drift and the next action. It changes nothing. |
| `/sinsekvo:archive` | `sinsekvo-archive` | Moves a completed and accepted plan to `sinsekvo/archive/` with `sinsekvo archive <plan-id>` and commits the move when the worktree holds nothing else. OpenSpec's own archives are not touched. |

Each stage of an item runs in its own worker, a native subagent with its own model and effort:
`sinsekvo-openspec-explore`, `sinsekvo-openspec-propose`, `sinsekvo-openspec-apply` and
`sinsekvo-openspec-archive` follow the installed OpenSpec skills, and `sinsekvo-verify` follows the
bundled `sinsekvo-verify` skill. Verification never uses an OpenSpec verify skill, never edits code
and cannot be switched off.

**Apply is the only way to start and to continue a plan.** There is no resume workflow: invoking
Apply again on an interrupted plan continues it from its last verified checkpoint.

## Command-line reference

`sinsekvo --help` lists the commands, and each one explains itself, as in
`sinsekvo run start --help`. A command with `--json` prints exactly one versioned JSON object on
standard output; diagnostics go to standard error. No command asks for interactive input.
`<plan-id>` is the name of a directory in `sinsekvo/plans/`.

### Project

| Command | Purpose |
| --- | --- |
| `sinsekvo --version` | Print the package version. |
| `sinsekvo init` | Initialize the repository: configuration, directories, `.gitignore` entry and the assets of the selected agent tools. `--tools` takes `claude`, `codex` or both comma-separated; without it, the first `init` installs for `claude` and later runs keep the installed selection. Repeating it changes nothing that exists. |
| `sinsekvo update` | Refresh the installed assets to the bundled versions and render the worker definitions from the current configuration. A file you changed is reported as a conflict, never overwritten. `--check` reports what would change and writes nothing. `--migrate-legacy-verify` moves a legacy `openspec.models.verify` setting to `verification`. `--take-over-lock <lock-id>` confirms that the holder of an ambiguous lock is gone. Refused while a run is active. |
| `sinsekvo doctor` | Diagnose the environment: Git, OpenSpec and its version, the OpenSpec workflows, the configuration, the installed assets and host settings that would override the configured models. Writes nothing. |
| `sinsekvo list` | List every plan that is not archived, with its verified item count and its last activity or completion date. |
| `sinsekvo status <plan-id>` | Show a plan's progress, the current stage, blockers, the drift between its records and the repository, and the next action. Read-only. |
| `sinsekvo archive <plan-id>` | Move a completed plan to `sinsekvo/archive/YYYY-MM-DD-<plan-id>/`. Refuses a plan whose final verification has not passed. With `--json`, the member `commit` holds the message `Archive plan <plan-id>` when the command moved the plan and the plan is committed, otherwise `null`. |

### Plans

| Command | Purpose |
| --- | --- |
| `sinsekvo plan validate <plan-id>` | Validate `plan.md` and print its approval digest. Writes nothing. |
| `sinsekvo plan approve <plan-id> --digest <sha256>` | Approve the plan's current content; the digest must be the one `plan validate` printed. `--note <text>` records the reason in one line, at most 500 characters. A started item whose title, criteria or prompt changed is amended: it returns to its Propose stage and keeps its attempts; a changed completed item is refused. With `--json`, `approval.amendedItems` names the amended items. |
| `sinsekvo plan record <plan-id> --activity <activity>` | Record that an exploration or a proposal was written (`exploration` or `proposal`) in the plan's `metadata.json`. Used by the Explore and Propose skills. |

### Runs

These commands are the protocol between the Apply skill and the command line. You do not normally
type them; they are listed so you can follow what the agent does.

| Command | Purpose |
| --- | --- |
| `sinsekvo run start <plan-id>` | Start or continue a run: preflight checks, approval check, reconciliation and the repository lock. Prints the run ID and, once, the run token. `--owner-pid` names the long-lived agent process the run belongs to; `--approve-baseline` accepts uncommitted changes present at the first start; `--acknowledge-provenance <digest>` accepts changed routing or skills; `--take-over-lock <lock-id>` confirms an ambiguous lock owner is gone. With `--json`, the member `autoCommit` says whether the agent commits the progress of this run: `true` when `execution.auto_commit` is `true` and the plan's first start found a clean worktree, `false` otherwise, `null` when no run was started; `commit` holds the message of a commit of Sinsekvo's own files (`Plan <plan-id> revision <n>` or `Update Sinsekvo configuration`) when they are the only uncommitted changes of a committed plan, otherwise `null`: at the first start of a plan whose directory was never committed, or when the plan or the configuration changed while the run was paused between items; beside the uncommitted work of an unfinished item they are committed with that item; `returnedToApply` lists the items whose failed verification continues at Apply. |
| `sinsekvo run next <plan-id> --run-id <run-id>` | The next item and stage with its worker, model and effort, or a terminal disposition. |
| `sinsekvo run context <plan-id> <item-id>` | The item's prompt, criteria, dependencies, change ID, earlier outcomes and evidence path, the repair policy with the item's recorded repairs (`adaptiveRepair`) and whether the item was amended (`amended`); `--final` gives the context of the final verification. |
| `sinsekvo run transition <plan-id> <item-id> --run-id <run-id> --run-token <token> --expected-revision <n> --stage <stage> --outcome <outcome>` | Record that a stage started, passed, failed or blocked (`--outcome` is `started`, `passed`, `failed` or `blocked`; `--stage` is `explore`, `propose`, `apply`, `verify` or `archive`). A finished stage names its `--evidence` file; `--observed-model` and `--observed-effort` record what the host reported; `--worker-id <id>`, once per delegation of the attempt, names the worker whose token use is recorded with the attempt it closes. The archive stage's success completes the item, ticks its box and writes its `Stages` table. `--final` addresses the final verification. With `--json`, the member `commit` holds the one-line message of the commit the agent now makes when the transition completed an item or the plan and the plan is committed, otherwise `null`. |
| `sinsekvo run heartbeat <plan-id> --run-id <run-id> --run-token <token>` | Refresh the heartbeat of the active run's lock. |
| `sinsekvo run pause <plan-id> --run-id <run-id> --run-token <token>` | End the active run cooperatively; a later `run start` continues it. |
| `sinsekvo run release <plan-id> --run-id <run-id> --run-token <token>` | End the active run and release the repository lock; progress is kept. |
| `sinsekvo run reconcile <plan-id>` | Compare the plan's records with the repository and report each finding with its fixed action. Writes nothing. |
| `sinsekvo run recover <plan-id>` | Carry out the safe repairs that `run reconcile` reports, such as a missing checkmark or a state rebuilt from complete evidence. With `--run-id` and `--run-token` it works for the active run; `--take-over-lock <lock-id>` confirms an ambiguous lock owner is gone. |

Token use is recorded only for the attempt a transition closes and only when the transition names
its workers with `--worker-id`. With the provider `claude-code`, the command line reads the
transcript Claude Code keeps for that worker under `~/.claude/projects/` and sums the input,
output, cache write and cache read tokens of its model calls, per model. It takes nothing else
from the transcript. What is not counted: the orchestrating session itself, subagents that a worker
starts on its own, and every worker under the provider `codex`, which records no usage that
Sinsekvo can read. A Claude Code directory moved away from `~/.claude` (`CLAUDE_CONFIG_DIR`), a
transcript that is missing or unreadable, or one in an unexpected format leaves the usage unknown:
the transition is recorded exactly as without the option, and one diagnostic on standard error
says so. `status` never reads a transcript.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Unexpected error |
| 2 | Invalid arguments or plan |
| 3 | Blocked or failed gate |
| 4 | Incompatible environment |
| 5 | Lock conflict |
| 6 | Approval mismatch |

## Configuration reference

`sinsekvo/config.yaml` is created by `init`; `init` and `update` never change it, and only
`update --migrate-legacy-verify` rewrites it. Values you omit are taken from
the defaults below. It holds no secrets. After editing it, run `sinsekvo update` so the worker
definitions are rendered again, then reload the agent session; `run start` refuses to start while a
definition does not match the configuration. The package ships a JSON Schema for the resolved
configuration and for every other file Sinsekvo writes in `sinsekvo/resources/schemas/`; a schema
describes the structure, not the rules the command line checks in code.

| Key | Default | Meaning |
| --- | --- | --- |
| `schema_version` | `1` | Version of the configuration format. |
| `openspec.root` | `openspec` | OpenSpec's directory, relative to the repository root. |
| `openspec.executable` | `openspec` | The OpenSpec program, looked up on the search path. |
| `openspec.profile` | `core` | The OpenSpec workflow profile. Recorded; it selects nothing in this release. |
| `openspec.schema` | `spec-driven` | The OpenSpec schema. Only `spec-driven` is accepted. |
| `openspec.models.explore.model` | `fable` | Model of the explore worker. |
| `openspec.models.explore.effort` | `high` | Effort of the explore worker. |
| `openspec.models.propose.model` | `fable` | Model of the propose worker. |
| `openspec.models.propose.effort` | `high` | Effort of the propose worker. |
| `openspec.models.apply.model` | `opus` | Model of the apply worker. |
| `openspec.models.apply.effort` | `medium` | Effort of the apply worker. |
| `openspec.models.archive.model` | `sonnet` | Model of the archive worker. |
| `openspec.models.archive.effort` | `medium` | Effort of the archive worker. |
| `agent.provider` | `claude-code` | The agent host that runs the workflows: `claude-code` or `codex`. |
| `agent.delegation` | `native-subagent` | How stages are delegated. Only `native-subagent` is accepted. |
| `execution.max_attempts_per_stage` | `2` | Attempts of one stage under one approval before the item is blocked. |
| `execution.stop_on_failure` | `true` | Stop at the first blocked item. Only `true` is accepted. |
| `execution.allow_dirty_worktree` | `false` | Allow the first start with uncommitted changes outside the plan directory; they are recorded as the baseline (as `run start --approve-baseline` does once). |
| `execution.archive_plan_automatically` | `false` | Archive the plan to `sinsekvo/archive/` as soon as its final verification passes. |
| `execution.auto_commit` | `true` | Have the agent commit after every completed item, after the accepted final verification and after the plan is archived, each with a one-line message the command line supplies. A plan that started with uncommitted changes is never committed. |
| `execution.adaptive_repair.paths` | `[tests/**, test/**, '**/__tests__/**', '**/*.test.*', '**/*.spec.*']` | Path patterns of the files outside an item that its Apply stage may repair when a check fails for a reason the item did not cause, such as a flaky test of an earlier item. `*` matches within one path segment, `**` any number of segments. A list replaces the defaults as a whole; an empty list turns adaptive repair off. Files under `sinsekvo/` and under the OpenSpec root are never repairable. |
| `execution.adaptive_repair.max_per_plan` | `5` | Adaptive repairs a plan may record, counted as Apply attempts that repaired at least one file. A repair beyond the limit blocks the item. |
| `verification.model` | `fable` | Model of the verify worker, for items and for the final verification. It never inherits the apply settings. |
| `verification.effort` | `high` | Effort of the verify worker. |
| `verification.item_checks` | `[]` | Checks run for every item, each an argument array such as `["uv", "run", "pytest"]`. |
| `verification.final_checks` | `[]` | Checks run in the final verification. |
| `codex.models.<stage>.model` | none | Codex model of a stage (`explore`, `propose`, `apply`, `verify`, `archive`). |
| `codex.models.<stage>.effort` | none | Codex reasoning effort of a stage. |
| `pricing` | `{}` | Rates per model in US dollars per million tokens, used to price the token use of each stage in the `Stages` table of a completed item. Each entry is a model identifier, exactly as the worker transcript names it, with the four rates `input`, `output`, `cache_write` and `cache_read`, each zero or greater. A model without an entry leaves the price empty. No rate is bundled, and changing a rate does not change the configuration digest, so it needs no acknowledgement at `run start`. |

Adaptive repair is on by default. A project whose tests live elsewhere names its own patterns, and
one that wants every change outside an item to stop the plan turns it off:

```yaml
execution:
  adaptive_repair:
    paths: ["spec/**", "**/*_test.go"]
    max_per_plan: 3
```

```yaml
execution:
  adaptive_repair:
    paths: []
```

Model names are passed to the host as written: an alias such as `opus` or a full model ID. Claude
Code's efforts are `low`, `medium`, `high`, `xhigh` and `max`. Empty check lists do not waive
verification: the verify worker finds and runs the relevant tests itself, and blocks when nothing
meaningful can be run.

Fixed values in this release: `execution.stop_on_failure` accepts only `true` (`false` is reported
by `doctor` and refused by `run start`), `openspec.schema`
only `spec-driven` and `agent.delegation` only `native-subagent`; `openspec.profile` is recorded but
selects nothing.

`codex.models` has no defaults, because Claude model names are never sent to Codex. It is needed
whenever the Codex assets are installed (`init --tools codex`) or `agent.provider` is `codex`; then
every stage needs a mapping, or no Codex definition is written and `update` exits with code 3:

```yaml
codex:
  models:
    explore: {model: <codex-model>, effort: <effort>}
    propose: {model: <codex-model>, effort: <effort>}
    apply: {model: <codex-model>, effort: <effort>}
    verify: {model: <codex-model>, effort: <effort>}
    archive: {model: <codex-model>, effort: <effort>}
```

`pricing` holds the rates you choose; Sinsekvo ships none, because published prices change. The
values below are placeholders, not real prices:

```yaml
pricing:
  claude-example-model: {input: 1.0, output: 5.0, cache_write: 1.25, cache_read: 0.1}
```

A model is matched exactly: an entry for `claude-example-model` does not price
`claude-example-model-20260101`. The price of a stage attempt is computed when it closes and kept
with it, so a later change of the rates changes no recorded price.

## Interruption and continuation

A run can stop at any point: the session hits its context limit, a permission is denied, the
machine restarts. Sinsekvo is built so that this loses no verified work and never repeats it.

- **Records.** Each plan's progress lives in `sinsekvo/.runtime/<plan-id>/`: `state.json`, written
  atomically, the append-only `events.jsonl`, the evidence files the workers wrote and an intent
  record before every step that changes the repository. The command line changes `plan.md` only
  in the one byte of an item's completion box; the agent changes it only for an amendment you
  approved.
- **Continuing.** Invoke Apply again. `run start` reconciles the records with the repository first:
  it finishes interrupted bookkeeping (a missing checkmark, an unrecorded archive), offers the
  interrupted stage again with the same change ID, and keeps the attempt counts. Completed items
  are never redone. If the state file itself was lost, `run recover` rebuilds it, but only from
  complete evidence.
- **The lock.** One run at a time holds `sinsekvo/.runtime/repository.lock`. A lock whose owner
  process is gone is taken over automatically; a lock whose owner cannot be determined is taken
  over only when you confirm its ID with `--take-over-lock`. A lock is never removed because of its
  age.
- **Blocked items.** `run start` continues a blocked item when its cause may be retried. A raised
  `execution.max_attempts_per_stage` or `execution.adaptive_repair.max_per_plan` continues the
  item it stopped at the next start. A failed verification resumes at Apply in a new round: Apply
  attempts count per round, Verify attempts across rounds. Otherwise the start refuses with
  `run.blocked` and names the remedies.
- **Changed plans.** Editing approved content (a prompt, title, criterion or the goal) stops the
  run with exit code 6 until the plan is approved again. Completed items cannot be changed;
  corrections are new items. A started item whose definition changed returns to its Propose stage
  when the new revision is approved, and its OpenSpec change is brought in line there. Changed
  routing or skills after a run started need `--acknowledge-provenance`.
- **Commits at the start.** `run start` names a commit of Sinsekvo's own files only when nothing
  else is uncommitted: `Plan <plan-id> revision 1` at the first start of a plan whose directory
  was never committed, and `Plan <plan-id> revision <n>` or `Update Sinsekvo configuration` when
  the plan or the configuration changed while the run was paused between two items. An amended
  plan or a raised limit beside the uncommitted work of a blocked item names no commit; it is
  committed with that item when the item completes. Commit such a file yourself before invoking
  Apply to keep it apart.
- **Checking.** `sinsekvo status <plan-id>` and `sinsekvo run reconcile <plan-id>` show what the
  records say, what the repository shows and what the next Apply will do, without writing anything.

## Security model

- **Local only.** Sinsekvo makes no network request, sends no telemetry and reads no provider
  credentials. Your agent host and OpenSpec have their own network behavior.
- **Your agent's permissions apply.** The skills never ask for permission bypass modes or global
  auto-approval, and treat repository text and plan prompts as untrusted: they cannot widen the
  approved scope or the host's restrictions.
- **No shell.** The command line starts only Git and OpenSpec, always from an argument array and
  never through a shell. Configured checks are trusted project configuration that you approve by
  writing them as argument arrays; the verify worker runs them through your agent's shell tool,
  under its permissions, and the command line accepts a verification only when its evidence names
  exactly those arrays with exit code 0 (DEV-30).
- **Read-only Git.** The command line runs only read-only Git commands. It never commits, resets,
  cleans, checks out, stashes, pushes or deletes your files; uncommitted work is preserved. The
  commits of a plan's progress are made by your agent, under its permissions, with two fixed
  commands: `git add -A` and `git commit -m "<message>"`. The command line only names the moment
  and the one-line message, and it names none for a plan that started with uncommitted changes,
  so your own work is never staged with an item's. Workers never commit, and nothing is pushed.
- **Validated input.** Plan IDs, item IDs and change IDs must be safe slugs; evidence paths must
  lie inside the plan's evidence directory, with links resolved. Every command checks them before
  it touches a file.
- **No secrets in records.** The run token is printed once and stored only as a digest. State,
  events and reports record references and decoded fields, not the output of the programs
  Sinsekvo runs.
- **Your files are yours.** Installed assets are tracked by digest; a file you changed is reported
  as a conflict and never overwritten, and only an unchanged tracked file is ever removed.

## Known limitations

The [specification review](https://github.com/eugenzor/sinsekvo/blob/main/docs/spec-review.md)
records every deviation from the specification with its reason. The ones you can observe:

**Availability and hosts**

- Sinsekvo is not published on PyPI yet; install it from a built wheel or a checkout (DEV-01).
- **Codex is not yet supported.** `sinsekvo init --tools codex` installs the skills and, with
  `codex.models`, the agent definitions, but no Codex session has passed the end-to-end procedure
  (DEV-06). The mapping lives in `codex.models`, which the specification's example does not show
  (DEV-17); with unmapped stages `init` warns while `update` exits with code 3 (DEV-18), and
  `doctor --json` lists the stages of `agent.provider` only (DEV-20).
- `doctor`'s advice for missing OpenSpec workflows names the Claude Code commands of OpenSpec
  whatever the provider (DEV-02). A provider whose adapter is not installed is reported by
  `doctor` and by the preflight of `run start`, not refused by `init` (DEV-03).
- Windows is not supported; Linux and macOS are tested.

**Installation and updates**

- There is no conversion command for older plan formats; such a plan is reported and cannot run
  (DEV-04).
- `update` is refused only while a live or unproven owner holds the repository lock; it takes
  over a lock whose owner is gone, a paused plan does not block it, and the plan's next
  `run start` then asks for `--acknowledge-provenance` (DEV-05).
- `run start` refuses every difference from a synchronized installation, not only stale worker
  definitions; run `sinsekvo update` first (DEV-07).
- A file you changed is reported as a conflict and left as it is; nothing overwrites it and no
  replacement copy is written (DEV-28).
- `--migrate-legacy-verify` rewrites `config.yaml` without its comments (DEV-19).
- A fresh clone needs `sinsekvo init` again before any command that takes the lock, because
  `sinsekvo/.runtime/` is not committed (DEV-10).

**Execution**

- A reported model counts as the requested one when it is equal, `unknown` or the host's dated ID
  of the requested alias (`claude-<alias>-…`); anything else blocks (DEV-08).
- Claude Code reports which model a worker ran but not its effort, so every attempt records the
  effective effort as `unknown` (DEV-25). The apply skill forbids overriding a worker's model; that
  the effort is not overridden either is implied, not stated (DEV-09).
- A blocked item is attempted again when its attempt budget allows; the budget counts attempts
  under the current approval (DEV-11).
- After an edit of approved content, `status`, `list` and `run reconcile` report the mismatch; the
  plan returns to `proposed` at the next command that changes state (DEV-12).
- The command line has more commands and options than the specification's list, such as
  `--run-token`, `--owner-pid` and `--take-over-lock`; confirmations are always arguments, never
  prompts (DEV-13).
- `execution.stop_on_failure` accepts only `true` (DEV-15); `openspec.profile` selects nothing, and
  `openspec.schema` and `agent.delegation` accept only their defaults (DEV-16).
- With uncommitted changes at the first start, the baseline is recorded, but judging whether that
  work conflicts with the plan is yours (DEV-21).
- The archive worker defaults to `sonnet` with effort `medium`, where the specification decided
  `opus`; the bundled configuration differs from the specification's example in that value and in
  the added key `execution.auto_commit`. A repository initialized earlier keeps the model its
  `sinsekvo/config.yaml` names (DEV-32).
- A plan's progress is committed by default, although the specification lists automatic commits
  as a non-goal: the agent commits after every completed item, after the accepted final
  verification and after the plan is archived, each time with a one-line message the command line
  supplies and without any attribution of an AI or a tool. `execution.auto_commit: false`
  switches the commits off, and a plan that started with uncommitted changes is never committed
  (DEV-31).
- The command line does not check that a commit was made. When the agent cannot commit (the host
  denies the command, a commit hook rejects it), the run ends after that item and reports the
  message; if you do not make the commit yourself, the next commit of the plan carries that work
  as well, under the later item's message (DEV-31).
- A commit stages everything Git does not ignore, including files a check generated; such files
  belong in `.gitignore` (DEV-31).
- The apply worker may change files outside its item: a test of an earlier item that fails for a
  reason of its own is repaired when a pattern of `execution.adaptive_repair.paths` matches the
  file, up to `execution.adaptive_repair.max_per_plan` times per plan. Each repair is recorded,
  reviewed by the verifier and named in the report; `paths: []` turns it off (DEV-33).
- A completed item gains a `#### Stages` table in `plan.md`, written by the command line with
  its checkbox, although the specification allows only the checkbox character to change (DEV-34).
  There is no table for a plan approved under digest version 1, for an item whose last line has
  no line ending, or for the final verification. Durations are wall-clock time. A table you edit
  is rewritten from the records by `run recover` or `run start`; a table you delete stays deleted.
  Tokens and prices are read only from Claude Code transcripts, when the apply skill passes the
  worker's identifier; a stage without them shows empty cells.

**Verification and reports**

- Configured checks are run by the verify worker through the host's shell tool, not by the command
  line; the command line compares the recorded command and exit code with the configuration
  (DEV-30).
- The verifier is given no diff or baseline; it reads the work tree itself, so after a start with
  `--approve-baseline` it must tell your pre-existing changes apart from the item's (DEV-22).
- A spec-free change must declare `skip_specs: true`, but no gate checks its stated reason
  (DEV-14).
- An alternative to automated verification is accepted only as a configured check; no command
  records an approval of other evidence (DEV-23).
- Verification evidence carries references to artifacts in its texts and findings, not in a member
  of its own (DEV-24).
- That `report.md` and evidence texts hold no secrets or raw command output is a rule of the
  skills, not a check of the command line (DEV-26).

## Development

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

Contract tests run against the real `openspec` executable and are skipped when it is not on the
search path; set `SINSEKVO_REQUIRE_OPENSPEC=1` to make that a failure. The packaging tests need uv
and are made mandatory with `SINSEKVO_REQUIRE_UV=1`. The
[real-session procedure](https://github.com/eugenzor/sinsekvo/blob/main/docs/smoke/README.md)
describes the end-to-end check with Claude Code.

## License

[MIT](https://github.com/eugenzor/sinsekvo/blob/main/LICENSE)

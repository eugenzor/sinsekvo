# Design

## Context

See proposal.md for the motivation. This section holds the facts the decisions rest on. Each was checked against the code of items 001 to 005, the installed tools or a probe session on 2026-12-05; none is assumed.

**The command line as it is**

- `run start --json` returns `runId`, `runToken`, `stateRevision`, `routing`, `skillVersions`, `repairs`, `interruptedRun` and `lockTakenOver`. For a completed or archived plan it returns `runId: null` with `completedAt` or `archivePath`. It runs the doctor checks itself and refuses with exit code 4 (preflight), 5 (lock), 6 (approval) or 3 (`worktree.dirty`, `provenance.changed`, `run.blocked`, reconciliation findings).
- `run next --run-id --json` needs no token. It returns a `disposition` of `stage`, `blocked` or `completed`, and for a stage the `itemId` (null for the final stage), `changeId`, `stage`, `attempt`, `attemptOpen`, `worker`, `model`, `effort` and `stateRevision`.
- `run context <plan> <item>|--final --json` needs neither lock nor credentials. It returns the verbatim `prompt`, `criteria`, `initiative`, `priorOutcomes`, `checks`, `evidencePath`, `failedVerification`, `reportPath` and, at the verify stage, the current `fingerprint`.
- `run transition` validates the evidence before it changes anything, so evidence with a schema error costs no attempt. `passed` always needs `--evidence`; a failed item verification needs it too. The verification gate requires every configured check in the evidence with exit code 0, every criterion exactly once and word for word, and a fingerprint equal to the repository's at that moment. The archive gate requires the archived directory to equal the verified change byte for byte, the source to be unchanged and the base specifications to hold the delta's requirements. The final gate requires `report.md` before the evidence is accepted.
- A failed item verification moves the item back to `apply` when both stages have budget; `run next` then offers apply, and `run context` names the failed evidence as `failedVerification`. The retry decision is entirely the command line's.
- After final acceptance the run is still active and the lock still held; `run release` ends it.
- A lock is abandoned only when the recorded owner process is gone. Without `--owner-pid` the owner of an interrupted run is ambiguous and continuing needs `--take-over-lock <lock-id>`. A caller that presents its own live process as owner of an existing run lock is ambiguous too.
- The approval digest covers `plan.md` and `proposal.md`. `plan record --activity exploration|proposal` writes `metadata.json`.
- The source part of the fingerprint covers every file Git tracks or would add outside `sinsekvo/` and the OpenSpec root, so a test artifact that is not ignored makes a verification stale.
- The installer already handles skills of several files, command wrappers and version changes for any valid bundle (item 005). `load_bundle` accepts a template only when its frontmatter holds nothing but a description.

**OpenSpec 2.2.0 as installed** (2.3.0 from 2026-12-07 on, see D24)

- `openspec init` installs its skills at user scope (`~/.agents/skills/`, linked from `~/.claude/skills/`), not in the project. `doctor` finds them there. The core profile has `openspec-explore`, `openspec-propose`, `openspec-apply-change`, `openspec-archive-change` and `openspec-sync-specs`, and no verify skill.
- `openspec-archive-change` does not run `openspec archive`. It asks whether to synchronize the delta specifications ("Sync now"), merges them as an agent-driven edit, verifies the result and moves the change directory with `mv`. `openspec-propose` asks before continuing a change that already exists and stops after planning. `openspec-apply-change` pauses and asks on unclear tasks. All three are written for a user who answers.

**Claude Code 2.1.332, probed in a headless session in a scratch repository**

- A nested `claude -p` started from this environment runs and is authenticated.
- Project subagents in `.claude/agents/`, project skills in `.claude/skills/` and the user-scope OpenSpec skills are listed at session start. A file `.claude/commands/sinsekvo/hello.md` is listed as the command `sinsekvo:hello`; invoking `/sinsekvo:hello abc def` ran its body with `$ARGUMENTS` replaced, and the body loaded a skill through the Skill tool.
- The parent delegates with the Agent tool and `subagent_type` set to the worker's name. A worker defined with `model: opus` ran on `claude-opus-5-5` according to the stream's own `message.model`, and reported the same identifier from its system prompt. `provenance.model_matches` accepts that identifier for the alias `opus`.
- A subagent can load a skill with the Skill tool.
- Neither the agent nor the stream exposes the effort a worker ran with.
- The shell of a tool call is a direct child of the `claude` process in the parent and in a subagent, so `$PPID` names the session's process.
- `--permission-mode dontAsk` with `--allowedTools` denies everything not listed without prompting, and the result lists every denial. `--output-format stream-json --verbose` reports each assistant message with its model and, for a subagent, the parent's tool-use ID.
- Found while implementing: the allow rules of the user's own settings are added to the list on the command line, so on a machine whose user settings allow much, `dontAsk` denies little. `--setting-sources project,local` leaves the user's settings out; it also leaves user-scope skills out, and authentication keeps working.
- Found while implementing: an allow rule with a prefix (`Bash(ps:*)`) never matches a command that contains a shell variable; only a rule that states the whole command does. Reading files of the repository, the host's built-in read-only commands, project skills without `allowed-tools` and the Agent tool need no rule; a skill that declares `allowed-tools`, as OpenSpec's do, needs a `Skill(<name>)` rule.
- Claude Code has a built-in skill named `verify`. Workers must be told the exact skill name `sinsekvo-verify`.
- `codex` is not installed on this machine.

## Goals / Non-Goals

**Goals:**

- Skills that an agent can follow using only the command line's real output; nothing in them restates a decision the command line makes.
- One set of bytes per skill and template for every adapter.
- Static tests that fail when a skill and the command line drift apart.
- A real session whose procedure is one command and whose record can be regenerated.

**Non-Goals:**

- No new CLI command or option for the skills. The existing contract is sufficient (see D8, D9, D12); CLI code changes only for defects the session exposes.
- No headless runner inside the package and no hooks: the session harness is a test tool outside the wheel.
- No enforcement of worker boundaries through host tool restrictions; the templates carry no host-specific field (D4).
- No Codex session, no user documentation, no acceptance matrix.

## Decisions

### D1. Skill files: one `SKILL.md` per skill, frontmatter `name`, `description`, `metadata.version`

Each skill is the single file `resources/skills/<name>/SKILL.md`. Its frontmatter holds `name` (the directory name), `description` (what it does and when to use it, at most 1024 characters, the limit of the Agent Skills format) and `metadata.version`, equal to the index version. Nothing else: no `allowed-tools`, `model`, `disable-model-invocation` or `user-invocable`.

Why: the same bytes are installed for Claude Code and Codex, and OpenSpec's own skills show that both hosts accept this shape with a `metadata` map. `disable-model-invocation` would stop the command wrappers and the verify worker from loading a skill through the Skill tool. A version inside the file makes an installed copy self-describing; a test keeps it equal to the index.

Alternative considered: supporting files (a separate evidence reference, a plan grammar reference). Rejected for now: a worker that reads the skill file directly, where skill invocation is unavailable, must not have to find further files, and one file keeps the consistency tests simple. The installer supports several files if a skill outgrows this.

### D2. Skill wording is host-neutral, with one short "Host notes" section

Instructions name logical operations ("delegate to the worker `run next` names through your host's native subagent mechanism"). A "Host notes" section at the end of `sinsekvo-apply` states the Claude Code mechanics that were probed: delegation with the Agent tool and the worker's name as subagent type, and `$PPID` as the owner process. For Codex the section says that Codex is not yet supported.

Why: the host mechanics are the only host-specific part, and an agent needs them spelled out to act reliably.

### D3. Five command wrappers, each two lines of instruction

`resources/templates/commands/<workflow>.md` for `explore`, `propose`, `apply`, `status` and `archive`. Frontmatter: `description` and `argument-hint`. Body: load the skill `sinsekvo-<workflow>` with the host's skill mechanism, or read `.claude/skills/sinsekvo-<workflow>/SKILL.md` if that is unavailable, and follow it with the arguments `$ARGUMENTS`.

Why: the wrapper exists only to provide `/sinsekvo:<workflow>` (section 3.2); all behavior stays in the skill, so Codex, which has no wrappers, behaves the same. Verification has no wrapper because section 13.1 makes it an internal stage.

### D4. Worker templates: final bodies, version 2, still description plus instructions

Each template gets the same five parts: what the delegation contains; which skill to load and the fallback of reading its file from the project or user skill directory; the stage's boundaries; how to act without a user; the report form. Versions go from `1` to `2`. The frontmatter stays a description only, as `load_bundle` requires and the adapters render. A template names no model, no effort, no host tool and no `sinsekvo` command; workers never run a mutating Sinsekvo command and never receive the run token.

Stage-specific rules:

- **Explore**: no edits, no change. Reports findings, scope conflicts and references.
- **Propose**: `openspec new change` with exactly the assigned ID; if that change exists, continue it; write every planning artifact; no code. The delegation is the answer to the upstream skill's "continue or create" and "what do you want to build" questions.
- **Apply**: only the assigned change; implement every open task and mark it; when the delegation names a failed verification, read that evidence and repair its findings first. An unclear task or a need for more scope is returned as `blocked`, not decided.
- **Verify**: load `sinsekvo-verify` by that exact name; the rest is in the skill.
- **Archive**: only the assigned change; answer the upstream sync question with "Sync now"; merge each added or modified requirement exactly as the delta states it; never `--skip-specs`, `--no-validate` or bulk archive; do not touch source files or the change's content.

Why "exactly as the delta states": the archive gate compares the base specifications with the delta's requirement bodies (`confirm_spec_updates`), and compares the archived directory with the verified change. An "intelligent" paraphrasing merge or an edit of the change during archive would fail the gate after the archive already happened, which no retry can repair.

Alternative considered: restricting tools per worker (`tools:` in Claude Code). Rejected: the bundle and both renderers define exactly the four rendered fields, the verifier must write its evidence file and run checks, and the host's permission model already bounds every worker.

### D5. Who writes evidence: the verifier writes its own, the parent writes the other four kinds

For explore, propose, apply and archive the worker returns its report and the parent writes the evidence file after inspecting the artifacts itself. For verification the verifier writes the file at `evidencePath` and the parent submits it unchanged with the verdict it states.

Why: section 4.1 makes the parent responsible for "evaluating the returned evidence" and checking "actual repository artifacts", so for the four OpenSpec stages the evidence is the parent's judgement of the exit gate, informed by the worker. Verification must be independent, so the parent must not author or edit that judgement. It also keeps the OpenSpec workers free of Sinsekvo's schema.

What the parent inspects per stage, with read-only commands: explore, nothing changed (`git status --porcelain`); propose, `openspec status --change <id> --json` and `openspec validate <id> --type change --strict --json`; apply, `openspec instructions apply --change <id> --json` for the task progress plus the changed files; archive, the change is gone from `openspec list --json` and one archive directory exists. The command line repeats the decisive checks in its gates; the parent's inspection decides the outcome it reports and catches unrelated changes.

### D6. Observed provenance: the worker's own host-stated model, effort unknown

Every worker report ends with the model identifier that the worker's host context states, or `unknown`. The parent passes it as `--observed-model` only when the worker gave one, and never passes `--observed-effort` unless a worker reports an effort its host stated.

Why: the probe showed that a Claude Code worker knows its exact model identifier from its system prompt and that this matches the model in the host's stream; the effort is exposed nowhere. Section 4.3 forbids claiming verified settings the host does not expose, so the effort stays the literal `unknown`. The session harness cross-checks the reported models against the stream (D17).

Alternative considered: reading the host's transcript files from the skill. Rejected: they are outside the repository, undocumented, and reading them would need permissions the workflow should not ask for.

### D7. Owner process: `--owner-pid` with the session's process when the host exposes it

The apply skill has the agent pass `--owner-pid` with the process ID of the agent session. In Claude Code that is `$PPID` of a tool shell, which the skill has the agent read once with exactly `ps -o pid=,comm= -p "$PPID"` and then pass as a literal number. When the host exposes no such process, or denies the command, the option is omitted and the agent tells the developer that an interruption will then need their confirmation.

The command is fixed, character for character, because a host matches a command with a shell variable only against a permission rule that states the whole command (see Context). The first real session showed the consequence of leaving this open: the lookup was denied, the owner silently omitted, and the lock of the killed session ambiguous.

Why: with a named owner the lock of a killed session is conclusively abandoned and the next apply continues without a question, which is the "single apply again" experience of section 6.3.1. Without it every interruption needs `--take-over-lock` and a confirmation. The convention "the owner process is named by the caller, never guessed from Sinsekvo's own process tree" is kept: the skill names it.

### D8. Run credentials live in the conversation only

The agent keeps `runId` and `runToken` in its working context, passes `--run-token` on each command (shell state does not persist between tool calls) and never writes the token to a file. If the token is lost in the same session, for example after context compaction, `run start` answers `lock.ownership_ambiguous` with the lock ID; the skill then has the agent ask the developer and pass `--take-over-lock`.

Why: the lock file stores only the token's digest by design; a token file would defeat that. The skill tells the agent to restate the run ID and token in its own notes whenever it summarizes progress, which keeps them through compaction in practice.

### D9. The loop follows `run next` literally

One cycle: `run heartbeat`; `run next`; if the attempt is not open, `run transition --outcome started`; `run context`; delegate; `run heartbeat`; inspect; write or take the evidence; `run transition` with the outcome. The skill contains no retry counter and no stage order of its own. The repair loop, the return to verification after stale evidence and the blocker after exhausted attempts all appear as what `run next` offers next.

Why: the command line already implements section 7 and the failure policy; a second copy in prose would drift. A refused `started` transition (exit code 3, an entry gate) is treated like a blocked disposition: report and release.

### D10. Approval rule made concrete

- No approval recorded, the plan is valid, and the developer named this plan in the apply invocation: approve the digest `plan validate` reported, without a question.
- No plan ID given: list the plans; with exactly one unfinished plan, use it for a continuation, but ask before a first approval.
- Approval recorded and equal to the current digest: reuse it.
- Approval recorded and different, or the plan was written or edited in this same session after the developer's last message: show revision, item count and risks and ask for explicit confirmation.

Why: section 6.3 lets the invocation authorize "the reviewed revision when unambiguous" and requires confirmation for "any unreviewed or substantively modified plan". A plan the agent itself just changed is unreviewed; a plan that differs from its approval is modified.

### D11. Preflight is `doctor`, `plan validate` and `status`, in that order, before approval

Why: `run start` repeats the doctor checks, but running them first reports an unusable environment before an approval is recorded. `status` tells the agent which row of the table in section 6.3.1 applies, and its `nextAction` is shown to the developer.

### D12. Stop conditions map to `blocked` evidence, then release

When a worker reports, or the parent's inspection finds, an unresolved requirement, a missing permission or credential, an architecture conflict, changes to unrelated files or a need for more scope, the parent closes the attempt with `--outcome blocked` and evidence that names the finding, then ends the run with `run release` and reports. A developer's stop request ends the run with `run pause`. A host that cannot start the named worker is the same `blocked` path; the parent never performs the stage.

"Unrelated files" is decided from `git status --porcelain` before and after each stage: explore, verify and archive must leave the source unchanged, propose may change only the change directory, apply may change source and the change directory. The agent runs only read-only Git commands.

### D13. Final stage: verify, then write `report.md`, then submit

The parent delegates the final stage to `sinsekvo-verify`, then writes `report.md` at `reportPath` from `sinsekvo status --json` (archive paths), the items' verification evidence and the final evidence, and only then submits the final evidence. The report is not edited after acceptance. If the gate refuses, the report is corrected to say that the initiative is not accepted.

Why: the final gate requires the report to exist, and the completion record stores the report's digest, so the report must be complete before the transition. Writing it before the verdict is known would label an initiative completed that is not.

The report has the fixed headings of section 13.2: approved revision, outcomes, OpenSpec archives, check results, criterion coverage, deviations, unresolved risks, alternative verification evidence.

### D14. Verification takes its fingerprint last

The verifier runs its review and all checks, then runs `sinsekvo run context` again and copies the `fingerprint` object from that output into the evidence. If it differs from the fingerprint at the start, the verifier finds out what changed: an untracked test artifact is reported as a finding with the advice to ignore it in Git, and a changed source or change file means the verification starts over.

Why: the gate compares the evidence's fingerprint with the repository at submission. Checks may legitimately create files (section 13.1), and a fingerprint taken first would make every such verification stale.

### D15. Explore and propose

`sinsekvo-explore`: resolve the plan ID (given, or a derived kebab-case slug that it reports); investigate; write `exploration.md` with the nine parts of section 6.1 as headings; run `plan record --activity exploration`. It never touches an existing `plan.md` or `proposal.md`.

`sinsekvo-propose`: read `exploration.md` when present, otherwise investigate first; write `proposal.md` with the seven parts of section 6.2 and `plan.md` in the grammar of section 8, which the skill states in full with one complete example; change IDs follow `sv-<plan-id>-<item-id>-<slug>`, the form the specification's example uses; validate, repair and validate again until `plan validate` exits with 0; run `plan record --activity proposal`; report the revision, the item count and the digest. It never approves.

Revision rule for an existing plan: raise `Revision` when the plan changes after it was presented; never change a completed item or the change ID of a started item; add new work after every started item. These are the rules `plan approve` enforces (`approval.completed_item_changed`, `approval.started_item_changed`, `approval.item_before_started`, `approval.revision_regressed`).

The plan example in the skill is a complete fenced Markdown document. A test writes it into a plan directory and validates it with the real validator.

### D16. Static tests: structure from Markdown tokens, commands from the Click tree

A test helper reads every bundled instruction file (six skills, five wrappers, five templates) with markdown-it-py and collects inline code and the lines of fenced code, joining lines that end with a backslash.

- **Commands**: every collected text that starts with `sinsekvo ` is split with `shlex` and resolved against `typer.main.get_command(app)`: the command path must exist, every `--option` must belong to that command, and a literal value of an option with fixed choices must be one of them. Tokens in angle brackets are placeholders.
- **Bare options**: every inline code that is only `--name` must be an option of some `sinsekvo` command or one of an explicit list of OpenSpec flags in the test.
- **Not vacuous**: the test asserts the set of command paths found per skill, for example that `sinsekvo-apply` names `run start`, `run next`, `run context`, `run transition`, `run heartbeat`, `run pause`, `run release`, `plan validate`, `plan approve`, `status` and `doctor`.
- **Evidence examples**: every fenced `json` block that is an object with `kind` and `schemaVersion` is validated through a new public `parse_evidence(raw, label)` in `verification/evidence.py`, extracted from `load_evidence`, so the examples go through the engine's own parser. The five kinds must each occur.
- **Frontmatter**: the rules of D1; wrappers hold `description` and `argument-hint`.
- **Safety text**: each skill and template states the untrusted-text rule; no file names a bypass mode, a settings edit or a verify skill other than `sinsekvo-verify`.
- **Versions**: `tests/fixtures/released_assets.json` records the digest of every bundled asset per name and version. Changed bytes under a recorded version fail the test, so a content change needs a new version and a new entry.
- **OpenSpec commands** (contract test, real OpenSpec only): every `openspec` command path named in the instructions answers `--help` with exit code 0.

Why tokens and the Click tree: a regular expression over prose would miss or invent invocations, and the Click tree is the same object the command line runs.

### D17. The session harness is a typed package under `tests/smoke/`, run as a module

`uv run python -m tests.smoke run --workdir <dir>` performs the procedure; `... record --workdir <dir> --out docs/smoke/<name>` writes the record. Modules: `app.py` (the tiny application as text), `workspace.py` (build the wheel, the environment and the repository), `phases.py` (the `claude` invocations and the interruption), `checks.py` (the checks of the spec), `record.py` (sanitize and summarize). No file is named `test_*`, so pytest does not collect a session; unit tests in `tests/unit/` cover the sanitizer, the stream summary and the checks on synthetic input.

Why here: the code is type-checked and linted like the rest, the deterministic parts are tested, and nothing reaches the wheel. A shell script could not parse the stream or sanitize it reliably; a pytest test would hide an hour-long, non-deterministic, usage-consuming session behind a marker.

Procedure:

1. Refuse a work directory inside this repository. Check `claude`, `openspec`, `uv` and `git`.
2. `uv build` into the work directory; create an environment there and install the wheel and pytest into it; put its `bin` first on the session's search path.
3. Create the repository: a flat-layout package `shelf` (books in an in-memory library) with pytest tests and a `.gitignore` for caches; `openspec init --tools claude --scope project`, because the sessions run without the user's settings and therefore without user-scope skills (D18); `sinsekvo init`; set `verification.item_checks` and `final_checks` to `python -m pytest -q`; `sinsekvo update`; `sinsekvo doctor`; commit.
4. Explore: `/sinsekvo:explore` with the initiative "members borrow and return books; loans have due dates with overdue detection; a plain-text report lists loans and overdue books; plan it as exactly three items" and the plan ID `lending`.
5. Propose: `/sinsekvo:propose lending`. Checks of "Explore and propose are checked".
6. Apply, first session, in the background. The harness polls `state.json` and the OpenSpec directories once per second. When item 001 is completed and item 002 has an open `apply` attempt, it waits until the worktree shows that the worker has begun to change files (so that the continuation really finds partial work), lets it go on for a few seconds, and sends `SIGKILL` to the session's process group.
7. Status on the interrupted plan: `sinsekvo status` and `/sinsekvo:status lending`.
8. Apply, second session, to completion.
9. Status on the completed plan, then `/sinsekvo:archive lending`.
10. Checks of the remaining requirements, then the record.

Interrupting during the second item's apply stage exercises the hardest continuation: an open attempt, an owned change with uncommitted partial work, and an abandoned lock.

### D18. Permissions: `dontAsk` with a per-phase allow-list on the command line

Every phase runs `claude -p --permission-mode dontAsk --setting-sources project,local --allowedTools ...` with `--output-format stream-json --verbose`, an explicit `--model` for the orchestrating session and a spending limit. No settings file is written anywhere, no bypass mode is used, and the harness starts sessions with a working directory inside the disposable repository only.

`--setting-sources project,local` is what makes the list on the command line the effective one: without it the user's own allow rules widen it (see Context). It changes no file. Its side effect, that user-scope skills are not loaded, is why OpenSpec's skills are installed in the disposable repository, which also removes the dependence on the machine's user-scope skills. Without the user's settings the orchestrating session would run on the host's default model, so the harness names the model (`--model`, default `fable`) and records it.

The lists, completed from the denials the sessions reported and stated in full in `docs/smoke/README.md`: explore and propose get edits below the plan directory and the `sinsekvo`, `openspec list` and read-only `git` commands they name; apply gets each `sinsekvo` command of the apply skill, the owner lookup as the whole command, edits of evidence and `report.md`, the five OpenSpec skills, `openspec`, `pytest`, `mkdir`, edits of the application, of `openspec/changes/` and of `openspec/specs/`, and an `mv` that names `openspec/changes/`; status and archive get their two or three `sinsekvo` commands. A unit test compares the lists with the documented ones.

The harness removes the variables of an enclosing Claude Code session (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PID`, the messaging socket and similar) from the child environment, so a session started from inside another session behaves like one started from a terminal. Variables that select authentication or a provider are kept.

Why command-line flags: they leave no file behind, the record can quote them exactly, and they cannot weaken this repository or the user's configuration.

### D19. The record: derived, never raw

`docs/smoke/<date>-claude-code/` holds `summary.md` (host, OpenSpec and Sinsekvo versions, date, per phase the exact command, permission mode, allow-list, exit status, turns, cost and denials, every check with its result, the defects found and their fixes), one timeline per phase (actor, worker type, model from the stream, tool, and for a shell call the sanitized command), `provenance.json` (every attempt from `state.json`: target, stage, attempt, worker, requested and observed settings, result), the status outputs, and the plan documents and `report.md` as the session produced them. `docs/smoke/README.md` holds the procedure, the prerequisites and the Codex statement.

The raw stream is never stored: its first message lists the user's tools, connected services and memory paths. The sanitizer replaces the work directory and the home directory with placeholders, masks the value after `--run-token` and of `runToken`, and drops host session identifiers; tool results are not copied. A unit test feeds it a transcript with a token and a home path.

### D20. Existing tests move to the real bundle

Tests that assert an empty skill set for the packaged bundle (`skillVersions == {}` in `test_run_session.py` and `test_run_start_recovery.py`) are updated to the six skills and their versions. The existing rule that a template names no model, no effort and no `sinsekvo` command (`test_templates_name_no_model_effort_or_command`) stays as it is: the only command a worker runs, `sinsekvo run context`, is named in the verify skill, not in a template. Tests that need a particular bundle keep using the synthetic releases of `tests/fixtures/bundles.py`. No assertion is weakened.

### D21. Defects found by the session

Each defect is recorded in the summary with its symptom, its root cause and the fix. A skill defect is fixed in the skill and, where a rule can be checked statically, by a test of D16. A CLI defect gets a regression test at the level the defect lives on, and a delta in this change when specified behavior changes. After a fix the affected phases are run again from a fresh work directory; the stored record is of a session that completed with the final skills.

The sessions exposed eight defects, and the independent review of task 9.3 two more in the apply skill (a withdrawn approval read as a first approval, and a refused `started` that could repeat); `docs/smoke/defects.md` lists each with its symptom, cause, fix and tests. Seven are in the instructions (the owner lookup, the effort a worker reports, chained commands, item criteria that depend on the archive, an undecided edge case treated as a scope conflict, files written with shell scripts, and a task that prescribed a command the host did not allow). One is in the command line: `plan record --activity proposal` validated without the plan's recorded ownership, so the revised plan of a started item was rejected for colliding with its own change. It now applies the ownership as `plan validate` does; the delta of `plan-validation` states it.

### D22. Codex

`codex` is not installed, so no Codex session is run. `README.md` and `docs/smoke/README.md` state that Codex is not yet supported: the adapter installs skills and, with mappings, agent definitions, but no session has proven them.

### D24. OpenSpec 2.3.0 joins the tested releases

While this change was implemented, the machine's OpenSpec was upgraded from 2.2.0 to 2.3.0 (outside this work, on 2026-12-07). The earlier sessions, among them one complete session in which every check passed, ran on 2.2.0; the recorded session ran on 2.3.0, with the skills that `openspec init` of 2.3.0 installs in the repository. The contract tests, including the parity of the fake, pass against both releases: the full suite was run against 2.2.0 before the upgrade and against 2.3.0 after it.

`TESTED_RELEASES` in `src/sinsekvo/openspec/compat.py` therefore lists 2.3.0 beside 2.2.0, which is the rule that file states for adding a release. The release pinned in CI stays 2.2.0, which remains a tested release. Without this, the record of the end-to-end session would be of a release that `doctor` calls untested.

Alternative considered: reinstalling 2.2.0 and recording again. Rejected: it is a system-wide change that would undo an upgrade someone made on purpose, and the evidence for 2.3.0 is already there.

### D23. Project conventions

`CLAUDE.md` gets a "Skill conventions" section: skills name only what the command line has (D16); a content change needs a new version and digest entry; templates hold a description and instructions only; the session harness never runs in this repository.

## Risks / Trade-offs

- [A real agent follows prose, not a schema; a skill can be right and still be misread] → The session is the test. Every misreading it shows is fixed by a clearer instruction and, where possible, a gate the command line already enforces.
- [The session is long and consumes model usage; a usage limit can end it midway] → Each phase has a spending limit; the harness can start at a named phase from the existing work directory; an interrupted apply is exactly the case apply continues. A limit that cannot be passed is a stop for human review, as the item states.
- [The interruption may land in a different stage than planned] → The trigger is read from `state.json`, not from time. The check only requires "after item 001 completed, before the plan completed"; the record states the stage that was open.
- [An agent-driven specification merge may not reproduce the delta's text] → D4's "exactly as the delta states". If the gate still refuses, the session exposes it and D21 applies: the blocker cannot be retried under the same approval, by design.
- [A worker misreports its model] → A mismatch blocks the stage (existing behavior), which is the safe direction. The harness compares every reported model with the stream.
- [Context compaction drops the run token] → D8.
- [The user-scope OpenSpec skills differ between machines] → The record states the OpenSpec version; `doctor` gates the run on the tested release.
- [Skill text grows and dilutes the agent's attention] → Tables for the state rows and stage rules, one complete example per document kind, no restated engine logic (D9).
- [The version test makes iteration noisy] → Skills are unreleased until this change is committed; the digest file is written once, at the end.

## Migration Plan

Repositories initialized with the release of item 005 have five definitions of version 1 and no skill. `sinsekvo update` installs the six skills and five wrappers, replaces the unmodified definitions with version 2, and reports that command wrappers need a new Claude Code session. A run that was interrupted under the old assets needs `--acknowledge-provenance` on its next start, as specified. Nothing else migrates; rollback is installing the previous package and running `sinsekvo update`.

## Open Questions

- Whether a later release should restrict the verifier's tools on hosts that allow it. It does not change this change's specs or tasks.

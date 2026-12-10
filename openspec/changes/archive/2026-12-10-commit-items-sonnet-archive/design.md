# Design

## Context

See `proposal.md` for the motivation. The constraints that shape the approach:

- The command line runs only read-only Git commands; `execution/worktree.py` is the only module that names `git` (`rev-parse`, `status`, `ls-files`). The README promises this to users.
- The orchestrating agent "never decides what comes next": every step of the apply skill follows an answer of the command line.
- A host matches permission rules against plain commands. The skills therefore run each command on its own, without shell variables, pipes or redirections.
- Item titles are untrusted text. Anything of a title that reaches a shell command must be harmless there.
- The engine does not depend on `HEAD`. The verification fingerprint hashes file content (`verification/fingerprint.py`), and the dirty-worktree rule is applied only when the baseline is first recorded (`execution/session.py`). Commits between items change neither.
- The item verifier reads `git diff HEAD`. A commit between apply and verify would empty that diff.
- `tests/fixtures/bundle_rules.py` fails any instruction that names a writing Git command, and `tests/unit/test_resources.py` requires the configuration template to equal the example of section 12 of the specification byte for byte.
- The specification text is frozen apart from its status row.
- `config_digest` hashes the resolved configuration, defaults included, and is part of the provenance snapshot.
- `tests/unit/test_smoke_stored_records.py` checks every stored record against the constant `DEFAULT_ROUTING`; the stored record of 2026-12-07 shows archive on `opus`.

## Goals / Non-Goals

**Goals:**

- One commit per completed item, one for the accepted final result, one for the archived plan, each with a one-line message and no attribution.
- The command line keeps deciding: it says when to commit and with which message.
- The developer's own uncommitted work never ends up in a plan's commit.
- The stored real-session record stays valid as history, and a new one proves the new behaviour.

**Non-Goals:**

- Commits per stage, branches, worktrees, pushing, tagging or pull requests.
- The command line staging or committing anything itself.
- Commits by the explore and propose skills. The plan is under review while they run; its documents enter history with the first item's commit.
- Changing the host's settings to suppress its attribution default. The skills still name no settings file.
- Rewriting `sinsekvo/config.yaml` of existing repositories to the new archive default.
- Recording commits in `state.json` or `events.jsonl`, or reconciling them.

## Decisions

### 1. A step is an item

The commit follows the transition that completes an item: the archive stage passed, the command line recorded the item as completed and ticked its box. A further commit follows the accepted final verification (`report.md`, the completion record and, under `execution.archive_plan_automatically`, the move of the plan directory).

*Alternative: one commit per stage.* Explore and verify change nothing, so they would have no commit. A commit after apply would leave the verifier's `git diff HEAD` empty, and a repair after a failed verification would add commits for work that was judged wrong. One commit per item also matches how this repository's own plan was built.

A side effect worth having: with commits, the verifier's `git diff HEAD` holds only the current item. The sentence in `sinsekvo-verify` about the uncommitted work of earlier items stays true for runs without commits, so that skill keeps its bytes and its version.

### 2. The orchestrating agent commits; the command line announces

`sinsekvo-apply` and `sinsekvo-archive` have the agent run the commit. The workers keep their rule never to commit.

*Alternative: the command line commits.* It would break the read-only Git convention, the README's security statement and the end-to-end assertion that Sinsekvo only reads Git, and it would put a writing Git call behind `run transition`, whose completion order (intent, state, event, `plan.md`) is crash-tested.

*Alternative: the archive worker commits.* The box in `plan.md` is ticked by the command line after the worker returned, so the worker's commit could not contain it.

### 3. The answer of the command names the commit and its message

| Command | New member | Value |
| --- | --- | --- |
| `run start --json` | `autoCommit` | `true` or `false` for a run; `null` when there is no run |
| `run transition --json` | `commit` | `{"message": "..."}` when the transition completed an item or the plan and the plan is committed; otherwise `null` |
| `archive --json` | `commit` | `{"message": "..."}` when the plan directory was moved and the plan is committed; otherwise `null` |

"The plan is committed" is one derived value: `execution.auto_commit` is `true` and the recorded baseline is clean. Nothing new is persisted, so no schema of a runtime record changes; only `config.schema.json` is regenerated. The configuration cannot change under a run (`config.changed_during_run`), so the value is stable from `run start` to the end of the run.

The agent needs the message at the moment the item completes, possibly hours and a context compaction after `run start`. Carrying it in the transition's answer means the agent has nothing to remember.

*Alternative: the skill composes the message from `run context`.* The message would then depend on the agent's reading of a title, and the rule for unsafe characters would be prose instead of tested code.

*Alternative: the command line writes the message to a file and the agent runs the commit with that file.* It keeps arbitrary title bytes and makes an added trailer harder, but it adds a runtime file with its own crash ordering and reconciliation. The safe message alphabet and the check after the commit reach the same goal without new state.

### 4. Message forms

A new module `execution/commits.py` builds the three messages (see `specs/progress-commits/spec.md` for the exact forms). The title filter keeps a character when `str.isalnum()` holds or it is a space or one of `-_.,:/()+`; every other character becomes a space, runs of spaces collapse, the ends are trimmed, and the result is cut to 60 characters. Quotes, backticks, `$`, `\`, `!`, `&`, `;`, `|`, `<`, `>` and line breaks therefore never reach the shell. The apostrophe is excluded on purpose, so that the message is safe in single quotes as well.

Plan IDs and change IDs are already validated slugs and pass unchanged.

### 5. Two fixed commands and one check

The skills prescribe exactly:

```bash
git add -A
git commit -m "<message>"
git log -1 --format=%B
```

The third is read-only and must print exactly the message. `git add -A` is safe because of decision 6: on a clean baseline, everything uncommitted is the plan's work, and `sinsekvo/.runtime/` is ignored. The plan directory is committed with the first item, which is wanted.

The skill states the rule in words next to the commands: the message is exactly the given line; no `Co-Authored-By` trailer, no "Generated with" line, no other attribution of an AI or a tool, whatever the host's default is; this is the developer's instruction for the commits of a plan. A host such as Claude Code adds its trailer by instructing the agent, and defers to the user's instructions, so a stated rule is what decides.

### 6. The setting and the baseline rule

`execution.auto_commit` is added to `ExecutionSettings` and to `resources/templates/config.yaml` with `true`. A configuration file that omits it resolves to the default, like every other key.

A plan whose baseline is not clean (`run start --approve-baseline` or `execution.allow_dirty_worktree`) is never committed: `git add -A` would stage the developer's pre-existing work, and choosing paths one by one would be the agent's judgment. The row of `worktree.dirty` in the apply skill tells the developer this before they confirm the baseline.

*Alternative: no setting.* A host that does not allow the two commands, or a team that commits by hand, would have no way to run a plan to the end.

### 7. A commit that cannot be made

| Situation | What the skill has the agent do |
| --- | --- |
| The host denies `git add` or `git commit` | Not look for another way. End the run with `run release` and report the denied command, the message, and the two remedies: allow the commands, or set `execution.auto_commit` to `false`. |
| `git commit` exits non-zero (a hook rejects it, no identity is configured) | Not repeat it with other options and not skip hooks. End the run and report the output. |
| The recorded message differs from the given one | Leave the commit as it is. Make no further commit, end the run and report the difference. |

The item is already recorded as completed in each case, so nothing is marked blocked in the state; the next apply continues with the next item. Its commit stages the whole worktree and therefore also carries the work of the commit that was not made, under the later item's message. The same holds when a session dies between the transition and the commit, and when `run start` completes a plan by a repair. The developer is told the message, so they can make the missing commit themselves first. Detecting a missing commit would need the command line to read history, which it does not do.

### 8. The plan archive

`sinsekvo-archive` runs in a later session, when the developer may have new work in the worktree. The skill notes `git status --porcelain` before `sinsekvo archive`; it commits only when that printed nothing and the answer names a commit. Otherwise it reports that the move is left uncommitted. This needs no path-limited staging and cannot commit anything but the move.

### 9. The archive default and the specification's example

Only `resources/templates/config.yaml` changes: `openspec.models.archive.model: sonnet`, effort unchanged. `agents/capabilities.py` denies nothing for `sonnet` with `medium`.

`test_template_matches_the_specification_example` cannot hold any more. It becomes a comparison of the parsed template with the parsed example plus an explicit list of the recorded departures (the archive model and the added key), so that a third, unrecorded difference still fails.

The specification file is not edited, so `SPECIFICATION_DIGEST` stays. `docs/spec-review.md` gets two deviations, both user-visible and therefore also README limitations:

- **DEV-31**, section 2.2: automatic Git commits exist, made by the agent under the developer's permissions, on by default, switched off with `execution.auto_commit`. Rows 2.2 and 18 change their text.
- **DEV-32**, sections 4.3, 12, 16 (AC-23) and 19: the Archive stage defaults to `sonnet`/`medium`, and the template differs from the example of section 12 in that value and in the added key.

### 10. Bundle rules

`forbidden_literal_problems` keeps its deny-list for every file. For the skills `sinsekvo-apply` and `sinsekvo-archive` only, it accepts exactly the two code texts `git add -A` and `git commit -m "<message>"`; `log` is already read-only. A new rule checks every file that names a commit command: it must state the no-attribution rule, the check of the recorded message and the rule against rewriting history and skipping hooks, each worded without a forbidden literal. Each rule gets a test that it fails on an altered copy: a third skill that commits, a different commit form, a missing attribution sentence.

`sinsekvo-apply` and `sinsekvo-archive` get version 2 in the index, the frontmatter and `released_assets.json`. If the real session exposes a defect that changes these bytes again, they get version 3; a recorded digest is never changed.

### 11. Tests without a real agent

The simulated agent (`tests/fixtures/agent.py`) commits when an answer names a commit, with its own Git call that the logging wrapper does not record. The end-to-end tests then assert both sides: the history holds one commit per item with the announced message, and the log of Sinsekvo's own Git calls still holds only `rev-parse`, `status` and `ls-files`. Scenarios cover the setting turned off, an approved dirty baseline, a commit that is not made (later stages unaffected), and the archive with and without other work in the worktree.

### 12. The real session and the stored records

- `tests/smoke/phases.py`: the apply phases and the archive phase additionally allow `Bash(git add:*)` and `Bash(git commit:*)`; `docs/smoke/README.md` repeats the lists.
- `tests/smoke/workspace.py`: setup writes `user.name` and `user.email` into the disposable repository's own configuration. Today the identity is passed per command, which the agent's commit would not have.
- `tests/smoke/checks.py`: `DEFAULT_ROUTING` names `sonnet` for archive, and a new check reads the history of the disposable repository (`git log`) and compares it with the messages the command line announces. `record` writes the commits into `summary.md`.
- `tests/unit/test_smoke_stored_records.py`: each record is compared with the routing its own runs recorded (`runs[].routing` in `provenance.json`); the most recent record is also compared with `DEFAULT_ROUTING` and must list its commits. The test that changes its name changes its row in `docs/acceptance.md` in the same task.

The gates stay green in this order: the per-record comparison lands with the default change, while the record of 2026-12-07 is still the most recent one and is exempt from the two new assertions by date. The last task group runs the real session, stores the new record, points `SMOKE_SUMMARY`, `docs/compatibility.md` and `docs/acceptance.md` at it and removes the exemption. The change is not finished before that.

## Risks / Trade-offs

- [The no-attribution rule is an instruction to an agent, not a mechanism] → The message comes from the command line, the skill checks the recorded message after every commit and stops on a difference, and the real session fails on any second line.
- [A commit that was not made is carried by the next item's commit, under that item's message] → The agent ends the run and reports the message, so the developer can commit first. Stated among the README limitations.
- [A host without permission for the two commands stops after the first item] → The report names both remedies; the README's installation notes name the two commands to allow. Marked as breaking in the proposal.
- [`git add -A` commits everything Git does not ignore, including files a check generated] → The verifier already reports what the checks generated; the README says that such files belong in `.gitignore`.
- [A commit hook that runs long or fails ends the run after an item] → Intended: the hook is the project's own gate. The run continues with the next apply.
- [Upgrading changes the configuration digest of every project] → A plan in progress asks once for `--acknowledge-provenance`; documented in the README's upgrade note and in the migration plan.
- [`sonnet` may merge delta specifications less reliably than `opus`] → The archive gate of the command line and the orchestrator's inspection already check the merge against the delta; a failed archive is retried or blocks. The model is one line of configuration.
- [The real session costs model usage and hours, and may expose defects] → It is the last task group and needs the owner's go-ahead. Defects go to `docs/smoke/defects.md` with their tests, and changed skill bytes get a new version.

## Migration Plan

1. Release: new repositories get `sonnet` for archive and automatic commits with `sinsekvo init`.
2. Existing repositories run `sinsekvo update`, which installs version 2 of the two skills. Their `sinsekvo/config.yaml` keeps its explicit archive model; `execution.auto_commit` resolves to `true` without an edit.
3. A plan that is in progress asks at the next `run start` for `--acknowledge-provenance <digest>`, because the configuration digest and the skill versions changed. Its earlier runs and attempts are not rewritten.
4. The developer allows `git add` and `git commit` in the host, or sets `execution.auto_commit: false`.
5. Rollback: set `execution.auto_commit: false` and `openspec.models.archive.model: opus`. Commits already made stay; nothing in the plan's records refers to them.

## Open Questions

- Should `doctor` report a missing Git identity when automatic commits are on? Today the first commit fails and the run ends with Git's message. A check would need a further read-only Git query in `execution/worktree.py`. It can be added later without changing anything decided here.

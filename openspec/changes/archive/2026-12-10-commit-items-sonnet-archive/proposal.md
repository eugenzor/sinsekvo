# Proposal

## Why

A plan that Sinsekvo applies leaves every item's work uncommitted: the bundled skills and workers all forbid committing, so a finished three-item plan is one undivided worktree diff. When the developer then asks the agent to commit, the host adds its own `Co-Authored-By` trailer, because no instruction of Sinsekvo says otherwise. The intended behaviour is one short commit per completed item, without any AI attribution.

The archive stage only moves a change directory and merges its delta specifications. It does not need the model that implements the change, so its default becomes `sonnet`.

## What Changes

- The apply workflow commits after every completed item and after the accepted final verification. The archive workflow commits the move of the plan directory.
- Each commit message is one line that the command line supplies. The skills state that it carries no `Co-Authored-By` trailer, no "Generated with" line and no other attribution, and check the recorded message afterwards.
- A new setting `execution.auto_commit`, `true` by default, turns the commits off.
- A plan that started on an approved dirty baseline is never committed, so the developer's own uncommitted work is not swept into an item's commit.
- The command line announces a commit and its message in the answers of `run start`, `run transition` and `archive`. It still runs only read-only Git commands itself.
- The workers still never commit. Only the orchestrating agent of `sinsekvo-apply` and the agent of `sinsekvo-archive` do, with two fixed commands.
- The default of `openspec.models.archive.model` changes from `opus` to `sonnet`; its effort stays `medium`.
- **BREAKING**: a run now commits by default. A host that does not allow `git add` and `git commit` stops after the first completed item until the commands are allowed or `execution.auto_commit` is `false`.
- **BREAKING**: the resolved configuration of every project gains a key, so its digest changes. A plan that is in progress when Sinsekvo is upgraded asks once for `run start --acknowledge-provenance <digest>`.
- Both changes depart from the specification, which lists automatic Git commits as a non-goal and records Opus/medium for Archive as decided. The specification text stays as it is; the departures are recorded in `docs/spec-review.md` and among the README's known limitations.
- A new real agent session is recorded, because the stored one ran version 1 of the skills with the archive worker on `opus`.

## Capabilities

### New Capabilities

- `progress-commits`: when the progress of a plan is committed and with which message: the `execution.auto_commit` setting, the baseline rule, the message forms, and the members by which `run start`, `run transition` and `archive` announce a commit while the command line itself writes nothing to Git.

### Modified Capabilities

- `apply-workflow`: the skill commits each completed item and the accepted final result; the scenario of the recorded default routing names `sonnet` for archive.
- `archive-workflow`: the skill commits the archived plan when the command line announces it and the worktree held nothing else.
- `workflow-safety`: committing is allowed to the two orchestrating skills in two fixed command forms and stays forbidden to every worker; a commit message carries no attribution.
- `project-configuration`: the bundled defaults name `sonnet` for archive and automatic commits as enabled.
- `claude-code-adapter`: the definition rendered for archive from the default configuration holds `sonnet`.
- `run-session`: the routing snapshot of a run with the default configuration maps archive to `sonnet`/`medium`.
- `agent-session-smoke`: the session's apply and archive phases may stage and commit, the harness checks the commits and their messages, and the default routing it expects names `sonnet` for archive.

## Impact

- **Bundled instructions**: `resources/skills/sinsekvo-apply/SKILL.md` and `resources/skills/sinsekvo-archive/SKILL.md` change and get version 2 in `resources/index.json`, in their frontmatter and in `tests/fixtures/released_assets.json`. The five worker templates and the other four skills keep their bytes.
- **Command line**: `config.py` (`ExecutionSettings`), `resources/templates/config.yaml`, `execution/session.py`, `execution/transitions.py`, `execution/plan_archive.py`, and a new module for the commit messages. `resources/schemas/config.schema.json` is regenerated. No persisted record changes.
- **Rules and tests**: `tests/fixtures/bundle_rules.py` and its tests, `tests/fixtures/agent.py`, the end-to-end tests, `tests/unit/test_resources.py` (the template no longer equals the specification's example byte for byte), the routing tests, `tests/smoke/phases.py`, `tests/smoke/checks.py`, `tests/unit/test_smoke_stored_records.py`.
- **Documents**: `README.md` (configuration reference, security model, known limitations), `docs/spec-review.md`, `docs/acceptance.md`, `docs/compatibility.md`, `docs/smoke/README.md`, a new record under `docs/smoke/`, `docs/smoke/defects.md` when the session exposes defects, and the conventions in `CLAUDE.md`.
- **Users**: existing repositories keep `opus` for archive, because `init` wrote the template into `sinsekvo/config.yaml` and `update` never rewrites it. They get `sonnet` by editing that line.
- **Cost**: the real session consumes model usage and several hours; it needs the owner's go-ahead when the change reaches that task.

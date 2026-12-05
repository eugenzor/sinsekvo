# Design

## Context

See `proposal.md` for motivation. The governing document is `docs/sinsekvo-specification-v0.5.md` (below: "the specification"); this change is item 005 of `plan.md`. The requirements are in this change's `specs/`; this document explains how they are met and records every decision the specification leaves open.

What items 001 to 004 delivered and this change builds on:

- `installer/initialize.py`: `initialize(start, home)` checks conflicts and OpenSpec first, then creates the four directories, `config.yaml` and the `.gitignore` entry. It installs nothing.
- `config.py`: strict Pydantic schema, defaults only in `resources/templates/config.yaml`, `LoadedConfig` with `digest`, `explicit_stage_models` and `legacy_findings` (a legacy `openspec.models.verify` is removed from the data and reported, never applied).
- `agents/router.py`: `resolve_routes(loaded)` maps the five stages to worker, model and effort; for the provider `codex` it requires explicit non-Claude models in `openspec.models` and `verification.model`.
- `diagnostics/registry.py` and `checks.py`: ordered checks with `requires`, a `DoctorContext` shared between checks, `run_doctor(start, home, purpose)`. `execution/session.py::start_run` runs it with the purpose `execution` before it takes the lock and refuses on any error finding.
- `execution/provenance.py`: `ProvenanceSnapshot(config_digest, routing, assets_digest)`, where `assets_digest` is the SHA-256 of `sinsekvo/.installation.json` if it exists; `run start --acknowledge-provenance` for a changed snapshot. Item 004 noted that this change must keep the manifest byte-stable while assets are unchanged.
- `persistence/lock.py`: `acquire`, `acquire_or_take_over`, `command_lock`, `classify_owner`; a lock record requires a plan ID.
- `core/`: `atomic_write_bytes`, `resolve_within`, `validate_relative_path`, `sha256_digest`.
- `plans/service.py`: `validate_plan` reports the legacy formats `json-plan` and `markdown-without-checkboxes`.

Facts checked on 2026-12-05. The Claude Code documentation was read through a fetch tool that returns summaries, so its wording is paraphrased. What could be checked against the installed Claude Code 2.1.332 without starting an agent session was checked in its binary (`~/.local/share/claude/versions/2.1.332`) and is marked "binary" below: the override variables, the settings paths and the reload command. The running 2.1.332 session that wrote this design also describes its own subagents as taking "model, reasoning effort, and tools" from "`.claude/agents/*.md` frontmatter". The command naming rule and the acceptance of each frontmatter value rest on the documentation; no offline command lists discovered agents or commands, so their confirmation in a real session belongs to item 006. Codex is not installed on the development machine, so the Codex facts rest on documentation alone; `developers.openai.com/codex/...` now redirects to `learn.chatgpt.com/docs/...`.

| Subject | Observation | Source |
| --- | --- | --- |
| Claude Code version | `claude --version` prints `2.1.332 (Claude Code)` | local |
| Subagent discovery | `.claude/agents/` (project) and `~/.claude/agents/` (user), scanned recursively; identity is the `name` field | code.claude.com/docs/en/sub-agents |
| Subagent frontmatter | `name` and `description` required; `model` accepts `sonnet`, `opus`, `haiku`, `fable`, a full ID or `inherit`; `effort` accepts `low`, `medium`, `high`, `xhigh`, `max`; unknown fields are ignored without an error | same page |
| Subagent model order | per-invocation `model` parameter, then frontmatter `model`, then `CLAUDE_CODE_SUBAGENT_MODEL`, then the parent's model. `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` makes Claude Code ignore the frontmatter and the parameter | same page; the binary holds the message "CLAUDE_CODE_SUBAGENT_MODEL_FORCE is on" |
| Subagent effort | frontmatter `effort` overrides the session effort but not `CLAUDE_CODE_EFFORT_LEVEL` | same page; variable present in the binary |
| Reload | Claude Code watches `.claude/agents/` and `.claude/skills/`; changes are picked up within a session, `/reload-skills` otherwise. Not watched in `--add-dir` directories or with `--disable-slash-commands` | sub-agents and skills pages; `reload-skills` present in the binary |
| Skills | `.claude/skills/<name>/SKILL.md`; invoked as `/<name>`; `.agents/skills` is not documented for Claude Code | code.claude.com/docs/en/skills |
| Commands | `.claude/commands/` still works ("merged into skills"); a file in a subdirectory is named by the path with `/` replaced by `:`, so `.claude/commands/sinsekvo/explore.md` is `/sinsekvo:explore`. No project-local skill form gives that name. Live reload of command files is not documented | code.claude.com/docs/en/slash-commands |
| Alias pins | `ANTHROPIC_DEFAULT_OPUS_MODEL`, `_SONNET_MODEL`, `_HAIKU_MODEL`, `_FABLE_MODEL` set the ID an alias resolves to | model-config page; present in the binary |
| `availableModels` | restricts the `model` of subagent frontmatter too; a blocked request runs on a fallback model instead of failing | model-config page; setting present in the binary |
| Effort per model | Opus 4.6 and Sonnet 4.6 have no `xhigh`: Claude Code runs the highest supported level at or below the request | model-config page |
| Settings files | precedence managed, command line, `.claude/settings.local.json`, `.claude/settings.json`, `~/.claude/settings.json`; managed file `/etc/claude-code/managed-settings.json` (Linux), `/Library/Application Support/ClaudeCode/managed-settings.json` (macOS), plus `managed-settings.d/*.json` | settings and managed-settings pages; paths present in the binary |
| Truthy environment values | the binary tests flags against `1`, `true`, `yes`, `on` | binary |
| `CLAUDE_CODE_SUBAGENT_EFFORT` | undocumented; in the binary it is a default for a subagent without its own effort | binary |
| `CLAUDE_EFFORT` | the binary describes it as the effort applied to the current turn "after any silent downgrade", exposed to hook commands and Bash | binary |
| Effective model of a subagent | no documented field in hook input, status line or transcripts | hooks and statusline pages |
| Codex skills | `.agents/skills/<name>/SKILL.md` from the working directory up to the repository root; `name` and `description` required; invoked as `$<name>`; changes detected automatically | learn.chatgpt.com/docs/build-skills |
| Codex agents | one TOML file per agent in `.codex/agents/`; required `name`, `description`, `developer_instructions`; optional `model`, `model_reasoning_effort`; the file's values take precedence over spawn values and defaults; "a custom agent file that sets only `model` preserves this previously resolved effort" | learn.chatgpt.com/docs/agent-configuration/subagents |
| Codex trust | project `.codex/` layers load only in a trusted project | learn.chatgpt.com/docs/config-file/config-basic |
| Codex effort | "such as `low`, `medium`, `high`, `xhigh`, `max`, or `ultra`. Available levels depend on the model and client" | config reference |
| Codex overrides | no environment variable for model or effort is documented; nothing is documented to override an agent file's values | environment-variables and subagents pages |
| Codex prompts | custom prompts are deprecated and live only in `~/.codex/prompts/` | learn.chatgpt.com/docs/custom-prompts |
| OpenSpec skills for Claude Code | `openspec init --tools claude --scope project` (2.2.0) writes its skills to `.agents/skills/<name>/` and links each from `.claude/skills/<name>`; `init`, `doctor` and `update` leave both trees byte-identical | local, `tests/contract/test_installer_real_openspec.py` |

## Goals / Non-Goals

**Goals:**

- One comparison function decides the state of every managed file; `init`, `update`, `update --check`, `doctor` and the preflight of `run start` all use it, so they cannot disagree about whether the installation is synchronized.
- The installer knows nothing about particular skills: the bundle index is its only input, and tests replace the bundle.
- A file is written or removed only when the manifest and the digests prove that Sinsekvo owns it and the user did not change it.
- Every statement about model and effort is either a rendered request or a detected override; nothing is reported as verified.

**Non-Goals:**

- The content of the six skills and of the command wrappers, and any real agent session (item 006). The bundle of this change lists the five subagent templates and no skill.
- Verifying Codex in a real session. The Codex adapter follows the documentation and is marked unverified until item 006 or the roadmap's `support-codex`.
- Taking ownership of a managed file (a user-maintained variant of a skill) and a forced overwrite. A conflict is resolved by restoring or removing the file.
- Reading the effective model or effort of a worker. `CLAUDE_EFFORT` makes the effort observable inside a worker's Bash call; using it is item 006.

## Decisions

### D1. Module layout

```
src/sinsekvo/
  resources/
    index.json                     the bundle index
    templates/agents/<worker>.md   five subagent templates
    __init__.py                    + resource_root()
  installer/
    bundle.py      Bundle, the index models, load_bundle(root, package_version), packaged_bundle()
    manifest.py    Manifest, ManifestEntry, load_manifest, serialize_manifest
    sync.py        desired files, classification, SyncPlan, apply_plan
    initialize.py  + tools, asset installation, extended InitResult
    update.py      update and its check form, UpdateResult
    legacy.py      legacy verify migration, legacy plan report
  agents/
    router.py        + adapter_routes, Codex routes from codex.models
    capabilities.py  effort support by model, model and provider pairing
    overrides.py     HostEnvironment, Claude Code settings sources, detected overrides
    adapters/
      __init__.py    Adapter protocol, ADAPTERS, tool names
      claude_code.py paths, definition renderer, restart advice
      codex.py       paths, TOML renderer, restart advice
  diagnostics/
    assets.py      the asset, routing and host checks
    checks.py      registers them in default_checks()
```

This is the layout of specification section 15 plus `bundle.py`, `sync.py`, `legacy.py`, `overrides.py` and `diagnostics/assets.py`, which keep each module to one concern. `installer/sync.py` is the only module that deletes a file.

### D2. Bundle index

`resources/index.json`:

```json
{
  "schemaVersion": 1,
  "skills": [{"name": "sinsekvo-verify", "version": "1", "files": ["SKILL.md"]}],
  "agents": [{"name": "sinsekvo-verify", "stage": "verify", "version": "1",
              "template": "templates/agents/sinsekvo-verify.md"}],
  "commands": [{"workflow": "explore", "version": "1", "template": "templates/commands/explore.md"}]
}
```

- A skill's files are read from `skills/<name>/<file>` below the bundle root; `files` are relative paths inside the skill's directory. Templates are paths relative to the bundle root.
- Names and workflows are slugs (a new `IdentifierKind.ASSET`, 64 characters); `stage` is one of the five stages; a version is 1 to 32 printable characters without whitespace; every path passes `validate_relative_path`. Duplicate names per kind, a missing file and an unsupported `schemaVersion` raise `IncompatibleEnvironmentError` with the code `bundle.invalid`: a broken bundle is a broken installation of the package, not user input.
- `load_bundle(root: Traversable, package_version: str) -> Bundle` reads the index and every listed file into memory. `packaged_bundle()` calls it with `importlib.resources.files("sinsekvo.resources")` and `sinsekvo.__version__`. A `pathlib.Path` is a `Traversable`, so a test writes a bundle into a temporary directory and loads it the same way.
- The commands take the bundle from `packaged_bundle()`; the functions below them take a `Bundle` argument. Tests that simulate a release replace `packaged_bundle` (one seam, `monkeypatch`) and drive the commands in process with `invoke_cli`. No environment variable selects a bundle, so a real installation cannot be pointed at foreign assets.
- The bundle of this change: five `agents`, empty `skills` and `commands`. A wrapper for a skill that does not exist yet would be a placeholder, so item 006 adds skills and wrappers together.

Alternative considered: no index, discover assets by walking the resource tree. Rejected: versions and the stage of a template need a declaration anyway, and an explicit list makes "what this release contains" testable against the wheel.

### D3. Asset versions

Each asset has its own version in the index. Versions are labels for people and for provenance; whether a file is replaced is decided by digests alone, so a content change that forgot its version bump is still installed, and the manifest digest still changes. A unit test checks that the index of the real bundle lists exactly the five workers of `agents/router.py::WORKERS` with their stages.

Alternative considered: the package version as the version of every asset. Rejected: provenance would then name every skill as changed on each upgrade and could not show which one changed.

### D4. Manifest

```json
{
  "schemaVersion": 1,
  "packageVersion": "0.1.0",
  "configDigest": "sha256:...",
  "adapters": ["claude-code"],
  "assets": [
    {"adapter": "claude-code", "kind": "agent", "name": "sinsekvo-openspec-apply", "version": "1",
     "path": ".claude/agents/sinsekvo-openspec-apply.md", "digest": "sha256:..."}
  ]
}
```

- One entry per file; a skill with three files has three entries with the same name and version. Models are strict camelCase records like the runtime records. Serialization: members in declaration order, `adapters` sorted, `assets` sorted by path, `json.dumps(indent=2)` and a final newline. No timestamp. The file is written with `atomic_write_bytes` only when its bytes would change.
- `configDigest` is the full configuration digest, the value `doctor` reports, so it can be compared by eye. The consequence is accepted: any change of a resolved configuration value makes the installation unsynchronized until `update` has run, which is what specification section 12 prescribes ("After editing the YAML, run `sinsekvo update`"), and it gives one invariant instead of a second notion of "relevant" configuration.
- Validation on load (`assets.manifest_invalid`, exit code 4): schema, known adapters, unique paths, and each path must pass `validate_relative_path` and lie below the directory its adapter manages for that kind (D5). A tampered manifest can therefore never make `update` remove or overwrite a file outside those directories.
- The manifest is version-controlled project data, like plans; it is not in `sinsekvo/.runtime/`.
- Every path in the manifest and in the bundle index must also be in canonical form (`str(PurePosixPath(path)) == path`): no `.` component, no empty or trailing component. Found in review: `.claude/agents/./sinsekvo-verify.md` named the same file as the required definition, so the comparison recorded the file and then removed it as obsolete. A non-canonical path is rejected with `assets.manifest_invalid` or `bundle.invalid` before anything is read or written. Case-insensitive file systems can still alias two spellings; every path Sinsekvo generates is lower case.

### D5. Adapters

```python
class Adapter(Protocol):
    name: str                 # "claude-code" | "codex", the value of agent.provider
    tool: str                 # "claude" | "codex", the value of --tools
    directories: Mapping[AssetKind, str]   # managed directory per kind
    def skill_path(self, skill: str, file: str) -> str
    def agent_path(self, worker: str) -> str
    def command_path(self, workflow: str) -> str | None
    def render_agent(self, template: AgentTemplate, route: StageRoute) -> bytes
    def restart_advice(self, changed_kinds: Set[AssetKind]) -> RestartAdvice
```

| | Claude Code | Codex |
| --- | --- | --- |
| skills | `.claude/skills/<name>/<file>` | `.agents/skills/<name>/<file>` |
| definitions | `.claude/agents/<worker>.md` | `.codex/agents/<worker>.toml` |
| command wrappers | `.claude/commands/sinsekvo/<workflow>.md` | none (`$<skill-name>` is the invocation) |

`ADAPTERS` maps both names; `--tools` is parsed against the `tool` values. Each adapter installs its own copy of a skill. Claude Code documents no discovery of `.agents/skills`, so a shared copy is not relied on, even though `openspec/workflows.py` keeps searching that directory for OpenSpec's own skills.

### D6. Claude Code definitions

A template is a Markdown file whose frontmatter holds only `description`; the rest is the instructions. `render_agent` writes:

```markdown
---
# Generated by Sinsekvo from sinsekvo/config.yaml. Do not edit: change the configuration and run `sinsekvo update`.
name: sinsekvo-openspec-explore
description: Explore one approved Sinsekvo item using the installed OpenSpec explore workflow.
model: fable
effort: high
---

<instructions>
```

Each of the four values is emitted with `yaml.safe_dump` of a one-key mapping (block style, unlimited width, Unicode allowed), in that fixed order, so any accepted model identifier is quoted correctly and the bytes are deterministic. The comment is inside the frontmatter, where it is not part of the worker's prompt. Templates are parsed with the frontmatter splitter that `openspec/workflows.py` already has, moved to a shared helper.

### D7. Codex definitions

```toml
# Generated by Sinsekvo from sinsekvo/config.yaml. Do not edit: change the configuration and run `sinsekvo update`.
name = "sinsekvo-openspec-explore"
description = "..."
model = "gpt-6.2-sol"
model_reasoning_effort = "high"
developer_instructions = """
...
"""
```

The renderer writes TOML itself: basic strings with `\\`, `\"` and control characters escaped, and a multi-line basic string for the instructions in which every `"` and `\` is escaped. Tests parse the output with `tomllib` and compare values. `model_reasoning_effort` is always written, because Codex keeps a previously resolved effort when a file sets only `model`. The worker names keep their hyphens; Codex documents the name as a free string and its examples use underscores, which is a risk item 006 checks.

### D8. Codex mapping in `config.yaml`

```yaml
codex:
  models:
    explore: {model: gpt-6.2-sol, effort: high}
    propose: {model: gpt-6.2-sol, effort: high}
    apply:   {model: gpt-6.1-terra, effort: medium}
    verify:  {model: gpt-6.2-sol, effort: high}
    archive: {model: gpt-6.1-terra, effort: medium}
```

- `SinsekvoConfig.codex: CodexSettings | None = None`; `CodexSettings.models: dict[StageName, CodexStageModel]`; `CodexStageModel` has `model: ModelId` and `effort: ModelId` (a non-empty token without whitespace). The effort is not a closed list because Codex's levels depend on the model and client. The template is unchanged and still equals the specification's example; an absent section is not a default value, it is the absence the specification requires ("default Claude model aliases cannot be reused").
- The model identifiers above illustrate the documented naming pattern only; Sinsekvo ships and recommends none.
- Why a separate section instead of item 001's rule (explicit values in `openspec.models` when the provider is `codex`): with `--tools claude,codex` both adapters render from one configuration, and one `openspec.models` cannot hold a Claude and a Codex model per stage. `agent.provider` keeps its meaning: the host that executes runs.
- A stage is unmapped when it has no entry or its model is a Claude alias or starts with `claude-` (`is_claude_alias`). The error code stays `routing.codex_models_missing`; its remediation now names `codex.models`.
- `config_digest` dumps the resolved model as before; `codex` appears as `null` when absent. Digests of existing configurations change, which is acceptable because no release exists and no digest is pinned in a test.
- `LoadedConfig` gains `defaulted: tuple[str, ...]`: the dotted leaf keys of the bundled defaults that the user's file omits, sorted. `update` reports them as `defaultedSettings`.

### D9. Routing

- `adapter_routes(loaded, adapter_name) -> dict[Stage, StageRoute]`: for `claude-code` from `openspec.models` and `verification`; for `codex` from `codex.models`, raising `routing.codex_models_missing` with the unmapped stages.
- `resolve_routes(loaded)` becomes `adapter_routes(loaded, loaded.config.agent.provider)`. `explicit_stage_models` is no longer needed by the router and is removed with its tests.
- `codex_unmapped_stages(loaded) -> tuple[str, ...]` serves the comparison and the doctor without an exception.

### D10. Comparison

`plan_sync(root, bundle, loaded, adapters, manifest) -> SyncPlan` is pure: it reads files and writes nothing.

Desired files per selected adapter: every skill file and command wrapper (bundled bytes), and every definition (rendered bytes). For Codex with unmapped stages no definition is desired, the recorded Codex definitions are kept as they are, and the plan carries the blocker `routing.codex_models_missing`.

| Recorded | Required | File in the repository | State | Action |
| --- | --- | --- | --- | --- |
| yes | yes | recorded digest, equals expected, entry unchanged | `current` | none |
| yes | yes | equals expected, but digest or version of the entry differ | `unrecorded` | `record` |
| no | yes | equals expected | `unrecorded` | `record` |
| any | yes | absent | `missing` | `install` |
| yes | yes | recorded digest, differs from expected (skill, wrapper) | `outdated` | `replace` |
| yes | yes | recorded digest, differs from expected (definition) | `stale` | `render` |
| yes | yes | neither recorded digest nor expected | `modified` | conflict |
| no | yes | present, differs from expected | `foreign` | conflict |
| yes | no | recorded digest | `obsolete` | `remove` |
| yes | no | absent | `obsolete` | `forget` (entry only) |
| yes | no | differs from recorded digest | `modified` | conflict |
| any | any | symbolic link or not a regular file | `foreign` | conflict |

`SyncPlan` holds the items, the conflicts, the blockers, the manifest that applying the safe actions produces, and `synchronized`: no action, no conflict, no blocker, and the produced manifest equals the stored bytes. That last clause covers a changed `packageVersion`, `configDigest` or adapter selection without any file difference; `update` then rewrites only the manifest (action `manifest`).

### D11. Applying a plan

`apply_plan(root, plan)` performs the safe actions and then writes the manifest:

1. Each target path goes through `resolve_within`; parent directories are created; files are written with `atomic_write_bytes`.
2. `remove` unlinks the file, then removes empty parents up to, but not including, the adapter's managed directory.
3. The manifest is written last, atomically, and only if its bytes differ.

A crash between steps leaves files that already equal the expected content (`unrecorded` on the next run) or removed files whose entry remains (`forget`), so the next run converges without a conflict. No intent record is needed.

### D12. `init`

`initialize(start, home, tools=None, *, bundle, at)`:

1. Repository root, `--tools` parsing (`init.unknown_tool`, exit code 2 for an unknown, repeated or empty value), the existing path conflict checks and configuration loading.
2. A legacy verify override stops with `config.legacy_verify` (exit code 3): definitions must not be rendered from a configuration whose intent is ambiguous.
3. The existing OpenSpec precondition.
4. Load the manifest if present. Adapters: the `--tools` set if given, else the manifest's, else `claude-code`. `--tools` is the exact selection: files of an adapter that is no longer selected are obsolete (D10). This is the way out for a user who selected Codex by mistake and is blocked by the missing mappings.
5. `plan_sync`. Any conflict stops with `assets.conflict` (exit code 3) before anything is created: `init` is all or nothing.
6. Create directories, configuration and the `.gitignore` entry as before.
7. If the plan has an action: acquire the `command` lock (D14), plan again under it, apply, release. A plan without an action takes no lock and writes nothing, so a second `init` is a no-op even during a run.
8. `InitResult` gains `adapters`, `manifestPath`, `assets` (action, adapter, kind, name, version, path), `sessionRestart` and warnings for unmapped Codex stages. Next steps stay `sinsekvo doctor`.

`init` on an initialized repository is therefore `update` with the all-or-nothing rule and an optional change of adapters.

### D13. `update`

`update(start, home, *, check, migrate_legacy_verify, take_over_lock, bundle, at) -> UpdateResult`:

1. Root; `sinsekvo/.runtime/` must exist (`project.not_initialized`, exit code 4). Load the configuration (exit code 2 when invalid).
2. Legacy verify override (D15).
3. Load the manifest (`assets.manifest_missing`, `assets.manifest_invalid`; exit code 4).
4. `--check`: `plan_sync`, report, exit code 0 when synchronized, else 3. No lock, no write. `--check` with `--migrate-legacy-verify` is invalid input (exit code 2).
5. Otherwise: `plan_sync` without the lock; if the plan has an action or a migration is requested, acquire the lock, migrate if requested, plan again under the lock, `apply_plan`, release. A plan without an action takes no lock and writes nothing, like `init` (D12 step 7): taking the lock creates and removes a file in `sinsekvo/.runtime/`, which would change that directory on every no-op run, and the specification requires the lock only "while it changes files". A no-op `update` still refuses active execution, as the repository-lock spec requires for every `update`: it reads the lock without writing and judges its owner with `classify_owner`, so a live owner gives `lock.held` and an ambiguous one `lock.ownership_ambiguous` unless `--take-over-lock` names it. A no-op `init` stays a no-op during a run (D12). Conflicts and blockers do not stop the safe actions (AC-35 needs removal and conflict report in one run).
6. Report. Exit code 3 with the code `assets.conflict` when a conflict remains, or `routing.codex_models_missing` when only that blocker remains; the report is printed first, as `doctor` and `run recover` do with their non-zero exits.

`UpdateResult.to_json()`: `check`, `synchronized`, `adapters`, `packageVersion`, `installedPackageVersion` (the manifest's value before the run), `configDigest`, `actions` (action, adapter, kind, name, path, `fromVersion`, `toVersion`), `conflicts` (path, state, message, remediation), `blockers`, `legacyPlans`, `defaultedSettings`, `migrated` and `sessionRestart`.

A non-zero exit for `--check` on an outdated installation follows the convention of `--check` flags (`ruff format --check`); exit code 3 is "failed gate" in the exit code catalog.

### D14. Lock

- `LockRecord.plan_id` becomes `str | None`; `_new_record` validates it only when given; `describe_holder` writes "`sinsekvo update`" without a plan; `conflict_error` keeps `<plan-id>` in its remediation when the lock names none.
- `init` and `update` use `acquire_or_take_over(kind="command", plan_id=None, command=...)`. A live owner gives `lock.held`, an ambiguous one `lock.ownership_ambiguous` (both exit code 5); an inactive lock is taken over. Taking over is required because a killed `update` in a repository without plans could otherwise never be cleared (`run recover` needs a plan). Taking over the lock of an interrupted run is safe: `update` does not touch the state, and `run start` already continues a plan whose state names a run without a lock ("Lock removed by hand", item 004).
- `update --take-over-lock <lock-id>` passes through to `acquire_or_take_over`. `init` has no such option; its message names `update` or `run recover`.
- "Actively executing" is therefore defined by the lock, not by `status: running` in a state file: a paused plan and an interrupted run do not block an update, and their next `run start` needs the provenance acknowledgement because the manifest changed.

### D15. Legacy verify override

`installer/legacy.py::migrate_verify_override(path)` works on the raw YAML mapping:

1. Without `--migrate-legacy-verify`, `update` (also `--check`) and `init` raise `config.legacy_verify` (exit code 3) naming the option. Nothing is written.
2. With it, for `model` and `effort` separately: a legacy value moves to `verification` when `verification` does not set that key or sets the same value; a different explicit value raises `config.legacy_verify_conflict` naming both. The legacy key is deleted. The result is validated with `resolve_config` before anything is written.
3. The file is rewritten with `yaml.safe_dump(sort_keys=False)` through `atomic_write_bytes`. Key order and values are kept; comments are not, because PyYAML does not carry them. The option's help text and the report say so. This is the only path on which Sinsekvo rewrites `config.yaml`.

Alternative considered: keep the manual migration of item 001 only. Rejected: the item requires a migration "with explicit acknowledgement". A comment-preserving YAML library would add a dependency for one rarely used path.

### D16. Legacy plans

`installer/legacy.py::legacy_plans(layout)` lists each directory under `sinsekvo/plans/`, reports `json-plan` when `has_json_plan` is true and `markdown-without-checkboxes` when `parse_plan` yields `plan.legacy.no_completion_markers`. It reads only `plan.md`, starts no program and writes nothing. `update` prints one warning per plan on stderr and lists them in `legacyPlans`. They do not change the exit code: such a plan already fails `plan validate` and cannot run.

### D17. Restart advice

`sessionRestart` is a list with one entry per adapter: `adapter`, `restart` (`not-needed`, `if-not-detected` or `required`) and `message`.

| Adapter | Changed kinds | `restart` |
| --- | --- | --- |
| any | none | `not-needed` |
| Claude Code | skills, definitions | `if-not-detected` (picked up by a running session; `/reload-skills` or a restart otherwise) |
| Claude Code | command wrappers | `required` (reload of command files is not documented) |
| Codex | skills only | `if-not-detected` |
| Codex | definitions | `required`, and the project must be trusted |

### D18. Doctor checks

Registered in `default_checks()` after the existing ones:

| Check | Requires | Reports |
| --- | --- | --- |
| `routing.capabilities` | `routing.stages` | D19 |
| `routing.codex` | `config.valid` | unmapped stages when the manifest lists the Codex adapter and the provider is not `codex`. For the provider `codex`, `routing.stages` already fails with the same code, so nothing is reported twice |
| `assets.manifest` | `project.layout`, `config.valid` | missing manifest (advice: `sinsekvo init`), invalid manifest, provider whose adapter is not installed. Stores the `SyncPlan` in the context |
| `assets.files` | `assets.manifest` | `missing`, `outdated`, `obsolete` and `unrecorded` skills and wrappers, and a manifest whose package version, configuration digest or adapters differ |
| `assets.definitions` | `assets.manifest` | `missing`, `stale` and `unrecorded` definitions |
| `assets.conflicts` | `assets.manifest` | `modified` and `foreign` files |
| `host.overrides` | `routing.stages` | D20 |

A provider without an installed adapter fails `assets.manifest`, so the three file checks are skipped for that run: the selection itself is wrong, and `sinsekvo init --tools` fixes it first. All asset findings are errors for both purposes, because preflight must refuse exactly what `update --check` reports. `DoctorContext` gains `bundle`, `host` and `sync`; `run_doctor(start, home, purpose, *, bundle=None, host=None)` fills the defaults (`packaged_bundle()`, the real environment).

New facts in the report: `assets` (`manifest`, `packageVersion`, `installedPackageVersion`, `configDigest`, `adapters`, `files` with adapter, kind, name, path, `installedVersion`, `bundledVersion` and `state`) and `host` (`provider`, `effectiveSettings: "not-observable"`, `sources`, `overrides`). `doctor` stays read-only.

A locally modified managed file blocks execution. The alternative, a warning, would let a run execute instructions that differ from the manifest while the run record names the manifest's versions; one invariant (synchronized or not) keeps provenance honest and keeps `update --check`, `doctor` and preflight in agreement.

### D19. Capabilities

`agents/capabilities.py` holds what the documentation states, dated in a comment, and nothing inferred:

- Claude Code: a stage model `inherit` or `default` is an error (the stage would run on the orchestrator's model, which specification section 4.1 forbids). A model that is not in `sonnet`, `opus`, `haiku`, `fable` and does not contain `claude` is a warning (pairing not confirmed).
- Effort: an identifier containing `claude-opus-4-6` or `claude-sonnet-4-6` does not support `xhigh`: error, because the host would silently run `high`. Any other model produces no finding.
- Codex: no check beyond the mapping; its levels are not a closed list.

The table is a deny-list on purpose: an unknown model is never reported as supported or unsupported.

### D20. Override detection

`agents/overrides.py`:

- `HostEnvironment(environ, home, root, managed_files)`; the default takes `os.environ`, `Path.home()` and the documented managed path of the platform (`sys.platform`), including `managed-settings.d/*.json` in name order.
- Sources, each read independently: the process environment, then the managed, local (`.claude/settings.local.json`), project (`.claude/settings.json`) and user (`~/.claude/settings.json`) settings. From a settings file only `env` and `availableModels` are read. A missing file is not a finding; an unreadable or malformed one is a warning.
- Rules, applied to each source on its own (precedence between files is not modelled; a conflicting value in any source is reported with that source):

| Setting | Condition | Result |
| --- | --- | --- |
| `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` | value is `1`, `true`, `yes` or `on` (case-insensitive) | conflict for all stages |
| `CLAUDE_CODE_EFFORT_LEVEL` | set; some stage's effort differs | conflict for those stages; no conflict when all are equal |
| `availableModels` | non-empty list that does not permit a stage's model | conflict for those stages |
| `ANTHROPIC_DEFAULT_<ALIAS>_MODEL` | a stage requests that alias | information; error if D19 knows the pinned model lacks the stage's effort |

- A list permits a model when it contains the model, or the model is an alias `a` and an entry starts with `claude-<a>-`, or an entry is an alias `e` and the model starts with `claude-<e>-` (the same alias rule as `provenance.model_matches`). An empty list is ignored, because its meaning is not documented.
- Not reported, with the reason: `CLAUDE_CODE_SUBAGENT_MODEL` and `CLAUDE_CODE_SUBAGENT_EFFORT` (defaults for definitions without a value; ours always have one); the session's `model`, `effortLevel` and `modelSettings` (the frontmatter effort overrides the session level); `CLAUDE_CODE_DISABLE_THINKING` and `MAX_THINKING_TOKENS` (no documented effect on model or effort level).
- For the provider `codex` the check reports one information finding: overrides cannot be detected and the requested settings are not verified.

### D21. Provenance

- `RunRecord.skill_versions: dict[str, str]` (`skillVersions`), required like the other members added before a release. `ProvenanceSnapshot` gains the same member; the header becomes `sinsekvo provenance v2`.
- `current_snapshot` loads the manifest and takes the name and version of every `skill` entry of the provider's adapter (a skill's files share one version); an absent or invalid manifest gives an empty mapping, which preflight has already refused for a non-terminal start.
- `snapshot_differences` adds one line per differing skill: `skill <name>: <old or none> -> <new or none>`.
- `run.started` event data, `StartResult.to_json()` and `reconcile/rebuild.py` carry `skillVersions`.
- `skillVersions` is required in a run record without a new state schema version, like `assetsDigest` before it (item 004): no release exists, so no persisted state needs it to be optional. A state written by an earlier development build without the member is rejected as invalid; the event replay of `reconcile/rebuild.py` reads such events with an empty mapping.
- The version is recorded per run, not per attempt: every attempt names its run, and a run cannot start under changed versions without closing open attempts (item 004).

### D22. Subagent templates

Five files in `resources/templates/agents/`, each with a `description` and instructions that: name the installed OpenSpec skill to locate and follow (`openspec-explore`, `openspec-propose`, `openspec-apply-change`, `openspec-archive-change`) or the `sinsekvo-verify` skill; state the role limit of specification section 4.3 (Explore edits nothing and creates no change; Propose writes only its owned proposal artifacts; Apply edits source and tests within scope; Verify changes neither application code nor OpenSpec artifacts; Archive performs only the owned archive and the expected spec merge); require the worker to obey the host's permissions, report material decisions instead of expanding scope, and return references to persisted evidence. The explore and verify descriptions are the specification's examples. The templates name no model, no effort and no `sinsekvo` command; item 006 may extend them and tests every command they name.

### D23. Exit and error codes

| Code | Exit | Raised by |
| --- | --- | --- |
| `init.unknown_tool` | 2 | `init --tools` |
| `assets.conflict` | 3 | `init` (nothing changed), `update` (safe actions applied) |
| `assets.manifest_missing` | 4 | `update` |
| `assets.manifest_invalid` | 4 | `init`, `update`; a finding in `doctor` |
| `bundle.invalid` | 4 | loading a bundle |
| `config.legacy_verify` | 3 | `init`, `update` |
| `config.legacy_verify_conflict` | 3 | `update --migrate-legacy-verify` |
| `routing.codex_models_missing` | 2 from routing as before; 3 as the exit of `update` | router, `update` |
| `project.not_initialized` | 4 | `update` (existing code) |
| `lock.held`, `lock.ownership_ambiguous` | 5 | `init`, `update` (existing codes) |

### D24. Tests

- `tests/fixtures/bundles.py`: `write_bundle(directory, *, package_version, skills, agents, commands) -> Bundle` builds a bundle on disk and loads it with `load_bundle`; `default_agents()` returns five minimal templates; `use_bundle(monkeypatch, bundle)` replaces `packaged_bundle`. Synthetic releases: `v1` (skills `sinsekvo-apply`, `sinsekvo-verify`, `sinsekvo-resume`, wrappers `apply` and `resume`, a sixth template `sinsekvo-openspec-verify`), `v2` (changed `sinsekvo-apply`, new `sinsekvo-status`, without the resume and verify leftovers).
- `tests/fixtures/host.py`: an autouse fixture removes the override variables of D20 from the environment, so a developer's own session settings cannot fail the suite; in-process tests pass a `HostEnvironment` with a temporary managed file.
- Unit: bundle loading and each rejection; manifest round trip, ordering and each rejection; both renderers (YAML and TOML round trips, quoting, determinism); every row of the D10 table; `apply_plan` including empty-directory removal and the symlink cases; the capability table; every row of the D20 table and the permit rule; `defaulted`; the Codex schema; lock record without a plan.
- Integration, in process with synthetic bundles: package upgrade preserving configuration, plans, archive and runtime state (AC-20); modified asset conflict (AC-21); obsolete removal with a modified copy (AC-35); interrupted apply converging; both adapters; Codex without and with mappings (AC-28); legacy override and legacy plans; update during a live, an interrupted and an ambiguous lock (AC-25); `--check` and the repeated update compared with `tests/fixtures/snapshots.py` (AC-26).
- Integration through `run_cli` with the real bundle: fresh `init`, second `init` with an unchanged tree and modification times, OpenSpec and user-written assets untouched (AC-01, AC-19); stale definitions refused by `doctor` and `run start` until `update` (AC-22); a conflicting override and an unsupported effort refused, and `doctor --json` members (AC-24); no upstream verify skill and independent verification routing (AC-36, AC-37); skill versions in the run record and the acknowledgement on a changed version (with a replaced bundle, in process).
- Packaging: the wheel and the sdist contain `index.json` and every listed file.

### D25. Existing behavior and tests that change

- `tests/integration/test_init*.py`: summaries gain members; the "skill directories are never modified" test becomes "OpenSpec skills and user-written assets are untouched"; the command set gains `update`; the unknown command example becomes `resume`.
- `tests/unit/test_router.py`, `tests/integration/test_doctor_checks.py`: Codex tests move to `codex.models`; `explicit_stage_models` tests are removed with the member.
- `tests/integration/test_run_start_recovery.py::test_asset_manifest_digest`: the manifest now always exists; the test changes the installation through `update` with a replaced bundle instead of writing the file by hand.
- Tests that change a stage model between runs (`provenance.changed`) run `sinsekvo update` before the next `run start`, because preflight now refuses stale definitions first.
- Fixtures that build a `RunRecord` or a `LockRecord` gain the new members.
- `initialized_repo` keeps working unchanged: `initialize` installs the Claude Code adapter by default, so every existing execution test runs against a synchronized installation.
- The configuration helpers `configure` (`tests/fixtures/agent.py`) and `set_config` (`tests/fixtures/config_edit.py`) run `update` in process after they edit `config.yaml`, as a user does, because any configuration change makes the installation unsynchronized (D4). The three tests that edit the configuration during a run to provoke `config.changed_during_run` pass `sync=False`; `update` would be refused there, because the run holds the lock.
- A failed lock acquisition creates and removes a temporary file in `sinsekvo/.runtime/`, so refusal tests compare file contents (`content_snapshot`) where the specification requires byte-identical files, and full snapshots with modification times where it requires that nothing was written.

No assertion is weakened; each of these tests keeps checking its original behavior under the new precondition.

### D26. `CLAUDE.md`

Add an "Installer conventions" section: the bundle index is the only description of assets; `plan_sync` is the only comparison and `apply_plan` in `installer/sync.py` the only code that writes or deletes a managed file; a manifest path is validated against its adapter's directories before use; defaults for Codex never exist; a new host override or capability rule needs its documentation source in `agents/overrides.py` or `capabilities.py` and a test; the manifest carries no timestamp. Correct the execution conventions where they say that nothing but the plan archive moves or removes files.

## Risks / Trade-offs

- [The Codex adapter is built from documentation without an installed Codex, and its documentation host changed] → The adapter is small, its paths and keys are in one module, the report says the requested settings are not verified, and item 006 either passes a real session or documents Codex as unsupported.
- [Hyphenated worker names may not be accepted by Codex] → Checked in item 006; a rename would be a change of `WORKERS` for that adapter only.
- [The capability table and the override rules go stale as Claude Code changes] → Both are deny-lists with dated sources: an unknown model or setting produces no finding, so staleness loses detections but never blocks a valid setup or claims verification.
- [Settings precedence is not modelled, so an override that a higher-precedence file neutralizes is still reported] → Conservative by design; the finding names its source, and removing the value there resolves it.
- [Managed settings of the machine that runs the test suite could restrict models and fail subprocess tests] → In-process tests inject the host environment; the suite documents that subprocess tests assume no restricting managed settings. No environment variable is added to redirect the managed path, because it would also hide real policies from `doctor`.
- [Any configuration change requires `update` before the next run, even one that renders identical definitions] → One extra command with an exact message, in exchange for a single definition of "synchronized".
- [A locally modified managed file blocks execution; there is no way to keep a customized skill] → Deliberate for the MVP; the conflict message states the two resolutions. Ownership transfer can be added later without changing the manifest format.
- [`--migrate-legacy-verify` drops comments from `config.yaml`] → Stated in the help text and the report; the migration runs only on request.
- [A forgotten version bump leaves a version label unchanged for changed content] → Digests still drive installation and provenance; only the label is less informative.
- [`update` takes over the lock of an interrupted run without ending that run in the state] → `run start` already handles a state that names a run without a lock; `update` never writes a state.

## Migration Plan

No release exists, so there is no data to migrate. A repository initialized by an earlier development version has the layout and no manifest: `sinsekvo init` installs the assets and writes it. A development configuration that used the provider `codex` with models in `openspec.models` must move them to `codex.models`; `doctor` names the missing mappings. Rollback is reverting the commit; the files `init` wrote are listed in the manifest.

## Open Questions

None that changes the specs or the tasks. Whether the Apply skill passes `CLAUDE_EFFORT` as `--observed-effort` is decided in item 006.

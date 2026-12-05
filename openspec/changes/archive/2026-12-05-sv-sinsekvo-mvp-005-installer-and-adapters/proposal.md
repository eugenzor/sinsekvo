# Proposal

## Why

`sinsekvo init` creates the project layout and the configuration, but nothing an agent can use: no skill, no subagent definition and no record of what was installed. The routing in `sinsekvo/config.yaml` is therefore never rendered for a host, `run start` cannot tell whether the definitions an agent would load match the approved configuration, and a package upgrade has no way to reach a repository. Specification sections 3.1.1, 3.1.2, 4.3, 12 and 14 require all of this. This change is item 005 of `plan.md` and delivers the installer, the two agent adapters, `update`, and the doctor checks that gate execution on a synchronized installation.

## What Changes

- Add a versioned asset bundle inside the package: an index that lists every skill, subagent template and command wrapper of the release with its version, read through `importlib.resources`. The installer installs whatever the index lists. The five subagent templates are delivered now; the six skills and their command wrappers are added to the same bundle by item 006.
- Add the manifest `sinsekvo/.installation.json`: the installed adapters, the package version, the configuration digest used for rendering, and for every managed file its adapter, kind, name, version, path and SHA-256 digest. It is byte-stable while nothing changes.
- Add the Claude Code adapter: skills under `.claude/skills/<name>/`, the five subagent definitions rendered from the configuration into `.claude/agents/` with explicit `name`, `description`, `model` and `effort` frontmatter, and command wrappers under `.claude/commands/sinsekvo/`, which Claude Code invokes as `/sinsekvo:<workflow>`.
- Add the Codex adapter: skills under `.agents/skills/<name>/` and the five definitions as `.codex/agents/<worker>.toml`, rendered only from an explicit Codex mapping.
- **BREAKING** (for unreleased behavior): Codex models are configured in a new `codex.models` section of `config.yaml`, one `model` and `effort` per stage. They are no longer taken from `openspec.models` and `verification`, so both adapters can be installed from one configuration. A Claude alias is never accepted there, and there are no defaults.
- Complete `sinsekvo init [--tools claude,codex]`: after the layout and the configuration it installs the bundle for the selected adapters, renders the definitions, writes the manifest and reports adapters, assets, the configuration path, the next steps and whether the host session must be restarted. Every conflict is reported before anything is created or replaced.
- Add `sinsekvo update [--check] [--migrate-legacy-verify] [--take-over-lock <lock-id>] [--json]` with every rule of section 3.1.2: it reads the adapters from the manifest, validates the configuration, compares checksums, installs and refreshes managed assets, removes obsolete ones only when their recorded digest still matches, reports locally modified and user-owned files as conflicts without touching them, renders the definitions again, reports settings resolved from defaults and legacy plans without rewriting anything, migrates a legacy `openspec.models.verify` entry only on explicit request, and is refused while a run holds the repository lock. `--check` is read-only. Nothing is fetched and the package is never upgraded.
- Extend `doctor` and, through the shared registry, the preflight of `run start`: a missing or unreadable manifest, a missing, outdated, stale, obsolete or locally modified managed asset, a provider without an installed adapter, missing Codex mappings, an effort that a known model does not support, a stage model that cannot be requested explicitly, and every model or effort override that Claude Code exposes through its environment and settings files are blocking findings. `doctor --json` adds the installed asset versions and the detected overrides. Settings the host does not expose are reported as not verified.
- The run record of `run start` gains the managed skill versions from the manifest, and a changed version on continuation needs `--acknowledge-provenance` like any other provenance change.

Not part of this change: the content of the six skills and real agent sessions (item 006); user documentation (item 007).

## Capabilities

### New Capabilities

- `asset-bundle`: the index of skills, subagent templates and command wrappers that a release carries, and how it is read from the installed package.
- `managed-assets`: the manifest, the ownership of installed files, the comparison of bundle, manifest and repository, conflicts, and the safety rules for writing and removing managed files.
- `claude-code-adapter`: where Claude Code assets are installed and how subagent definitions and command wrappers are rendered.
- `codex-adapter`: where Codex assets are installed and how its definitions are rendered from the explicit mapping.
- `project-update`: the `update` command and its `--check` form.

### Modified Capabilities

- `project-initialization`: `init` selects adapters, installs the bundle, renders the definitions and writes the manifest; its idempotence, conflict and summary requirements now cover managed assets, and it may write its own files into agent directories.
- `project-configuration`: the Codex mapping moves to `codex.models` with its own schema.
- `environment-diagnostics`: new checks for managed assets, stage capabilities, Codex mappings and host overrides, and new members of the structured output.
- `run-session`: the routing snapshot and the provenance comparison include the managed skill versions; preflight refuses an installation that is not synchronized.
- `repository-lock`: `init` and `update` join the common lock protocol, and a lock of a command that concerns no single plan records no plan.
- `package-distribution`: `update` is delivered, and the distributions carry the bundle index and the templates.

## Impact

- **Code**: new `src/sinsekvo/agents/adapters/` (`claude_code.py`, `codex.py`), `agents/capabilities.py` and `agents/overrides.py`; new `installer/bundle.py`, `manifest.py`, `sync.py`, `update.py` and `legacy.py`; new `diagnostics/assets.py`; changes in `installer/initialize.py`, `config.py`, `agents/router.py`, `diagnostics/checks.py` and `registry.py`, `execution/provenance.py` and `session.py`, `persistence/state.py` and `lock.py`, `reconcile/rebuild.py`, `resources/__init__.py` and `cli.py` (`init --tools`, the `update` command).
- **Package data**: `resources/index.json` and `resources/templates/agents/*.md`.
- **Repository files written by the tool**: `sinsekvo/.installation.json`, `.claude/skills/`, `.claude/agents/`, `.claude/commands/sinsekvo/`, `.agents/skills/`, `.codex/agents/`. `update` is the first command that deletes a file, and only a managed one whose digest matches the manifest.
- **Runtime records**: additive, schema versions unchanged because no release exists: run member `skillVersions`; lock `planId` may be null. The provenance digest framing changes to version 2.
- **Tests**: unit tests for the bundle, manifest, renderers, comparison, capability table and override detection; integration tests with synthetic bundles for releases, upgrades and removed assets; `run_cli` tests for `init`, `update`, `doctor` and `run start`. Existing tests that expect an empty installation, the old Codex schema or `update` as an unknown command change with the behavior.
- **Dependencies**: none added. TOML is read with `tomllib` in tests and written by the Codex renderer.
- **Later items**: 006 adds the six skills and the command wrappers to the bundle and verifies both adapters in real sessions; 007 documents `init`, `update` and the Codex mapping.

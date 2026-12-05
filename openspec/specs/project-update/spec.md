# project-update Specification

## Purpose

Defines `sinsekvo update`, which synchronizes the managed assets of an initialized repository with the bundle of the installed package and the active configuration, and its read-only `--check` form.

## Requirements

### Requirement: Update command
`sinsekvo update [--check] [--migrate-legacy-verify] [--take-over-lock <lock-id>] [--json]` SHALL synchronize the managed assets of the repository and report every action, every conflict, the adapters, the package and configuration digests, legacy findings and the restart advice. It exits with code 0 when the installation is synchronized afterwards and with code 3 when a conflict or a blocking finding remains; with `--json` the report is one JSON object in both cases.

#### Scenario: Structured report
- **WHEN** `sinsekvo update --json` refreshes two files
- **THEN** it exits with code 0 and stdout holds `schemaVersion`, `check` false, `synchronized` true, `adapters`, `packageVersion`, `configDigest`, an `actions` array naming for each file its action, adapter, kind, name, path and versions, an empty `conflicts` array, `legacyPlans`, `defaultedSettings` and `sessionRestart`

#### Scenario: Text report
- **WHEN** `sinsekvo update` is run without `--json`
- **THEN** stdout lists each action with its path, each conflict with its resolution, and the restart advice

#### Scenario: Codex mappings missing
- **WHEN** the manifest records the Codex adapter, `codex.models` lacks a stage, and `sinsekvo update` is run
- **THEN** every other asset is synchronized, no Codex definition is written, and it exits with code 3 and the code `routing.codex_models_missing`, naming the unmapped stages

### Requirement: Adapters come from the manifest
`update` SHALL act on exactly the adapters the manifest records and takes no adapter option. Without an initialized layout it exits with code 4 and the code `project.not_initialized`; with a layout but no manifest it exits with code 4 and the code `assets.manifest_missing`. Both advise `sinsekvo init` and change nothing.

#### Scenario: Both adapters initialized
- **WHEN** the repository was initialized with `--tools claude,codex` and `sinsekvo update` is run
- **THEN** the assets of both adapters are synchronized

#### Scenario: Not initialized
- **WHEN** `sinsekvo update` is run in an OpenSpec repository without `sinsekvo/`
- **THEN** it exits with code 4, advises `sinsekvo init`, and creates nothing

### Requirement: Configuration is validated and never rewritten
`update` SHALL load and validate `sinsekvo/config.yaml` before it changes anything and exit with code 2 on an invalid file or an unsupported schema version. Values the file omits resolve from the bundled defaults and are reported as `defaultedSettings`; the file itself MUST stay byte-identical, except for the migration the user requests with `--migrate-legacy-verify`.

#### Scenario: Customized configuration is preserved
- **WHEN** `config.yaml` sets Apply to `sonnet` and `low` with comments, and `sinsekvo update` is run after a package upgrade
- **THEN** the file is byte-identical and the Apply definition holds `sonnet` and `low`

#### Scenario: New optional setting
- **WHEN** `config.yaml` omits a setting that the bundled defaults define
- **THEN** the setting resolves from the defaults, its key is listed in `defaultedSettings`, and the file is unchanged

#### Scenario: Invalid configuration
- **WHEN** `config.yaml` contains an unknown key
- **THEN** `update` exits with code 2, names the key, and changes no file

### Requirement: Managed assets are synchronized
`update` SHALL install every `missing` file, replace every `outdated` file with the bundled content, record every `unrecorded` file, remove every `obsolete` file, and render every definition again from the active configuration, replacing each `stale` one. It then writes the manifest with the installed package version, the active configuration digest and the new versions and digests.

#### Scenario: Package upgrade
- **WHEN** a repository initialized from a bundle with skill version `1` is updated with a bundle that holds version `2` of that skill and one new skill
- **THEN** the skill file has the new bytes, the new skill is installed, the manifest records version `2` and the new package version, and `update --check` then exits with code 0

#### Scenario: Stage model changed
- **WHEN** the Apply model is changed in `config.yaml` and `sinsekvo update` is run
- **THEN** the Apply definition is rendered with the new model, the other definitions are unchanged, and the manifest records the new configuration digest

#### Scenario: Deleted managed file
- **WHEN** a managed definition was deleted and `sinsekvo update` is run
- **THEN** the definition is written again and reported as installed

### Requirement: Project data is preserved
`update` MUST NOT create, change or remove any file under `sinsekvo/plans/`, `sinsekvo/archive/` or `sinsekvo/.runtime/` other than the repository lock it holds while it runs, and MUST NOT change `.gitignore`.

#### Scenario: Plans, archives and runtime state
- **WHEN** the repository holds plans, an archived plan and the runtime state of a paused plan, and `sinsekvo update` installs a newer bundle
- **THEN** every file under those three directories is byte-identical afterwards and no lock file remains

### Requirement: Conflicts do not stop the safe actions
When some files are in conflict, `update` SHALL still perform every action on the other files, leave each conflicting file and its manifest entry untouched, list the conflicts on stderr and in the report, and exit with code 3 and the code `assets.conflict`.

#### Scenario: Modified skill next to an outdated one
- **WHEN** one managed skill file was edited by hand and another is outdated
- **THEN** the outdated file is replaced, the edited file keeps its bytes, and `update` exits with code 3 naming the edited path

#### Scenario: Obsolete files, one of them modified
- **WHEN** the manifest records two obsolete files and one was edited by hand
- **THEN** the unmodified one is removed, the edited one is kept and reported as a conflict, and `update` exits with code 3

### Requirement: Check form is read-only
`update --check` SHALL compute the same comparison and report the actions `update` would take and the conflicts, without creating, changing or removing any file and without acquiring the repository lock. It exits with code 0 when the installation is synchronized and with code 3 otherwise.

#### Scenario: Outdated installation
- **WHEN** the installed package is newer than the installation and `sinsekvo update --check` is run
- **THEN** it exits with code 3, lists the pending actions with `check` true and `synchronized` false, and every file in the repository has the same bytes and modification time as before

#### Scenario: Check during a run
- **WHEN** a run holds the repository lock and `sinsekvo update --check` is run
- **THEN** it reports the comparison and leaves the lock file byte-identical

### Requirement: Repeated update is idempotent
A second `update` over an unchanged bundle, configuration and repository SHALL perform no action and SHALL leave every file, including the manifest, with the same bytes and modification time.

#### Scenario: Second run
- **WHEN** `sinsekvo update` is run twice in a row
- **THEN** the second run reports no action, `synchronized` true, and no file was written

### Requirement: Update is refused during active execution
`update` SHALL hold a `command` lock while it changes files. When the repository lock is held by an owner that is alive or cannot be judged, `update` MUST exit with code 5 before it changes any file, naming the holder. A lock whose owner is conclusively gone is taken over, and the interrupted run keeps its records.

#### Scenario: Live run
- **WHEN** a run whose owner process is alive holds the lock and `sinsekvo update` is run with a newer bundle
- **THEN** it exits with code 5 and the code `lock.held`, and every managed file, the manifest, the lock and the runtime state are byte-identical

#### Scenario: Interrupted run
- **WHEN** the lock belongs to a run whose owner process no longer exists
- **THEN** `update` takes the lock over, synchronizes the assets and removes the lock, the plan's `state.json` is byte-identical, and the next `run start` needs `--acknowledge-provenance` because the manifest changed

#### Scenario: Ambiguous owner
- **WHEN** the lock's ownership cannot be established
- **THEN** `update` exits with code 5 and the code `lock.ownership_ambiguous`, and proceeds only with `--take-over-lock` naming that lock

### Requirement: Legacy verify override is migrated only on request
When `config.yaml` holds `openspec.models.verify`, `update` MUST exit with code 3 and the code `config.legacy_verify` without changing any file, naming `--migrate-legacy-verify`. With that option it moves the entry's `model` and `effort` to `verification` and deletes the entry, keeping every other value. When `verification` already sets a different value explicitly, it exits with code 3 and the code `config.legacy_verify_conflict` and writes nothing.

#### Scenario: Without acknowledgement
- **WHEN** `config.yaml` holds `openspec.models.verify` and `sinsekvo update` is run
- **THEN** it exits with code 3, the configuration and every managed file are byte-identical, and stderr names `--migrate-legacy-verify`

#### Scenario: Acknowledged migration
- **WHEN** the entry is `model: opus`, `effort: max`, `verification` sets neither, and `sinsekvo update --migrate-legacy-verify` is run
- **THEN** the configuration resolves verification to `opus` and `max`, holds no `openspec.models.verify`, keeps its checks and the other stage models, and the verify definition is rendered with `opus` and `max`

#### Scenario: Conflicting explicit value
- **WHEN** the entry says `opus` and `verification.model` is explicitly `sonnet`
- **THEN** `update --migrate-legacy-verify` exits with code 3, names both values, and the configuration is byte-identical

#### Scenario: Check form reports the override
- **WHEN** `sinsekvo update --check` is run on such a configuration
- **THEN** it exits with code 3, reports the legacy entry, and changes nothing

### Requirement: Legacy plans are reported, never rewritten
`update` SHALL report every plan under `sinsekvo/plans/` that is a JSON plan or a Markdown plan without completion checkboxes, with its plan ID and the format, and state that it needs an explicit conversion, review and new approval. It MUST NOT change any file of such a plan, and the finding does not change the exit code.

#### Scenario: JSON plan
- **WHEN** a plan directory holds `plan.json` and `sinsekvo update` is run
- **THEN** `legacyPlans` names the plan with the format `json-plan`, stderr carries a warning, and every file of the plan is byte-identical

#### Scenario: Markdown plan without checkboxes
- **WHEN** a plan's `plan.md` has no completion checkbox
- **THEN** `legacyPlans` names the plan with the format `markdown-without-checkboxes` and the file is byte-identical

### Requirement: Update works offline and never upgrades the package
`update` SHALL use only the bundle of the installed package. It MUST NOT make a network request, start a package manager, or change the installed package.

#### Scenario: Installed package is the only source
- **WHEN** `sinsekvo update` is run
- **THEN** it starts no other program and the installed package files are unchanged

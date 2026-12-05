# managed-assets Specification

## Purpose

Defines which files in a repository Sinsekvo owns, how the manifest records them, how the bundle, the manifest and the repository are compared, and the rules under which a managed file is written, replaced or removed.

## Requirements

### Requirement: Installation manifest
`sinsekvo/.installation.json` SHALL be one JSON object with `schemaVersion` 1, `packageVersion`, `configDigest` (the configuration digest the definitions were rendered from), `adapters` (the selected adapters) and `assets`. Each entry of `assets` describes one managed file with `adapter`, `kind` (`skill`, `agent` or `command`), `name`, `version`, `path` relative to the repository root and `digest` (`sha256:` and 64 hexadecimal digits of the file's bytes).

#### Scenario: Manifest after initialization
- **WHEN** `sinsekvo init` completes in a fresh OpenSpec repository
- **THEN** the manifest lists adapter `claude-code`, the installed package version, the configuration digest that `doctor` reports, and one entry per installed file whose digest equals the SHA-256 of that file

#### Scenario: Asset version
- **WHEN** a skill is installed from a bundle that lists it with version `3`
- **THEN** every manifest entry of that skill records version `3`

### Requirement: Manifest is byte-stable
The manifest SHALL contain no timestamp or other value that changes between two runs over the same bundle, configuration and adapters, and its members and entries SHALL be written in one fixed order. A run that changes no managed file and no recorded value MUST leave the manifest file untouched.

#### Scenario: Repeated run
- **WHEN** `sinsekvo update` is run twice without any change in between
- **THEN** the manifest has the same bytes and the same modification time after the second run

#### Scenario: Order of entries
- **WHEN** two repositories are initialized with the same bundle, configuration and adapters
- **THEN** their manifests are byte-identical

### Requirement: Manifest is validated before it is trusted
A manifest that is not valid JSON, does not satisfy its schema, has an unsupported `schemaVersion`, names an unknown adapter, or records a path that is not inside the directories its adapter manages MUST be rejected with exit code 4 and the code `assets.manifest_invalid` before any file is read, written or removed on its account.

#### Scenario: Path outside the managed directories
- **WHEN** the manifest records the path `src/app.py`, `../outside` or an absolute path for an asset
- **THEN** `update` exits with code 4 and the code `assets.manifest_invalid`, and no file is changed or removed

#### Scenario: Unreadable manifest
- **WHEN** the manifest is not valid JSON
- **THEN** `update` exits with code 4, advises restoring the file or removing it and running `sinsekvo init`, and changes nothing

### Requirement: State of every managed file
Each file that the bundle and the configuration require, and each file the manifest records, SHALL be classified from three digests: the expected content, the recorded digest and the file in the repository. The states are `current`, `missing`, `outdated`, `stale`, `unrecorded`, `obsolete`, `modified` and `foreign`.

#### Scenario: Unchanged file
- **WHEN** a required file has the recorded digest and the recorded digest equals the expected content
- **THEN** the file is `current`

#### Scenario: Required file is absent
- **WHEN** a required file does not exist in the repository
- **THEN** the file is `missing`, whether or not the manifest records it

#### Scenario: Recorded file that is no longer required
- **WHEN** the manifest records a file that the bundle and the selected adapters no longer require and its bytes have the recorded digest
- **THEN** the file is `obsolete`

#### Scenario: Upgrade of a bundled file
- **WHEN** the bundle holds new content for a skill file whose repository copy still has the recorded digest
- **THEN** the file is `outdated`

#### Scenario: Configuration change
- **WHEN** the model of a stage changes in `sinsekvo/config.yaml` and its definition still has the recorded digest
- **THEN** the definition is `stale`

#### Scenario: Local edit
- **WHEN** a managed file's bytes differ from the recorded digest and from the expected content
- **THEN** the file is `modified`

#### Scenario: User-owned file at a required path
- **WHEN** a file that the manifest does not record exists where an asset must be installed and its content differs from the asset
- **THEN** the file is `foreign`

#### Scenario: Identical file without a record
- **WHEN** a file that the manifest does not record exists where an asset must be installed and equals the asset byte for byte
- **THEN** the file is `unrecorded` and recording it is not a conflict

### Requirement: Conflicts are never overwritten
A `modified` or `foreign` file, and a recorded file that is no longer required but was changed locally, is a conflict. A conflict MUST NOT be replaced, rewritten or removed by any command, its manifest entry MUST stay as it was, and the report SHALL name its path, the reason and how to resolve it: restore the file, or remove it and run `sinsekvo update` again.

#### Scenario: Modified managed skill
- **WHEN** a managed skill file was edited by hand and `sinsekvo update` is run with a newer bundle
- **THEN** the file keeps its edited bytes, its manifest entry is unchanged, and the report names the path as a conflict

#### Scenario: Removing the file resolves the conflict
- **WHEN** the user deletes a modified managed file and runs `sinsekvo update`
- **THEN** the bundled version is installed and recorded

### Requirement: Only obsolete, unmodified managed files are removed
A file SHALL be removed only when the manifest records it, the bundle and the selected adapters no longer require it, and its bytes still have the recorded digest. Its manifest entry is removed with it, and a directory that the removal leaves empty is removed up to, but not including, the adapter's managed directory. No other file is ever deleted.

#### Scenario: Obsolete resume skill
- **WHEN** the manifest records an unmodified `sinsekvo-resume` skill, its command wrapper and a `sinsekvo-openspec-verify` definition that the current bundle no longer lists
- **THEN** `sinsekvo update` removes the three files and their entries, and the now empty skill directory

#### Scenario: Modified obsolete file
- **WHEN** such an obsolete file was edited by hand
- **THEN** it is left in place, reported as a conflict, and its manifest entry is kept

#### Scenario: File of the same name that is not recorded
- **WHEN** a `sinsekvo-resume` skill exists that the manifest does not record
- **THEN** it is not removed and not reported

### Requirement: Unrelated files are untouched
Installation and update MUST NOT create, change or remove any file under the OpenSpec root, any OpenSpec skill, or any other file in an agent directory that the manifest does not record and the bundle does not require.

#### Scenario: Other skills and agents
- **WHEN** `.claude/skills/` and `.claude/agents/` hold OpenSpec skills and user-written agents and `init` or `update` is run
- **THEN** each of those files is byte-identical afterwards

### Requirement: Managed files are written safely
A managed file SHALL be written atomically, only to a path that resolves inside the repository root, and only as a regular file. A symbolic link at a managed path, or a directory on the way that leads outside the repository, MUST be reported and nothing written through it.

#### Scenario: Symbolic link at a managed path
- **WHEN** the path of a definition is a symbolic link
- **THEN** the link is reported as a conflict and neither the link nor its target is changed

#### Scenario: Agent directory linked outside the repository
- **WHEN** `.claude/agents` is a symbolic link to a directory outside the repository root
- **THEN** the command exits with code 2 and writes nothing

### Requirement: Synchronized installation
An installation is synchronized when the manifest exists and is valid, every required file is `current`, no recorded file is `obsolete`, there is no conflict, and the manifest's `packageVersion`, `configDigest` and `adapters` equal the installed package, the active configuration and the adapters' selection. `update --check`, `doctor` and the preflight of `run start` SHALL agree on this one definition.

#### Scenario: After init
- **WHEN** `sinsekvo init` has completed and nothing was changed since
- **THEN** `update --check` exits with code 0 and `doctor` reports no asset finding

#### Scenario: After a package upgrade
- **WHEN** the installed package is newer than the manifest's `packageVersion`
- **THEN** the installation is not synchronized until `sinsekvo update` has run

### Requirement: Interrupted synchronization converges
Managed files SHALL be written and removed before the manifest is replaced, and the manifest SHALL be replaced atomically. Running the same command again after an interruption at any point MUST reach the synchronized installation without reporting a file it wrote itself as a conflict.

#### Scenario: Killed after the files, before the manifest
- **WHEN** a process is killed after it wrote the new definitions and before it replaced the manifest
- **THEN** the next `sinsekvo update` records the files that already have the expected content, reports no conflict and exits with code 0

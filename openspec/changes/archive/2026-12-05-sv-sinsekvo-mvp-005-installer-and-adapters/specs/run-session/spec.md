# Spec Delta

## ADDED Requirements

### Requirement: A run needs a synchronized installation
Because preflight runs the doctor registry, `run start` MUST refuse to start or continue a run, with exit code 4 and before it acquires the lock, while the managed assets are not synchronized, a detected host override conflicts with the configured routing, or a selected Codex adapter lacks its mappings. It names each finding and `sinsekvo update` where that resolves it.

#### Scenario: Stale definitions block a start
- **WHEN** the Apply model is changed in `config.yaml` after `init` and `run start` is invoked for an approved plan
- **THEN** it exits with code 4, names the stale definition and `sinsekvo update`, and no lock or runtime file is created or changed

#### Scenario: Start after update
- **WHEN** `sinsekvo update` has then regenerated the definitions and `run start` is invoked again
- **THEN** the run starts and its routing snapshot holds the new model

#### Scenario: Stale definitions block a continuation
- **WHEN** a run was paused, the effort of a stage is changed in `config.yaml`, and `run start` is invoked
- **THEN** it exits with code 4 naming the stale definition; after `sinsekvo update` it reports `provenance.changed`, and with the acknowledgement the run continues

#### Scenario: Missing definition
- **WHEN** a managed definition was deleted and `run start` is invoked
- **THEN** it exits with code 4 naming the missing definition

#### Scenario: Conflicting override
- **WHEN** `CLAUDE_CODE_EFFORT_LEVEL` is set to a value that differs from a configured stage effort and `run start` is invoked
- **THEN** it exits with code 4 naming the override, and no run is recorded

#### Scenario: Completed plan is still reported
- **WHEN** the installation is not synchronized and `run start` is invoked for a completed plan
- **THEN** it reports the terminal result with exit code 0, as before preflight

## MODIFIED Requirements

### Requirement: Routing snapshot
`run start` SHALL persist in the run record the configuration digest, the digest of the managed asset manifest `sinsekvo/.installation.json`, the managed skill versions as `skillVersions` and, for every stage, the resolved worker, model and effort. Stage dispatch and provenance use this snapshot. Starting a stage after the configuration digest changed during the run MUST be refused with exit code 3 and the code `config.changed_during_run`.

#### Scenario: Snapshot recorded
- **WHEN** a run starts with the default configuration
- **THEN** the run record maps explore and propose to fable/high, apply and archive to opus/medium and verify to fable/high, with the configuration digest that `doctor` reports

#### Scenario: Configuration edited mid-run
- **WHEN** `sinsekvo/config.yaml` is changed after `run start` and a stage is then started
- **THEN** the transition exits with code 3 and the state is unchanged

#### Scenario: Asset manifest present
- **WHEN** a run starts in an initialized repository
- **THEN** the run record holds the SHA-256 of the manifest's bytes as `assetsDigest`

#### Scenario: Skill versions recorded
- **WHEN** the manifest records the skills `sinsekvo-apply` with version `2` and `sinsekvo-verify` with version `1` for the provider's adapter
- **THEN** the run record holds `skillVersions` with exactly those two names and versions, and `run start --json` reports the same member

#### Scenario: Bundle without skills
- **WHEN** the manifest records no skill
- **THEN** `skillVersions` is an empty object

### Requirement: Changed provenance needs acknowledgement
When a plan with an earlier run is started and the configuration digest, the routing of any stage, the asset manifest digest or the version of any managed skill differs from that run's snapshot, `run start` SHALL refuse with exit code 3 and the code `provenance.changed`, naming each difference and the current provenance digest. `--acknowledge-provenance <digest>` with exactly that digest lets the run start. Earlier run records and attempts MUST NOT be changed.

#### Scenario: Model changed between runs
- **WHEN** the Apply model is changed in `sinsekvo/config.yaml` and the definitions are regenerated with `sinsekvo update` after a run was paused, and `run start` is invoked
- **THEN** it exits with code 3 and the code `provenance.changed`, names the stage with the old and new model and the digest to acknowledge, and no run is recorded and no lock remains

#### Scenario: Acknowledged change
- **WHEN** the start is repeated with `--acknowledge-provenance` and the named digest
- **THEN** a run starts whose record holds the new routing and the acknowledged previous digest, and the earlier run record and every earlier attempt's provenance are byte-identical in the state

#### Scenario: Acknowledgement of another digest
- **WHEN** `--acknowledge-provenance` names a digest that is not the current provenance digest
- **THEN** the command exits with code 3 and the code `provenance.changed`

#### Scenario: Unchanged configuration
- **WHEN** nothing changed since the previous run
- **THEN** the run starts without the option

#### Scenario: Skill version changed between runs
- **WHEN** a run was paused, the package was upgraded to a bundle with a newer `sinsekvo-apply` skill, `sinsekvo update` was run, and `run start` is invoked
- **THEN** it exits with code 3 and the code `provenance.changed` and names the skill with its old and new version; with the acknowledgement the new run record holds the new version and the earlier run record still holds the old one

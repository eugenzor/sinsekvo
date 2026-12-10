# Spec Delta

## MODIFIED Requirements

### Requirement: Routing snapshot
`run start` SHALL persist in the run record the configuration digest, the digest of the managed asset manifest `sinsekvo/.installation.json`, the managed skill versions as `skillVersions` and, for every stage, the resolved worker, model and effort. Stage dispatch and provenance use this snapshot. Starting a stage after the configuration digest changed during the run MUST be refused with exit code 3 and the code `config.changed_during_run`.

#### Scenario: Snapshot recorded
- **WHEN** a run starts with the default configuration
- **THEN** the run record maps explore and propose to fable/high, apply to opus/medium, archive to sonnet/medium and verify to fable/high, with the configuration digest that `doctor` reports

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

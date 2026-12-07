# release-preconditions Specification

## Purpose

Records the checks that sections 17 and 19 of the specification require before a release (package name, license, compatibility matrix, basic security checks) and keeps publishing a decision of the project owner alone.

## Requirements

### Requirement: Package name availability is recorded
`docs/release.md` SHALL record the result of a read-only lookup of the project name `sinsekvo` on the Python Package Index: the address requested, the response, the date, and what the result does and does not establish.

#### Scenario: Name is not registered
- **WHEN** the lookup answers that no project of that name exists
- **THEN** the record states the date, the address and the response, and says that the name is unregistered at that time, that it is reserved only by the first upload, and that the index may still refuse a name it considers too similar to an existing one

#### Scenario: Name is taken
- **WHEN** the lookup answers with an existing project
- **THEN** the record names the project's owner and latest version and states that publishing under this name is blocked until the owner of Sinsekvo decides on another name

#### Scenario: Lookup changes nothing
- **WHEN** the lookup is made
- **THEN** it is an unauthenticated read request that registers, uploads and reserves nothing

### Requirement: Release preconditions are listed with their state
`docs/release.md` SHALL list each precondition of sections 17 and 19 of the specification with its state and its evidence: the package name, the license, the compatibility matrix, the security checks with the result of the dependency audit, the acceptance audit and the clean-environment installation. It SHALL separate what is verified from what remains the owner's decision.

#### Scenario: Verified preconditions
- **WHEN** the list is read
- **THEN** each verified precondition names the test, the document or the dated command result that shows it

#### Scenario: Owner decisions
- **WHEN** the list is read
- **THEN** it names as open decisions of the owner: confirming the MIT license, any trademark check of the name, and whether and when to publish, tag and create a release

### Requirement: Nothing is published by this project's automation
No workflow, script or test of the repository SHALL upload a distribution, push, create a tag or create a release; these happen only when the owner does them.

#### Scenario: Repository as delivered
- **WHEN** the CI workflow and the project's scripts are inspected
- **THEN** none contains an upload to a package index, a push, a tag or a release step, and the CI workflow has read-only permissions

#### Scenario: Steps for the owner
- **WHEN** the owner decides to release
- **THEN** `docs/release.md` gives the steps in order (confirm the open decisions, repeat the name lookup and the audit, build, check the distributions, upload, tag) without any of them having been performed

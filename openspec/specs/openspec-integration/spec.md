# openspec-integration Specification

## Purpose

Defines how Sinsekvo detects the installed OpenSpec, decides whether it is compatible, and reads its changes, archives, specs and workflow skills without ever guessing or modifying upstream state.

## Requirements

### Requirement: Executable and version detection
Sinsekvo SHALL locate the OpenSpec executable named in the configuration and SHALL determine its version from the executable itself.

#### Scenario: Executable on the search path
- **WHEN** the configured executable is a bare command name available on the search path
- **THEN** it is located and its version is reported

#### Scenario: Executable not found
- **WHEN** the configured executable cannot be located
- **THEN** detection fails as an incompatible environment naming the executable and how to install OpenSpec

#### Scenario: Unparseable version
- **WHEN** the executable prints something that is not a semantic version
- **THEN** detection fails as an incompatible environment and quotes the unexpected output

### Requirement: Compatibility classification
Sinsekvo SHALL classify the detected OpenSpec version against a versioned compatibility matrix as tested, untested within the supported range, or unsupported.

#### Scenario: Tested release
- **WHEN** the detected version is a release listed as tested
- **THEN** it is classified as tested and no warning is raised

#### Scenario: Untested release within the supported range
- **WHEN** the detected version is inside the supported range but not listed as tested
- **THEN** it is classified as untested and a warning names the tested releases

#### Scenario: Unsupported release
- **WHEN** the detected version is outside the supported range
- **THEN** it is classified as unsupported and operations that require OpenSpec fail with exit code 4, reporting the detected version and the supported range

### Requirement: Strict decoding of structured output
Sinsekvo SHALL decode OpenSpec's structured output against explicit expectations and SHALL fail rather than guess when a response is malformed or lacks a required field.

#### Scenario: Well-formed response
- **WHEN** OpenSpec returns the expected JSON for listing changes, change status, apply instructions or change validation
- **THEN** the response is decoded into typed values

#### Scenario: Output is not JSON
- **WHEN** OpenSpec prints text that is not a single JSON document
- **THEN** the operation fails as an incompatible environment and identifies the command that produced it

#### Scenario: Required field missing or mistyped
- **WHEN** a response lacks a required field or carries a value of the wrong type
- **THEN** the operation fails as an incompatible environment and names the field

#### Scenario: Additional unknown fields
- **WHEN** a response contains fields that Sinsekvo does not use
- **THEN** they are ignored and the response is decoded

### Requirement: Inspection by exact change identifier
Sinsekvo SHALL inspect artifact readiness, task progress and strict validation for one change addressed by its exact identifier, and SHALL report a change that does not exist as missing.

#### Scenario: Artifact readiness
- **WHEN** the status of an existing change is requested
- **THEN** each artifact is reported with its identifier and state, together with the artifacts required before implementation

#### Scenario: Task progress
- **WHEN** the apply instructions of an existing change are requested
- **THEN** the total, completed and remaining task counts and each task's completion flag are reported

#### Scenario: Strict validation result
- **WHEN** an existing change is validated strictly
- **THEN** the result states whether it is valid and lists every issue with its level and message

#### Scenario: Change does not exist
- **WHEN** status, tasks or validation is requested for an identifier that matches no active change
- **THEN** the change is reported as missing, not as invalid, and no other change is substituted

### Requirement: Active change and archive inspection
Sinsekvo SHALL list active changes and SHALL find archived changes only by a date prefix followed by the exact change identifier.

#### Scenario: Active changes
- **WHEN** active changes are listed
- **THEN** every change directory outside the archive is reported by name and the archive directory itself is not reported as a change

#### Scenario: Exact archive match
- **WHEN** the archive holds `2026-11-30-sv-demo-001-model` and the archive of `sv-demo-001-model` is requested
- **THEN** that directory is returned

#### Scenario: Similar names are not matched
- **WHEN** the archive holds `2026-11-30-sv-demo-001-model-extra` and `2026-11-30-other-sv-demo-001-model` and the archive of `sv-demo-001-model` is requested
- **THEN** no match is returned

#### Scenario: Multiple archives of the same change
- **WHEN** two archive directories with different dates match the same change identifier
- **THEN** both are returned so the caller can treat the result as ambiguous

### Requirement: Base specification inspection
Sinsekvo SHALL list the capabilities present in the OpenSpec base specifications by their capability path.

#### Scenario: Capabilities present
- **WHEN** the base specifications contain `user-auth/spec.md` and `identity/roles/spec.md`
- **THEN** the capabilities `user-auth` and `identity/roles` are reported

#### Scenario: No specifications yet
- **WHEN** the base specification directory is empty
- **THEN** an empty list is reported without error

### Requirement: Repository-local spec-driven root only
Sinsekvo SHALL accept only an OpenSpec root located inside the repository that uses the configured workflow schema.

#### Scenario: Repository-local root
- **WHEN** OpenSpec reports its root as the repository root and the schema is `spec-driven`
- **THEN** the root is accepted

#### Scenario: Root resolved elsewhere
- **WHEN** OpenSpec reports a root outside the repository, such as an external store
- **THEN** the setup is rejected as an incompatible environment naming both paths

#### Scenario: Different schema
- **WHEN** the OpenSpec project is configured with a schema other than the one in the Sinsekvo configuration
- **THEN** the setup is rejected as an incompatible environment naming both schemas

### Requirement: Workflow skill discovery
Sinsekvo SHALL discover the OpenSpec explore, propose, apply and archive workflow skills in project scope and in user scope, and SHALL judge availability by the presence of each skill, not by the OpenSpec profile name.

#### Scenario: Skills installed in user scope only
- **WHEN** the four skills exist only in the user's skill directory
- **THEN** all four are reported as found with scope `user` and their paths

#### Scenario: Skills installed in project scope
- **WHEN** the four skills exist in a project skill directory
- **THEN** all four are reported as found with scope `project` and their paths

#### Scenario: A required skill is missing
- **WHEN** the archive skill exists in no searched location
- **THEN** it is reported as missing by name together with the locations that were searched

#### Scenario: Custom profile with the required workflows
- **WHEN** the OpenSpec profile is not `core` but all four skills are present
- **THEN** the workflows are reported as available

#### Scenario: No verify skill
- **WHEN** no OpenSpec verify skill is installed
- **THEN** nothing is reported as missing on that account

### Requirement: Read-only inspection
Inspection of OpenSpec SHALL NOT create, modify, move or delete any upstream file and SHALL invoke only OpenSpec commands that read state.

#### Scenario: Upstream state is unchanged
- **WHEN** version detection, compatibility classification and every inspection operation have run
- **THEN** every file under the OpenSpec root and the skill directories is byte-identical to its previous state

### Requirement: Enumeration of archived changes
Sinsekvo SHALL list every archived OpenSpec change in one pass, reporting for each archive directory named `YYYY-MM-DD-<change-id>` the change identifier that follows the date prefix and the directory itself. Directories whose names do not have that form, or whose remainder is not a safe change identifier, MUST be left out.

#### Scenario: Archived changes present
- **WHEN** the archive holds `2026-11-30-sv-demo-001-model` and `2026-12-01-sv-demo-002-api`
- **THEN** the changes `sv-demo-001-model` and `sv-demo-002-api` are reported with their directories, sorted by directory name

#### Scenario: Same change archived twice
- **WHEN** the archive holds `2026-11-30-sv-demo-001-model` and `2026-12-02-sv-demo-001-model`
- **THEN** both directories are reported for `sv-demo-001-model`

#### Scenario: Names without a date prefix
- **WHEN** the archive holds a directory `notes`, a directory `2026-11-30-Bad_Name` and a file `2026-11-30-sv-demo-003-ui`
- **THEN** none of them is reported

#### Scenario: No archive directory
- **WHEN** the OpenSpec root has no archive directory
- **THEN** an empty list is reported without error

#### Scenario: Agreement with lookup by identifier
- **WHEN** the archive of one change identifier is requested by exact identifier
- **THEN** the result equals the directories that the enumeration reports for that identifier

### Requirement: Reading delta specifications
Sinsekvo SHALL read the delta specifications of a change directory, active or archived, and report per capability path the requirement names and bodies under `## ADDED Requirements`, `## MODIFIED Requirements` and `## REMOVED Requirements`, and the `FROM` and `TO` names under `## RENAMED Requirements`. Lines inside fenced code blocks are content, never headers.

#### Scenario: All four operations
- **WHEN** a change's `specs/demo/spec.md` adds requirement A, modifies B, removes C and renames D to E
- **THEN** capability `demo` is reported with A as added, B as modified with its body, C as removed and the rename from D to E

#### Scenario: Header inside a code fence
- **WHEN** a requirement body contains a fenced block with a line `### Requirement: Fake`
- **THEN** no requirement named `Fake` is reported

### Requirement: Spec-free declaration
Sinsekvo SHALL report whether a change directory declares `skip_specs: true` in its `.openspec.yaml`, the upstream mechanism for a change without spec deltas.

#### Scenario: Declared spec-free change
- **WHEN** a change's `.openspec.yaml` holds `skip_specs: true` and the change has no `specs/` directory
- **THEN** the change is reported as spec-free

#### Scenario: No declaration
- **WHEN** `.openspec.yaml` has no `skip_specs` entry
- **THEN** the change is not reported as spec-free

### Requirement: Spec update confirmation
For an archived change, Sinsekvo SHALL confirm that each base specification reflects its delta: every added or modified requirement exists once with a body equal to the delta's apart from trailing whitespace and surrounding blank lines, every removed requirement and every renamed `FROM` name is absent, and every `TO` name is present. Unconfirmed items are reported by capability and requirement.

#### Scenario: Merged by archive
- **WHEN** a change with added, modified, removed and renamed requirements was archived by the real OpenSpec
- **THEN** every spec update is confirmed

#### Scenario: Synced before archive
- **WHEN** the delta was merged into the base specifications before `openspec archive` ran
- **THEN** every spec update is confirmed

#### Scenario: Merge missing
- **WHEN** an added requirement is absent from the base specification, or a modified requirement keeps its old body
- **THEN** the confirmation fails and names the capability and requirement

#### Scenario: Spec-free change
- **WHEN** the archived change declares `skip_specs: true` and has no delta
- **THEN** spec updates are confirmed as not applicable

#### Scenario: Missing delta without declaration
- **WHEN** the archived change has no delta and no `skip_specs` declaration
- **THEN** the confirmation fails

### Requirement: The update workflow skill is optional
Workflow skill discovery SHALL also look for `openspec-update-change`, in the same locations and by the same rule as the required skills, and report it as an optional skill with whether and where it was found. Its absence MUST NOT be reported as a missing required skill and MUST NOT stop `doctor` or the preflight of `run start`.

#### Scenario: Update skill installed
- **WHEN** `openspec-update-change` exists in the user's skill directory
- **THEN** discovery reports it as found, optional, with scope `user` and its path

#### Scenario: Update skill absent
- **WHEN** the four required skills are installed and `openspec-update-change` is not
- **THEN** no required skill is reported as missing, `doctor` reports no error on that account, and `run start` passes preflight

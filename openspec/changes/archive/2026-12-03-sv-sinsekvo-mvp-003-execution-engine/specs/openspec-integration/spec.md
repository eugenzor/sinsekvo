## ADDED Requirements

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

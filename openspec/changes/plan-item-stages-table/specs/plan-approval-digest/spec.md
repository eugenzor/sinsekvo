# Spec Delta

## MODIFIED Requirements

### Requirement: Digest inputs
The approval digest SHALL cover the exact bytes of `plan.md`, with only the validated item completion marker bytes replaced by a space, followed by the exact bytes of every approved companion input. In digest version 2 the recorded byte range of every `Stages` section is in addition removed from the `plan.md` input. In digest versions 1 and 2 the approved companion input is `proposal.md` when it exists. `exploration.md`, `metadata.json`, `report.md` and runtime files are never inputs.

#### Scenario: Plan without a proposal
- **WHEN** a valid plan directory holds only `plan.md`
- **THEN** a digest is reported and its inputs are listed as `plan.md`

#### Scenario: Plan with a proposal
- **WHEN** the directory also holds `proposal.md`
- **THEN** the inputs are listed as `plan.md` and `proposal.md`, and the digest differs from the one computed without the proposal

#### Scenario: Empty proposal versus no proposal
- **WHEN** an empty `proposal.md` is added to a plan that had none
- **THEN** the digest changes

#### Scenario: Excluded files
- **WHEN** `exploration.md`, `metadata.json` or `report.md` is added, edited or removed
- **THEN** the digest is unchanged

#### Scenario: Stages section written
- **WHEN** the version 2 digest of a plan is computed before and after Sinsekvo wrote the `Stages` section of one item
- **THEN** both digests are equal

#### Scenario: Stages section under version 1
- **WHEN** the version 1 digest of a plan is computed before and after a `Stages` section was added
- **THEN** the digests differ

### Requirement: Every other edit changes the digest
Any change to an input byte other than a validated completion marker and, in digest version 2, a byte inside the recorded range of a `Stages` section SHALL either make the plan invalid, so that no digest is reported, or produce a different digest. Only the recognized structural marker characters and those section ranges are excluded; checkbox-like text elsewhere is ordinary content.

#### Scenario: Any single-byte edit of the plan
- **WHEN** any one byte of a valid `plan.md` that is neither a completion marker nor inside a `Stages` section is replaced by a different byte
- **THEN** the plan is reported invalid without a digest, or its digest differs from the original

#### Scenario: Checkbox-like string inside a prompt
- **WHEN** a prompt contains the line `- [ ] Complete` and that line is changed to `- [x] Complete`
- **THEN** the digest changes

#### Scenario: Title or criterion edit
- **WHEN** the plan title, an item title or an acceptance criterion is changed
- **THEN** the digest changes

#### Scenario: Formatting-only edit
- **WHEN** a blank line is added, trailing whitespace is added to a prose line, or LF line endings are converted to CRLF
- **THEN** the digest changes

#### Scenario: Proposal edit
- **WHEN** any byte of `proposal.md` is changed, appended or removed
- **THEN** the digest changes

#### Scenario: Edit inside a Stages section
- **WHEN** a cell of the table in a `Stages` section is changed
- **THEN** the version 2 digest is unchanged

#### Scenario: Text added after a Stages section
- **WHEN** a paragraph is added below the table of a `Stages` section, inside the item
- **THEN** the plan is still valid, the version 2 digest is unchanged, and the added text lies inside the recorded range of the section

### Requirement: Algorithm and version are reported
A digest SHALL be reported together with its algorithm, `sha256`, its digest version, its value in the form `sha256:<64 lowercase hexadecimal digits>` and the ordered list of its inputs. The digest version SHALL be 1 when the plan's current recorded approval has version 1 and the version 1 digest still equals it, and 2 in every other case.

#### Scenario: Digest in structured output
- **WHEN** `sinsekvo plan validate <plan-id> --json` succeeds for a plan that was never approved
- **THEN** `digest` is an object with `algorithm: "sha256"`, `version: 2`, a `value` of the stated form and `inputs`

#### Scenario: Plan approved under version 1
- **WHEN** `plan validate` runs for an unchanged plan whose current approval has digest version 1
- **THEN** the reported digest has version 1 and equals the approved digest, and `status` reports the approval as matching

#### Scenario: Version 1 plan edited
- **WHEN** an approved byte of a plan approved under version 1 is changed and `plan validate` runs
- **THEN** the reported digest has version 2, and approving it records an approval of digest version 2

## ADDED Requirements

### Requirement: Framing of digest version 2
Digest version 2 SHALL use the framing of version 1 with a header that names version 2, so that a version 1 and a version 2 digest of the same content differ. Digest version 1 SHALL remain computable with its original inputs and framing.

#### Scenario: Same plan, both versions
- **WHEN** the version 1 and the version 2 digest of a plan without a `Stages` section are computed
- **THEN** the two values differ

#### Scenario: Known answer for version 2
- **WHEN** the version 2 digest of a fixed plan and proposal is computed
- **THEN** it equals the value obtained by hashing the documented version 2 framing of those inputs independently

#### Scenario: Known answer for version 1 is unchanged
- **WHEN** the version 1 digest of the fixed plan and proposal of the existing known-answer test is computed
- **THEN** it equals the value recorded before this change

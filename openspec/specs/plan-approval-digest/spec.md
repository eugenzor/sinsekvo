# plan-approval-digest Specification

## Purpose

Defines the approval digest of a plan: which bytes it covers, how they are framed, and which edits change it, so that an approval binds to exactly the reviewed content while evidence-backed checkbox updates leave it intact.

## Requirements

### Requirement: Digest inputs
The approval digest SHALL cover the exact bytes of `plan.md`, with only the validated item completion marker bytes replaced by a space, followed by the exact bytes of every approved companion input. In digest version 1 the approved companion input is `proposal.md` when it exists. `exploration.md`, `metadata.json`, `report.md` and runtime files are never inputs.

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

### Requirement: Checkbox states do not affect the digest
The digest SHALL be identical for every combination of valid completion marker states of the plan's items.

#### Scenario: All combinations
- **WHEN** the digest of a three-item plan is computed for each of the eight combinations of checked and unchecked items
- **THEN** all eight digests are equal

#### Scenario: Fully checked plan
- **WHEN** every item of a plan is checked
- **THEN** the digest equals that of the same plan with every item unchecked

### Requirement: Every other edit changes the digest
Any change to an input byte other than a validated completion marker SHALL either make the plan invalid, so that no digest is reported, or produce a different digest. Only the recognized structural marker characters are excluded; checkbox-like text elsewhere is ordinary content.

#### Scenario: Any single-byte edit of the plan
- **WHEN** any one byte of a valid `plan.md` that is not a completion marker is replaced by a different byte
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

### Requirement: Unambiguous framing
The digest SHALL be computed over a framing that records the number of inputs and, for each input, the length and bytes of its plan-relative path and the length and bytes of its content, so that two different sets of inputs can never produce the same byte stream.

#### Scenario: Content moved between inputs
- **WHEN** trailing bytes are removed from `plan.md` and the same bytes are prepended to `proposal.md`
- **THEN** the digest changes

#### Scenario: Known answer
- **WHEN** the digest of a fixed plan and proposal is computed
- **THEN** it equals the value obtained by hashing the documented framing of those inputs independently

### Requirement: Algorithm and version are reported
A digest SHALL be reported together with its algorithm, `sha256`, its digest version, `1`, its value in the form `sha256:<64 lowercase hexadecimal digits>` and the ordered list of its inputs.

#### Scenario: Digest in structured output
- **WHEN** `sinsekvo plan validate <plan-id> --json` succeeds
- **THEN** `digest` is an object with `algorithm: "sha256"`, `version: 1`, a `value` of the stated form and `inputs`

### Requirement: No digest for an invalid plan
A digest SHALL be reported only for a valid plan, because the bytes to normalize are known only once the completion markers are validated.

#### Scenario: Invalid plan
- **WHEN** a plan has any error diagnostic
- **THEN** no digest is reported

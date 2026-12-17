# verification-evidence Specification

## Purpose

Defines the evidence files that stage workers hand to `run transition`, where they must live, what they must contain, and the fingerprint of relevant inputs that decides whether a passed verification is still fresh.

## Requirements

### Requirement: Evidence location and containment
An evidence file SHALL be a regular file that, with symbolic links resolved, lies inside `sinsekvo/.runtime/<plan-id>/evidence/`, is at most 1 MiB and holds one JSON object. A relative path is resolved against the repository root. Anything else is refused with exit code 2 and the code `evidence.outside_runtime` or `evidence.invalid`.

#### Scenario: File outside the evidence directory
- **WHEN** `--evidence` names `notes/evidence.json` or a link inside the evidence directory that points outside it
- **THEN** the transition exits with code 2 and the code `evidence.outside_runtime`, and nothing is written

#### Scenario: Not JSON
- **WHEN** the evidence file is not a JSON object
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

### Requirement: Evidence is recorded, never rewritten
An accepted evidence file SHALL be recorded in the attempt with its repository-relative path and SHA-256 digest. Sinsekvo MUST NOT modify or delete evidence files.

#### Scenario: Evidence recorded
- **WHEN** a transition with evidence is accepted
- **THEN** the closed attempt names the evidence path and its `sha256:` digest, and the file is byte-identical

#### Scenario: Verified evidence edited afterwards
- **WHEN** the evidence of the item's current verification is edited and Archive is started
- **THEN** the verification is treated as stale

### Requirement: Common evidence schema
Every evidence file SHALL contain exactly `schemaVersion` 1 or 2, `kind`, `planId`, `itemId` (null for the final stage), `stage`, `attempt`, `outcome`, `summary`, `findings` and `recordedAt`, plus the members of its kind. `kind` is `exploration`, `proposal`, `implementation`, `verification` or `archive`. A finding has `severity` (`critical`, `major`, `minor`, `info`), `message` and optional `file` and `line`.

#### Scenario: Unknown member
- **WHEN** the evidence holds a member the schema does not define
- **THEN** the transition exits with code 2 and the code `evidence.invalid`, naming the member

#### Scenario: Evidence for another attempt
- **WHEN** the evidence names another plan, item, stage, attempt or outcome than the transition
- **THEN** the transition exits with code 2 and the code `evidence.mismatch`

#### Scenario: Kind of the stage
- **WHEN** the evidence of an Apply transition has kind `verification`
- **THEN** the transition exits with code 2 and the code `evidence.mismatch`

#### Scenario: Version 1 file
- **WHEN** a version 1 evidence file that was valid before is submitted, or is read again during reconciliation or recovery
- **THEN** it is accepted

#### Scenario: Unsupported version
- **WHEN** a file declares `schemaVersion` 3
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

### Requirement: Exploration evidence
Exploration evidence SHALL add `scopeConflicts`, a list of texts, and `references`, a list of texts.

#### Scenario: Valid exploration evidence
- **WHEN** Explore is closed as passed with exploration evidence holding empty `scopeConflicts`
- **THEN** the evidence is accepted

### Requirement: Verification evidence
Verification evidence SHALL add `checks`, each with `argv` (a non-empty array of strings), `exitCode`, `result` (`passed` exactly when the exit code is 0), `startedAt` and `finishedAt`; `criteria`, each with `criterion`, `result` (`met` or `unmet`) and a non-empty `evidence` list of texts; `fingerprint`; and `review`, the reviewer's conclusion.

#### Scenario: Inconsistent check result
- **WHEN** a check reports exit code 1 with result `passed`
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

#### Scenario: Failed verification needs findings
- **WHEN** Verify is closed as failed with verification evidence that has no finding
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

#### Scenario: Evidence optional for failures elsewhere
- **WHEN** Apply is closed as failed without `--evidence`
- **THEN** the attempt is recorded as failed without evidence

### Requirement: Input fingerprint
The fingerprint SHALL have `version` 1 and three parts: `source`, the SHA-256 over every file Git tracks or would add, outside `sinsekvo/` and the OpenSpec root; `change`, the SHA-256 over the files of the change directory keyed by their path inside it, or null for the final stage; and `specs`, the SHA-256 of every file under the base specification directory keyed by its path.

#### Scenario: Source edit
- **WHEN** a tracked source file or an untracked, not ignored file is created, edited or deleted
- **THEN** `source` changes

#### Scenario: Ignored and runtime files
- **WHEN** a file ignored by Git, a file under `sinsekvo/` or the plan's checkbox changes
- **THEN** the fingerprint is unchanged

#### Scenario: Archive-only move
- **WHEN** the change directory is moved unchanged to `openspec/changes/archive/YYYY-MM-DD-<change-id>/`
- **THEN** the `change` part computed from the archive equals the one computed from the active change

#### Scenario: Specification edit
- **WHEN** a base specification file is edited
- **THEN** that file's entry in `specs` changes and the entries of the other files do not

### Requirement: Expected spec merges do not invalidate verification
At the Archive gate, base specification files of capabilities that the archived delta does not touch SHALL equal their verified digests, and files of touched capabilities SHALL instead satisfy the spec update confirmation of the archived delta. The `source` part SHALL equal its verified value and the archive's `change` part the verified `change` part.

#### Scenario: Merge of the verified delta
- **WHEN** archive merges the delta into `openspec/specs/demo/spec.md` and nothing else changed
- **THEN** the Archive gate accepts the inputs as unchanged

#### Scenario: Unrelated specification edited
- **WHEN** a base specification of a capability that the delta does not touch is edited during Archive
- **THEN** the item is blocked with `gate.inputs_changed`

### Requirement: Version 2 adds the origin of a finding
In an evidence file of version 2 a finding SHALL have the optional member `origin`, `item` or `outside`. An absent `origin` means `item`, and `outside` requires `file`. Every finding of a version 1 file has the origin `item`, and a version 1 file MUST NOT hold a member that version 2 added.

#### Scenario: Outside finding
- **WHEN** version 2 verification evidence holds a finding with the origin `outside` and a `file`
- **THEN** the evidence is accepted

#### Scenario: Outside finding without a file
- **WHEN** a version 2 finding has the origin `outside` and no `file`
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

#### Scenario: Version 2 member in a version 1 file
- **WHEN** a file with `schemaVersion` 1 holds a finding with `origin`
- **THEN** the transition exits with code 2 and the code `evidence.invalid`, naming the member

### Requirement: Implementation evidence lists adaptive repairs
Implementation evidence of version 2 SHALL add `adaptiveRepairs`, a list that may be empty. Each entry has `file`, a repository-relative path, and `reason`, a text that says which failure the change of that file repairs. A file is listed at most once. Version 1 implementation evidence has no such member and lists no repair.

#### Scenario: Repair listed
- **WHEN** Apply is closed with version 2 evidence whose `adaptiveRepairs` holds `tests/agent_evals/stub_agent.py` with a reason
- **THEN** the evidence is accepted

#### Scenario: Member missing in version 2
- **WHEN** version 2 implementation evidence has no `adaptiveRepairs`
- **THEN** the transition exits with code 2 and the code `evidence.invalid`, naming the member

#### Scenario: Path outside the repository
- **WHEN** an entry names an absolute path or a path with a `..` segment
- **THEN** the transition exits with code 2 and the code `evidence.invalid`

#### Scenario: Other kinds
- **WHEN** verification evidence holds `adaptiveRepairs`
- **THEN** the transition exits with code 2 and the code `evidence.invalid`, naming the member

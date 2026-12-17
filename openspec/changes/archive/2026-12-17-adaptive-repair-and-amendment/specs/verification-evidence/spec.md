# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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

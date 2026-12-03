# Spec Delta

## ADDED Requirements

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

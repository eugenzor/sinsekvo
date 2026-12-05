# Spec Delta

## ADDED Requirements

### Requirement: Archived plan disposition
For a plan whose status is `archived`, `run next` SHALL report the disposition `completed` with `completedAt` and the `archivePath`, without reading the plan directory, which is no longer in `sinsekvo/plans/`. For every other disposition `archivePath` is null.

#### Scenario: Automatic archive during the run
- **WHEN** final acceptance archived the plan under the automatic archive policy and the run's owner invokes `run next`
- **THEN** the disposition is `completed`, `archivePath` names `sinsekvo/archive/<date>-<plan-id>`, and the exit code is 0

#### Scenario: Completed plan that is not archived
- **WHEN** final acceptance was recorded without the policy
- **THEN** the disposition is `completed` and `archivePath` is null

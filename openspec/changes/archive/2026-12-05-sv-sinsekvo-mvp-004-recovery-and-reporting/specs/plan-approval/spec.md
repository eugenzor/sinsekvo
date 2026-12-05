# Spec Delta

## MODIFIED Requirements

### Requirement: Completed plans are final
`plan approve` SHALL refuse a plan whose status is `completed` with exit code 3 and the code `plan.completed`, and a plan whose status is `archived` with exit code 3 and the code `plan.archived`.

#### Scenario: Approving a completed plan
- **WHEN** a completed plan is approved again
- **THEN** the command exits with code 3 and nothing is written

#### Scenario: Approving an archived plan
- **WHEN** a plan directory with the ID of an archived plan is created and approved
- **THEN** the command exits with code 3 and the code `plan.archived`, and nothing is written

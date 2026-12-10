## ADDED Requirements

### Requirement: Actions pinned to exact release tags
Every action the CI workflow uses SHALL be referenced by an exact release tag of the form `vMAJOR.MINOR.PATCH` that the action's repository publishes. A floating major or minor tag, a branch name or a missing version MUST NOT be used. An automated check SHALL read the workflow as data and name every reference that breaks this rule.

#### Scenario: Every reference is an exact release tag
- **WHEN** the `uses` references of every step in every job are inspected
- **THEN** each one has the form `owner/name@vMAJOR.MINOR.PATCH`

#### Scenario: A floating tag is rejected
- **WHEN** a step's reference is changed to a floating major tag such as `astral-sh/setup-uv@v10`, or to one without a version
- **THEN** the automated check fails and names the job and the reference

#### Scenario: Jobs get past setup
- **WHEN** the workflow runs on GitHub
- **THEN** every job resolves all of its actions and reaches its first command step

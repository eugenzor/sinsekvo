# Spec Delta

## ADDED Requirements

### Requirement: The update workflow skill is optional
Workflow skill discovery SHALL also look for `openspec-update-change`, in the same locations and by the same rule as the required skills, and report it as an optional skill with whether and where it was found. Its absence MUST NOT be reported as a missing required skill and MUST NOT stop `doctor` or the preflight of `run start`.

#### Scenario: Update skill installed
- **WHEN** `openspec-update-change` exists in the user's skill directory
- **THEN** discovery reports it as found, optional, with scope `user` and its path

#### Scenario: Update skill absent
- **WHEN** the four required skills are installed and `openspec-update-change` is not
- **THEN** no required skill is reported as missing, `doctor` reports no error on that account, and `run start` passes preflight

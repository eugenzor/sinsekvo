# Spec Delta

## MODIFIED Requirements

### Requirement: Distributions carry bundled resources
The built wheel and source distribution SHALL contain every bundled resource file, including the default configuration template, the bundle index and every file the index lists, and the installed package SHALL read those resources without access to the source tree.

#### Scenario: Wheel contains the default configuration template
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/templates/config.yaml`

#### Scenario: Source distribution contains the default configuration template
- **WHEN** the project is built and the source distribution contents are listed
- **THEN** the archive contains the default configuration template under the package's `resources/templates/` directory

#### Scenario: Resources are read from the installed package
- **WHEN** the default configuration is requested while the working directory is outside the source tree
- **THEN** the bundled template content is returned

#### Scenario: Wheel contains the bundle
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/index.json` and every file that index lists, including the five subagent templates

#### Scenario: Source distribution contains the bundle
- **WHEN** the project is built and the source distribution contents are listed
- **THEN** the archive contains the bundle index and every file it lists

#### Scenario: Wheel contains the skills and command wrappers
- **WHEN** the project is built and the wheel contents are listed
- **THEN** the wheel contains `sinsekvo/resources/skills/<name>/SKILL.md` for each of the six skills and `sinsekvo/resources/templates/commands/<workflow>.md` for each of the five command wrappers, with the bytes of the source tree

#### Scenario: Installed wheel provides the skills
- **WHEN** the wheel is installed into an environment outside the source tree and the bundle is loaded there
- **THEN** it lists the six skills and the five command wrappers

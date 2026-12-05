# asset-bundle Specification

## Purpose

Defines the set of agent assets that one Sinsekvo release carries inside its package, the index that lists them with their versions, and how that set is read without a source checkout.

## Requirements

### Requirement: Bundle index
The package SHALL carry one index that lists every asset of the release: each skill with its name, version and files, each subagent template with its worker name, stage, version and template file, and each command wrapper with its workflow name, version and template file. Every listed file SHALL exist in the package, and the index SHALL be rejected when it names a file that is missing, a path that leaves the bundle, or two assets of one kind with the same name.

#### Scenario: Index and files agree
- **WHEN** the bundle of the installed package is loaded
- **THEN** every file the index lists is read successfully and every asset has a non-empty version

#### Scenario: Listed file is missing
- **WHEN** an index lists a skill file that the bundle does not contain
- **THEN** loading fails and names the missing file, and nothing is installed from that bundle

#### Scenario: Path outside the bundle
- **WHEN** an index names a file with an absolute path or a `..` component
- **THEN** loading fails before any file is read through that path

#### Scenario: Duplicate asset name
- **WHEN** an index lists two skills with the same name
- **THEN** loading fails and names the duplicate

### Requirement: Bundle is read from the installed package
The bundle SHALL be read through the package's resource interface, so that installation and update work from a wheel without a source checkout and without network access.

#### Scenario: Read outside the source tree
- **WHEN** the bundle is loaded while the working directory is outside the source tree
- **THEN** the index and every listed file are returned from the installed package

#### Scenario: No network
- **WHEN** `init` or `update` installs assets
- **THEN** no network request is made and no program other than OpenSpec's read-only commands is started

### Requirement: Subagent templates of the release
The bundle of a release SHALL list exactly one subagent template for each of the five stages, named `sinsekvo-openspec-explore`, `sinsekvo-openspec-propose`, `sinsekvo-openspec-apply`, `sinsekvo-verify` and `sinsekvo-openspec-archive`. Each template SHALL hold a description and instructions and SHALL NOT hold a model or an effort.

#### Scenario: Five templates
- **WHEN** the bundle of the installed package is loaded
- **THEN** its subagent templates are exactly the five workers that stage routing resolves, each bound to its own stage

#### Scenario: Verification template names the native skill
- **WHEN** the template of `sinsekvo-verify` is read
- **THEN** its instructions direct the worker to the `sinsekvo-verify` skill and name no OpenSpec verify skill

### Requirement: Installer is independent of the bundle content
Installation, update and diagnostics SHALL work for any valid bundle: one without skills, one with skills of several files, one with or without command wrappers, and one that no longer lists an asset an earlier bundle listed.

#### Scenario: Bundle without skills
- **WHEN** a bundle lists subagent templates and no skill or command wrapper
- **THEN** installation succeeds and installs the definitions only

#### Scenario: Skill with supporting files
- **WHEN** a bundle lists a skill with `SKILL.md` and a file in a subdirectory
- **THEN** both files are installed below the skill's directory with the same relative paths

#### Scenario: No resume skill
- **WHEN** the bundle of the installed package is loaded
- **THEN** it lists no skill, template or command wrapper named for a resume workflow and no template named `sinsekvo-openspec-verify`

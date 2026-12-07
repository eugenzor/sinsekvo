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

### Requirement: Skills of the release
The bundle of a release SHALL list exactly six skills, named `sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-apply`, `sinsekvo-verify`, `sinsekvo-status` and `sinsekvo-archive`, each with a `SKILL.md`. It SHALL list no skill for a resume workflow.

#### Scenario: Six skills
- **WHEN** the bundle of the installed package is loaded
- **THEN** its skills are exactly these six and each has the file `SKILL.md`

### Requirement: Command wrappers of the release
The bundle of a release SHALL list exactly five command wrappers, for the workflows `explore`, `propose`, `apply`, `status` and `archive`. Each wrapper SHALL direct the agent to the skill `sinsekvo-<workflow>` and hand it the arguments of the invocation. There SHALL be no wrapper for verification or for a resume workflow.

#### Scenario: Five wrappers
- **WHEN** the bundle of the installed package is loaded
- **THEN** its command wrappers are exactly these five, and each names its own skill and no other

#### Scenario: Wrapper invokes its skill in a session
- **WHEN** `/sinsekvo:explore <text>` is entered in a Claude Code session of an initialized repository
- **THEN** the session loads the `sinsekvo-explore` skill with that text

### Requirement: Skill documents are well-formed and versioned
Every bundled `SKILL.md` SHALL start with YAML frontmatter that holds a `name` equal to the skill's directory name, a non-empty `description` of at most 1024 characters that says when to use the skill, and a `metadata.version` equal to the version the bundle index lists for the skill. The same bytes SHALL be installed for every adapter.

#### Scenario: Frontmatter agrees with the index
- **WHEN** the frontmatter of each bundled skill is parsed
- **THEN** its name is the skill's directory name and its version is the index version

#### Scenario: Version follows content
- **WHEN** the content of a bundled skill or template differs from the content released under a version
- **THEN** the bundle index lists a different version for it

### Requirement: Bundled instructions agree with the command line
Every `sinsekvo` command, subcommand and option that a bundled skill, command wrapper or worker template names SHALL exist in the command line of the same release, and every value it gives for an option with a fixed set of values SHALL be one of them.

#### Scenario: Every named command exists
- **WHEN** each `sinsekvo` invocation in the bundled instructions is resolved against the command line
- **THEN** every command path, option and fixed option value is found

#### Scenario: Unknown option is detected
- **WHEN** an instruction names an option the command does not have
- **THEN** the consistency check fails and names the file and the option

### Requirement: Evidence examples follow the evidence schema
Every evidence example in a bundled skill SHALL validate against the engine's evidence schema of the same release, and the bundled skills together SHALL hold an example for each evidence kind an agent writes: exploration, proposal, implementation, verification and archive.

#### Scenario: Examples validate
- **WHEN** each evidence example of the bundled skills is checked against the evidence schema
- **THEN** each validates as the kind it declares

#### Scenario: Every kind has an example
- **WHEN** the examples are collected
- **THEN** each of the five evidence kinds occurs at least once

### Requirement: The release's assets install and diagnose cleanly
Installing the bundle of the release into a fresh OpenSpec repository SHALL place the six skills, the five command wrappers and the five definitions, and the environment diagnostics SHALL then report every managed asset as present and current.

#### Scenario: Fresh repository
- **WHEN** `sinsekvo init` and then `sinsekvo doctor` are run in a fresh OpenSpec repository
- **THEN** `.claude/skills/` holds the six skills, `.claude/commands/sinsekvo/` the five wrappers, and `doctor` reports no finding about managed assets

#### Scenario: Run records the skill versions
- **WHEN** a run is started in that repository
- **THEN** its provenance snapshot lists the six skills with their versions

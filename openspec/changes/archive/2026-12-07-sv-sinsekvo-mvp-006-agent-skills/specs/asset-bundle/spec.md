# Spec Delta

## ADDED Requirements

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

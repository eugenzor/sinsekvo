# package-distribution Specification

## Purpose

Defines how Sinsekvo is built, installed and invoked, and which files its built distributions must carry so that the tool works without a source checkout.

## Requirements

### Requirement: Command-line entry points
The package SHALL expose a `sinsekvo` console command and SHALL be runnable as `python -m sinsekvo`, with both forms behaving identically.

#### Scenario: Console command lists available commands
- **WHEN** `sinsekvo --help` is run
- **THEN** the command exits with code 0 and the output lists `init` and `doctor`

#### Scenario: Module invocation matches the console command
- **WHEN** `python -m sinsekvo --help` is run
- **THEN** the command exits with code 0 and lists the same commands as `sinsekvo --help`

#### Scenario: Version is reported
- **WHEN** `sinsekvo --version` is run
- **THEN** the installed package version is printed on stdout and the command exits with code 0

### Requirement: Only delivered commands are exposed
The command line SHALL expose only commands whose behavior is implemented; it MUST NOT register placeholder commands for functionality that is not yet delivered.

#### Scenario: Undelivered command is unknown
- **WHEN** a command that does not exist, such as `sinsekvo resume`, is run
- **THEN** the command line reports an unknown command and exits with code 2

#### Scenario: Delivered commands are listed
- **WHEN** `sinsekvo --help` and `sinsekvo run --help` are run
- **THEN** the first lists `init`, `update`, `doctor`, `status`, `list` and `archive` and the second lists `reconcile` and `recover`

### Requirement: Supported Python versions
The package SHALL declare Python 3.12 as its minimum supported version.

#### Scenario: Package metadata states the minimum version
- **WHEN** the metadata of a built distribution is inspected
- **THEN** it declares `Requires-Python: >=3.12`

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

### Requirement: Complete project metadata
The built distributions SHALL carry complete metadata: the name and version, a one-line summary, the README as the long description, the license expression `MIT` with the license file, the author, keywords, the project URLs (homepage, repository, issues, changelog) and classifiers for the development status, the audience, the topic, each supported Python version and the supported operating systems.

#### Scenario: Metadata of the built wheel
- **WHEN** the metadata of the built wheel is read
- **THEN** it has a summary, a Markdown long description equal to `README.md`, `License-Expression: MIT`, the license file, keywords, `Requires-Python: >=3.12`, and project URLs for the homepage, the repository, the issue tracker and the changelog

#### Scenario: Classifiers match what is tested
- **WHEN** the classifiers are compared with the CI matrix
- **THEN** there is one `Programming Language :: Python :: 3.x` classifier for each Python version of the matrix and no other, and operating system classifiers for Linux and macOS only

#### Scenario: License is stated once
- **WHEN** the classifiers are listed
- **THEN** none is a `License ::` classifier, because the license expression states the license

### Requirement: Declared dependency minimums work
Every minimum version that the package declares for a runtime dependency SHALL be a version the package works with on the minimum supported Python version.

#### Scenario: Installation with the minimums
- **WHEN** the wheel is installed on the minimum supported Python with each runtime dependency at its declared minimum
- **THEN** the installation succeeds without building a dependency from source, and the test suite passes in that environment

#### Scenario: Only the four runtime dependencies
- **WHEN** the runtime requirements of the built wheel are listed
- **THEN** they are exactly Typer, Pydantic, PyYAML and markdown-it-py, each with a minimum version

### Requirement: Schemas of persisted files are bundled
The package SHALL carry, under `resources/schemas/`, a JSON Schema document for each kind of file Sinsekvo persists in a repository: the configuration, the installation manifest, plan metadata, the plan state, an event, an intent record, the lock and an evidence file. Each schema SHALL be the one derived from the model the command line validates that kind of file with.

#### Scenario: Schemas are in both distributions
- **WHEN** the wheel and the source distribution are built and their contents listed
- **THEN** both contain every schema document with the bytes of the source tree

#### Scenario: Schema follows the validating model
- **WHEN** a schema document is compared with the schema derived from the model that validates that kind of file
- **THEN** they are equal, and an automated check fails when the model changes without the document

#### Scenario: Each schema is self-describing
- **WHEN** a schema document is read
- **THEN** it is a JSON Schema object that names the dialect it is written in and the kind of file it describes and, where that file carries a schema version member, requires it

### Requirement: Built wheel works in a clean environment
The built wheel SHALL install with uv into a new isolated environment outside the source tree, and the command line installed there SHALL work without access to the source tree: it reports its version, lists its commands, provides every bundled skill, template and schema, and initializes and diagnoses a fresh OpenSpec repository. (AC-27)

#### Scenario: Installed command line
- **WHEN** the wheel is installed with uv into a new environment and `sinsekvo --version` and `sinsekvo --help` are run from that environment in a directory outside the source tree
- **THEN** both exit with code 0, the version is the package version, the package is loaded from the environment and not from the source tree, and the help lists `init`, `update`, `doctor`, `status`, `list`, `archive`, `plan` and `run`

#### Scenario: Bundled resources of the installed package
- **WHEN** the installed package's bundle is loaded in that environment
- **THEN** it provides the six skills, the five command wrappers, the five worker templates, the default configuration and every schema, each with the bytes of the source tree

#### Scenario: Init and doctor in a fresh OpenSpec repository
- **WHEN** a new Git repository is initialized by the real `openspec init` and the installed `sinsekvo init` and then `sinsekvo doctor` are run in it
- **THEN** both exit with code 0, the repository holds `sinsekvo/config.yaml` with the default routing, the six skills, the five command wrappers, the five worker definitions and the manifest, and `doctor` reports no blocking finding

#### Scenario: Wheel built from the source distribution is complete
- **WHEN** the wheel that is built from the source distribution is listed
- **THEN** it contains every file of the package's source directory, resources included, and nothing else beside its metadata

### Requirement: Source distribution carries the project documents
The source distribution SHALL contain the package source with every resource, `README.md`, `LICENSE`, `CHANGELOG.md` and `pyproject.toml`, and MUST NOT contain the test suite's caches, runtime directories or files outside the project.

#### Scenario: Contents of the source distribution
- **WHEN** the source distribution is listed
- **THEN** it contains `README.md`, `LICENSE`, `CHANGELOG.md`, `pyproject.toml` and everything under `src/sinsekvo/`, and no cache, virtual environment or `sinsekvo/.runtime/` directory

# Spec Delta

## ADDED Requirements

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

# continuous-integration Specification

## Purpose

Defines what the CI workflow of the repository runs on every push to the main branch and on every pull request, so that a release candidate is proven on every supported platform, Python version and tested OpenSpec release.

## Requirements

### Requirement: Gates on every supported platform and Python version
The CI workflow SHALL run the four quality gates (lint, format check, type check, tests) on Linux and on macOS for every Python version the package metadata declares as supported, after installing the dependencies from the committed lock file.

#### Scenario: Matrix covers the declared versions
- **WHEN** the workflow's matrix is compared with the package metadata
- **THEN** it lists Linux and macOS and exactly the Python versions that the package's classifiers declare, and the lowest of them is the declared minimum

#### Scenario: All four gates run
- **WHEN** a matrix job runs
- **THEN** it runs `uv sync --locked` and then `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest`, in that order, and a failing gate fails the job

#### Scenario: Read-only permissions
- **WHEN** the workflow file is inspected
- **THEN** it grants only read access to the repository contents and has no step that publishes, uploads a package, pushes or creates a tag or release

### Requirement: Contract tests against every tested OpenSpec release
The matrix jobs SHALL install one pinned OpenSpec release and run the contract tests against it without the possibility of skipping them. Every other release that Sinsekvo lists as tested SHALL have a job that runs the contract tests against it. The releases CI installs SHALL be exactly the releases listed as tested.

#### Scenario: Pinned release in the matrix
- **WHEN** a matrix job runs
- **THEN** it installs the pinned OpenSpec release with npm and runs the test suite with the variable that turns a missing `openspec` into a failure

#### Scenario: CI releases equal the tested releases
- **WHEN** the OpenSpec versions that the workflow installs are compared with the list of tested releases
- **THEN** the two sets are equal

#### Scenario: A release is listed as tested without a CI job
- **WHEN** a release is added to the tested list and the workflow is not changed
- **THEN** an automated check fails and names the release

### Requirement: Clean-environment wheel test in CI
Every matrix job SHALL run the test that builds the wheel, installs it into a clean isolated environment and runs the installed command line with `init` and `doctor` in a fresh OpenSpec repository, and the test MUST NOT be skipped there.

#### Scenario: Wheel test runs in the matrix
- **WHEN** a matrix job runs the test suite
- **THEN** the clean-environment wheel test is selected, runs on the job's Python version and fails the job when it fails

#### Scenario: Wheel test cannot be skipped in CI
- **WHEN** `uv` or `openspec` is missing in a CI job
- **THEN** the wheel test fails instead of being skipped

### Requirement: Minimum dependency versions in CI
One CI job SHALL install the lowest versions of the runtime dependencies that the package metadata allows, on the minimum supported Python version, and run the test suite against them.

#### Scenario: Lowest allowed versions pass
- **WHEN** the job resolves the runtime dependencies to their declared minimums and runs the tests
- **THEN** the tests pass

#### Scenario: A minimum is lowered without support
- **WHEN** a declared minimum is changed to a version the code does not work with
- **THEN** the job fails

### Requirement: Dependency audit in CI
One CI job SHALL audit the committed lock file for known vulnerabilities and fail when one is reported.

#### Scenario: Audit job
- **WHEN** the workflow runs
- **THEN** a job runs the dependency audit against the lock file without changing it and fails on a reported vulnerability

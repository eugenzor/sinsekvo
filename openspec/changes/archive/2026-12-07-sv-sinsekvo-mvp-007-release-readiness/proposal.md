# Proposal

## Why

Items 001 to 006 delivered the whole Sinsekvo MVP, but nothing yet proves that the finished project meets the specification as a whole, and the package is not ready to be released: the README is fifteen lines, the project metadata is incomplete, no test installs the built wheel into a clean environment, and the acceptance scenarios AC-01 to AC-48 are not mapped to their evidence. The exploration for this item also found concrete defects that a release must not carry: the declared dependency minimums do not work (`pyyaml>=6.0` cannot be built on Python 3.12, `typer>=0.12` rejects the command line's options), and `sinsekvo plan approve` builds a fresh state over existing runtime records when `state.json` is missing.

## What Changes

- **Acceptance audit.** `docs/acceptance.md` gets one row per scenario AC-01 to AC-48 naming the automated tests or the recorded real-session evidence that demonstrate it. A test fails when a row is missing, when a named test does not exist, or when a named record check is not in the stored record. The gaps the exploration found are closed with new tests (AC-04, AC-12, AC-13, AC-14, AC-16, AC-24, AC-25, AC-27, AC-28, AC-29, AC-34, AC-44, AC-47, AC-48).
- **Specification review.** `docs/spec-review.md` walks through every section of `docs/sinsekvo-specification-v0.5.md`, states what implements it and lists every remaining deviation with its reason. A test fails when a section of the specification has no entry.
- **Defect: approval over existing runtime records.** `sinsekvo plan approve` refuses a plan whose `state.json` is missing while other runtime records of the plan exist, instead of starting a new state at revision 1.
- **Defect: dependency minimums.** The declared minimum versions of the four runtime dependencies are raised to versions that work on the minimum Python, and CI runs the test suite against exactly those minimums.
- **Packaging.** Complete project metadata (classifiers, keywords, URLs, supported Python versions and operating systems); JSON Schema documents for every file Sinsekvo persists, bundled under `resources/schemas/` as section 15 of the specification lays out; the changelog in the sdist; and the clean-environment test of AC-27, which installs the built wheel with uv into an isolated environment and runs the installed command line, `init` and `doctor` in a fresh repository initialized by the real OpenSpec.
- **CI.** The existing matrix (Linux and macOS, every supported Python) keeps the four gates, the contract tests against the pinned OpenSpec release and the wheel test. New jobs run the contract tests against every other OpenSpec release listed as tested, the test suite on the minimum dependency versions, and the dependency audit.
- **Documentation.** A complete README (what Sinsekvo is, installation, quick start, the five workflows, the command line with exit codes, the configuration, interruption and continuation, the security model, known limitations); `docs/compatibility.md` with the tested OpenSpec and Claude Code versions and the Codex status; `CHANGELOG.md` with the entry of the first release; `docs/release.md` with the release preconditions. The specification changes in its status line only. Tests keep the documents true to the command line, the exit codes, the configuration template and the compatibility data.
- **Security and robustness checks.** Tests that fail on any shell execution or network-capable import in the package, on any network attempt while every command of the command line runs, on any command that accepts an unsafe plan ID, item ID, evidence path or lock ID, and on a run token, an environment secret or the output of an external program in any file Sinsekvo writes. The dependency audit shows no known vulnerability and runs in CI.
- **Performance.** A test measures `status`, `list` and `run reconcile` on a plan with 300 items, once not started and once fully completed and accepted, against a limit of two seconds per command. The exploration measured 0.37 s and 0.77 s, so no optimization is part of this change.
- **Release preconditions.** The availability of the name `sinsekvo` on PyPI is checked with a read-only request and recorded with its date and its limits. Nothing is uploaded, tagged, published or released.

Not part of this change: any change to the bytes of the bundled skills, command wrappers and worker templates (they stay the versions the recorded real session proved), a new real agent session, Codex support, and everything in sections 2.2 and 18 of the specification.

## Capabilities

### New Capabilities

- `acceptance-audit`: the mapping of every acceptance scenario of the specification to its evidence, the section-by-section review of the specification with its recorded deviations, and the checks that keep both true.
- `security-posture`: what the package as a whole never does (shell execution, network access, storing secrets or program output) and that every command validates its identifiers and paths, plus the dependency audit.
- `large-plan-responsiveness`: the time limit of ordinary read-only views and state operations on plans with hundreds of items.
- `continuous-integration`: what the CI workflow runs: the gates on every supported platform and Python version, the contract tests against every tested OpenSpec release, the wheel test, the minimum dependency versions and the dependency audit.
- `project-documentation`: the README, the compatibility matrix, the changelog and the status of the specification, and their agreement with the command line and the configuration.
- `release-preconditions`: the recorded checks that precede a release (package name, license, compatibility, security) and the rule that publishing stays the owner's decision.

### Modified Capabilities

- `package-distribution`: adds complete project metadata, working and verified dependency minimums, the bundled schemas of persisted files, and the installation of the built wheel into a clean environment with `init` and `doctor` in a fresh OpenSpec repository.
- `plan-approval`: adds that an approval is refused when the plan's state is missing while other runtime records of the plan exist.

## Impact

- **Code:** `src/sinsekvo/execution/approval.py` (refusal over runtime records); new package data `src/sinsekvo/resources/schemas/*.schema.json`. No command, option, exit code or output member is added or removed.
- **Project files:** `pyproject.toml` (metadata, dependency minimums, sdist contents, pytest marker), `uv.lock` (re-locked for the changed minimums), `.github/workflows/ci.yml`, `README.md`, `CHANGELOG.md`, `docs/acceptance.md`, `docs/spec-review.md`, `docs/compatibility.md`, `docs/release.md`, the status line of `docs/sinsekvo-specification-v0.5.md`, `CLAUDE.md` (release conventions), `plan.md` (this item's checkbox, at completion).
- **Tests:** new test modules for the audit documents, the documentation, the security checks, the performance limit and the clean-environment installation; new fixtures for built distributions, a fast builder of large plan states, a network guard and the schema generator; additions to existing integration tests for the acceptance gaps.
- **Dependencies:** no new runtime or development dependency. `uv audit` (part of uv) performs the audit.
- **External systems:** two read-only requests to pypi.org for the name check during implementation. Sinsekvo itself still makes no network request at runtime.

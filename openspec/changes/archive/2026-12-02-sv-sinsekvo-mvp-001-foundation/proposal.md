# Proposal

## Why

Sinsekvo is specified in `docs/sinsekvo-specification-v0.5.md` but the repository holds only a `uv init` skeleton that prints a greeting. Every later item of `plan.md` (plan documents, execution engine, recovery, installer, skills, release) needs the same base: an installable package, one set of CLI conventions, a validated configuration, an initialized project layout and a trustworthy view of the installed OpenSpec. This change is item 001 of that plan and delivers that base.

## What Changes

- Replace the skeleton with the package layout of specification section 15: Hatchling build, `src/` layout, `requires-python >=3.12`, the `sinsekvo` console script bound to `sinsekvo.cli:app`, a working `python -m sinsekvo`, a committed `uv.lock`, an MIT `LICENSE` and bundled `resources/`.
- Add Ruff, mypy (strict) and pytest as quality gates, and a GitHub Actions workflow that runs them on Linux and macOS and runs the contract tests against a pinned OpenSpec release.
- Introduce CLI conventions shared by all later commands: exit codes 0 to 6, a single versioned JSON object on stdout for `--json`, diagnostics on stderr, no interactive input.
- Add shared safety primitives: repository root discovery, project layout paths, identifier and path validation, atomic file replacement, UTC timestamps, SHA-256 helpers and shell-free subprocess execution.
- Add the project configuration: schema, bundled default template, strict loading, a stable configuration digest and the stage router (worker name, requested model and effort per stage).
- Add `sinsekvo init`, base part: discover the root, check OpenSpec compatibility, create the `sinsekvo/` directories, write `config.yaml` only if absent and update `.gitignore` idempotently. Asset installation, the manifest and `--tools` arrive with item 005.
- Add a versioned, read-only OpenSpec adapter: executable and version detection, a compatibility matrix, strict decoders for the structured CLI output, inspection of active changes, archives and base specs, and discovery of the required workflow skills.
- Add `sinsekvo doctor [--json]` as an extensible registry of checks that later items extend and the execution preflight will reuse.
- Add test infrastructure: temporary Git repository fixtures, a controllable fake `openspec` executable for failure injection, and contract tests against the real pinned release.
- Add developer guidance: a project `CLAUDE.md` and a `context` entry in `openspec/config.yaml`.
- **BREAKING** for the skeleton only: the `sinsekvo:main` entry point and its greeting are removed. Nothing has been released, so no user is affected.

## Capabilities

### New Capabilities

- `package-distribution`: how Sinsekvo is built, installed and invoked, and which files the built distributions carry.
- `cli-conventions`: exit codes, structured output and input-safety rules that every Sinsekvo command follows.
- `project-configuration`: the `sinsekvo/config.yaml` contract, its defaults, validation, digest and the resolution of stage routing.
- `project-initialization`: what `sinsekvo init` creates, preserves and refuses in a repository.
- `openspec-integration`: how Sinsekvo detects, checks compatibility with and reads the state of the installed OpenSpec.
- `environment-diagnostics`: what `sinsekvo doctor` checks and how it reports findings.

### Modified Capabilities

None. `openspec/specs/` is empty.

## Impact

- **Code**: `src/sinsekvo/` is rebuilt (`cli.py`, `__main__.py`, `config.py`, `errors.py`, `core/`, `openspec/`, `agents/router.py`, `installer/initialize.py`, `diagnostics/`, `resources/templates/config.yaml`); `tests/` is created with `unit/`, `integration/`, `contract/` and `fixtures/`.
- **Project files**: `pyproject.toml` (build backend, Python floor, dependencies, tool settings), `.python-version`, `uv.lock`, `LICENSE`, `CLAUDE.md`, `.github/workflows/ci.yml`, `.gitignore`, `openspec/config.yaml` (`context` only).
- **Dependencies**: runtime Typer, Pydantic v2, PyYAML, markdown-it-py; development pytest, Ruff, mypy, types-PyYAML. markdown-it-py is declared now and first used by item 002.
- **External systems**: reads the OpenSpec CLI (2.2.0 installed locally) and its skill directories; writes nothing to OpenSpec. No network access at runtime.
- **Later items**: 002 to 007 depend on the conventions, primitives, adapter and doctor registry introduced here.

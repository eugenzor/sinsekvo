# Tasks

## 1. Packaging and tooling

- [x] 1.1 Rewrite `pyproject.toml` per design D1 (Hatchling, `requires-python >=3.12`, runtime dependencies, `[dependency-groups] dev`, script `sinsekvo = "sinsekvo.cli:app"`, complete Ruff, mypy strict and pytest settings with the `contract` and `packaging` markers) and verify `uv sync` succeeds and writes `uv.lock`
- [x] 1.2 Add the MIT `LICENSE` and extend `.gitignore` for Python build and cache output, and verify `git status` shows no generated files as untracked after `uv sync`
- [x] 1.3 Create the package skeleton of design D2 (`__init__.py` with `__version__`, `__main__.py`, `cli.py` with the Typer app and `--version`), remove the `main` greeting, and verify `uv run sinsekvo --version` and `uv run python -m sinsekvo --version` both print `0.1.0`
- [x] 1.4 Add `tests/` with `unit/`, `integration/`, `contract/` and `fixtures/` plus a first CLI test for `--help` and `--version`, and verify `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest` all pass

## 2. CLI conventions and shared primitives

- [x] 2.1 Implement `errors.py` (error hierarchy with exit codes 2 to 6) and `output.py` (flat JSON envelope, stderr diagnostics, `@command_errors`) per design D3, with unit tests that verify each error class maps to its exit code, a `--json` failure prints exactly one JSON object with `error.code` on stdout, and an unclassified exception exits with 1 without a stack trace
- [x] 2.2 Implement `core/identifiers.py` per design D5 with parametrized tests that accept the valid examples of the `cli-conventions` spec and reject every malformed class (empty, `/`, `\`, `.`, whitespace, uppercase, NUL, consecutive, leading or trailing hyphens, over-length) with `InvalidInputError`
- [x] 2.3 Implement `core/paths.py` (root discovery, `ProjectLayout`, `resolve_within`) per designs D4 and D5 with tests for discovery from a subdirectory, parent traversal, absolute paths, a symlink escaping the root (rejected) and a symlink staying inside (accepted)
- [x] 2.4 Implement `core/atomic.py`, `core/clock.py` and `core/hashing.py` per design D6 with tests that verify replacement leaves no temporary file, an injected write failure leaves the original intact, the file mode is kept, timestamps match `YYYY-MM-DDTHH:MM:SSZ`, naive timestamps are rejected and digests have the `sha256:` form
- [x] 2.5 Implement `core/process.py` per design D6 with tests that verify an argument containing `;`, `$(...)`, quotes and spaces reaches the child unchanged as one argument, a missing executable and a timeout raise `IncompatibleEnvironmentError`, and no code path uses a shell

## 3. Configuration and stage routing

- [x] 3.1 Add `resources/templates/config.yaml` with the exact content of specification section 12 and a resource loader based on `importlib.resources`, and verify with a test that the template parses to the documented default values
- [x] 3.2 Implement the configuration schema and loader in `config.py` per design D7 (strict models, defaults merged from the template, key-path error messages, no writes) with tests for unknown keys, unsupported `schema_version`, malformed and unsafe YAML, invalid attempt limits, invalid effort, empty or whitespace models, shell-string checks, an escaping `openspec.root`, partial files resolving from defaults, and unchanged file bytes after loading
- [x] 3.3 Implement legacy `openspec.models.verify` detection per design D7 with tests that verify the configuration loads, verification still resolves from `verification`, a legacy finding names the key, and the file is unchanged
- [x] 3.4 Implement `config_digest` per design D7 with tests that verify equal digests across comment, key-order, whitespace and omitted-default differences, different digests for any changed resolved value, and the `sha256:<64 hex>` form
- [x] 3.5 Implement `agents/router.py` per design D8, including the Codex rule of D7, with tests for the five worker names, custom Apply settings, verification defaulting to fable/high when omitted while Apply differs (AC-37), verification configured differently from Apply, Codex with default models (error naming every stage) and Codex with explicit non-Claude models (success)

## 4. Test doubles for OpenSpec

- [x] 4.1 Add the repository fixtures of design D13 (`git_repo`, `openspec_repo`, `home_dir`) and verify with a fixture self-test that each produces the expected tree and that `HOME` is redirected
- [x] 4.2 Implement the fake `openspec` executable per design D13 (state-derived responses for `--version`, `list`, `status`, `instructions apply`, `validate` and `archive`; scenario overrides for stdout, stderr, exit code, version, malformed JSON and delay; invocation log) and verify with tests that each default response has the shape recorded in the design's Context table and that each override takes effect

## 5. OpenSpec adapter

- [x] 5.1 Implement `openspec/compat.py` and executable and version detection in `openspec/adapter.py` per design D9, with tests against the fake for a tested release, an untested release inside the range (warning), an unsupported release, an unparseable version and a missing executable
- [x] 5.2 Implement the Pydantic decoders in `openspec/models.py` and the structured reads (`list_changes`, `change_status`, `apply_progress`, `validate_change`) per design D9, with tests for well-formed responses, non-JSON output, a missing required field, a mistyped field, ignored unknown fields, and an unknown change reported as `ChangeNotFoundError` for all three per-change reads
- [x] 5.3 Implement root and schema acceptance per design D9 with tests for a repository-local root, a root reported outside the repository, a matching schema, a different schema and an absent schema key
- [x] 5.4 Implement `openspec/inspect.py` per design D9 with tests for active changes excluding `archive`, an exact dated archive match, similar names not matching, two dated archives of the same change both returned, nested capability paths and an empty specs directory
- [x] 5.5 Implement `openspec/workflows.py` per design D10 with tests for skills in user scope only, in each project location, a missing required skill reported with the searched locations, a skill directory whose front matter name does not match, the optional sync skill, and no finding for an absent verify skill
- [x] 5.6 Add a read-only guarantee test that snapshots the OpenSpec root and skill directories, runs every adapter operation against the fake, and verifies the snapshot is byte-identical and the invocation log contains only read commands

## 6. Contract tests against real OpenSpec

- [x] 6.1 Add the `contract` tests of design D13 that run version detection, all four structured reads, root acceptance and archive inspection against the real executable in a temporary repository, skipping when `openspec` is absent unless `SINSEKVO_REQUIRE_OPENSPEC=1`, and verify they pass locally with nvm loaded (`SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest -m contract`)
- [x] 6.2 Add the parity contract test that applies the same decoder assertions to the fake and to the real executable for one scenario, and verify it passes with the real executable

## 7. Doctor

- [x] 7.1 Implement `diagnostics/registry.py` per design D11 (`Check`, `Finding`, `Report`, `run_checks` with dependency skipping, `Report.blocking`) with unit tests that verify ordering, that a check depending on a failed check is skipped without findings, and that severities map to check statuses
- [x] 7.2 Implement the eleven checks of design D11 in `diagnostics/checks.py` with one test per `environment-diagnostics` coverage scenario: not initialized, invalid configuration, legacy verify override, executable missing, unsupported version, malformed output, missing workflow skill, untested version as a warning, and the dependent checks skipped when the executable is missing
- [x] 7.3 Add the `sinsekvo doctor [--json]` command with CLI tests that verify a healthy repository exits with 0, a blocking finding exits with 4, `--json` prints exactly one JSON object containing the five resolved stages, the configuration digest and the OpenSpec section even when findings block, diagnostics appear only on stderr, and the repository is byte-identical after the run

## 8. Base initialization

- [x] 8.1 Implement `installer/initialize.py` per design D12 (conflict checks, OpenSpec precondition, layout creation, configuration written only if absent) with tests for a fresh repository, a run from a subdirectory, a preserved customized configuration, preserved plans, an invalid existing configuration (exit 2, nothing changed), a file occupying a layout path (exit 4, nothing changed) and a layout symlink escaping the root (exit 2, nothing written)
- [x] 8.2 Implement the idempotent `.gitignore` update per design D12 with tests for a missing file, a file without the entry, a file without a trailing line break, CRLF line endings, each equivalent existing spelling, and the entry appearing exactly once after repeated runs
- [x] 8.3 Add the `sinsekvo init [--json]` command with CLI tests that verify the text and structured summaries, a missing executable, an unsupported version and an uninitialized OpenSpec root each exiting with 4 and creating nothing, missing workflow skills producing only a warning, the OpenSpec root and skill directories byte-identical afterwards, and only read commands in the fake's invocation log
- [x] 8.4 Add the `initialized_repo` fixture built on the real initialization code and an integration test that runs `init` twice and verifies the complete file tree and every file's bytes are identical after the second run (AC-01 base part, AC-19 directories and configuration)

## 9. Distribution, CI and developer guidance

- [x] 9.1 Add the `packaging` test of design D13 that runs `uv build` into a temporary directory and verifies the wheel contains `sinsekvo/resources/templates/config.yaml`, the sdist contains the template, and the metadata declares `Requires-Python: >=3.12`
- [x] 9.2 Add a test that reads the default configuration through the installed package from a working directory outside the source tree and verifies the template content is returned
- [x] 9.3 Add `.github/workflows/ci.yml` per design D14 with a test that parses the workflow, verifies it runs the four gates on Linux and macOS for Python 3.12, 3.13 and 3.14 with `SINSEKVO_REQUIRE_OPENSPEC=1`, and verifies its pinned OpenSpec version is a tested release in `compat.py`
- [x] 9.4 Write the project `CLAUDE.md` per design D14 and verify every command it documents runs as written
- [x] 9.5 Add the `context` entry to `openspec/config.yaml` per design D14 and verify `openspec instructions proposal --change sv-sinsekvo-mvp-001-foundation --json` returns that context

## 10. Integration checks

- [x] 10.1 Run the complete gate set with the real OpenSpec available (`SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`) and verify everything passes with no skipped contract test
- [x] 10.2 In a temporary repository with real OpenSpec initialized, run `sinsekvo init`, `sinsekvo init` again and `sinsekvo doctor --json` through the built console script, and verify the second init changes nothing and doctor reports version 2.2.0 as tested with the required workflow skills found
- [x] 10.3 Map each acceptance criterion of item 001 in `plan.md` and each scenario of the six spec deltas to the test or command result that demonstrates it, and verify none is left without evidence
- [x] 10.4 Confirm that no placeholder command, stub, TODO or unused module exists (`uv run sinsekvo --help` lists only `init` and `doctor`) and that `sinsekvo init` was never run inside this repository (`git status` shows no `sinsekvo/` directory at the root)

## Workflow follow-up

- Archive the change with the openspec-archive-change workflow, choosing "Sync now"; never use `--skip-specs` or `--no-validate`.
- In `plan.md`, change only item 001's `- [ ] Complete` to `- [x] Complete`.
- Create one commit on the current branch with the message `feat: project foundation (sv-sinsekvo-mvp-001-foundation)`, without a Co-Authored-By trailer or any other AI attribution. Do not push, tag or publish.

# Design

## Context

See `proposal.md` for motivation. The governing document is `docs/sinsekvo-specification-v0.5.md` (below: "the specification"); this change is item 001 of `plan.md`.

Current state, observed on 2026-12-02:

- The repository holds a `uv init` skeleton: `pyproject.toml` (build backend `uv_build`, `requires-python >=3.13`, script `sinsekvo = "sinsekvo:main"`), `src/sinsekvo/__init__.py` with a greeting, an empty `README.md`, `.python-version` 3.13. No tests, no lock file, no CI.
- `openspec/` is initialized with schema `spec-driven`, no specs and no other changes.
- OpenSpec 2.2.0 is installed through nvm (`~/.nvm/versions/node/v24.15.0/bin/openspec`). It is not on `PATH` in non-interactive shells until nvm is loaded. An older 2.0.0 sits under another Node version.
- uv 0.12.3 and managed CPython 3.13 and 3.14 are available. CPython 3.12 is not installed locally.

OpenSpec 2.2.0 behavior probed in a scratch repository, which the adapter design relies on:

| Command | Observed result |
| --- | --- |
| `openspec --version` | Plain text `2.2.0` |
| `openspec list --json` | `{changes: [{name, completedTasks, totalTasks, lastModified, status}], root: {path, source}}` |
| `openspec status --change <id> --json` | `changeName`, `schemaName`, `changeRoot`, `isComplete`, `applyRequires`, `artifacts: [{id, outputPath, status, requires}]`, `root` |
| same, unknown change | Exit 1 with `{status: [{severity: "error", code: "change_error", message}]}` |
| `openspec instructions apply --change <id> --json` | `progress: {total, complete, remaining}`, `tasks: [{id, description, done, sourcePath, line}]`, `state`, `missingPrerequisites` |
| `openspec validate <id> --type change --strict --json` | `items: [{id, type, valid, issues: [{level, path, message}]}]`, `summary`, `version`; exit 1 when invalid, JSON still complete |
| same, unknown change | **Not** a not-found error: `valid: false` with a "no deltas" issue, exit 1 |
| Change names | Lowercase letters, digits and single hyphens; a leading digit is accepted |
| `openspec init --tools claude --scope project` | Skills written to `.agents/skills/<name>/SKILL.md` with a `.agents/skills/.openspec-target` marker, not to `.claude/skills/` |
| User scope on this machine | The same skills exist in `~/.claude/skills/` and `~/.agents/skills/` |
| Skill names | `openspec-explore`, `openspec-propose`, `openspec-apply-change`, `openspec-archive-change`, `openspec-sync-specs`, `openspec-update-change` |

## Goals / Non-Goals

**Goals:**

- One place for each cross-cutting rule (errors and exit codes, JSON output, identifier and path safety, atomic writes, subprocess execution) so items 002 to 007 reuse it instead of redefining it.
- A doctor that is a registry of checks, so later items add checks and the execution preflight of item 003 consumes the same result.
- An OpenSpec adapter whose every upstream assumption is isolated, versioned and covered both by a fake executable and by contract tests against the real release.
- A deterministic test suite that needs no network, no AI and no real OpenSpec, with the real-OpenSpec contract tests as an additional, separately marked layer.

**Non-Goals:**

- The plan parser, runtime state, locking, `run` commands, status, list, plan archive, asset installation, `update`, skills and user documentation (items 002 to 007).
- Mutating OpenSpec operations. The adapter in this change only reads; archive invocation arrives with the execution engine.
- A dedicated Codex mapping section in the configuration. Item 005 owns the Codex adapter and may refine the minimal rule decided below.

## Decisions

### D1. Packaging: Hatchling, static version, dependency group for development

`pyproject.toml` switches to `hatchling` with `packages = ["src/sinsekvo"]`, which ships every file under the package, including `resources/`, in the wheel; the sdist includes `src/`, `README.md` and `LICENSE`. Tests are not shipped, because they read repository files (the specification, the CI workflow) that a distribution does not carry. The version is static in `pyproject.toml` (`0.1.0`) and `sinsekvo.__version__` reads it through `importlib.metadata`. Development tools live in `[dependency-groups] dev`, which `uv sync` installs by default. The console script is `sinsekvo = "sinsekvo.cli:app"`.

- *Alternative: keep `uv_build`.* Rejected: the specification names Hatchling, and nothing in the skeleton depends on `uv_build`.
- *Alternative: dynamic version from `__init__.py`.* Rejected: two places to keep consistent for no benefit before the first release.

`requires-python` becomes `>=3.12` as the specification proposes. `.python-version` stays at 3.13 so that local work needs no interpreter download; the 3.12 floor is enforced by Ruff `target-version = "py312"`, mypy `python_version = "3.12"` and the CI matrix (3.12, 3.13, 3.14).

`markdown-it-py` is declared as a runtime dependency now, as the plan item requires, although its first use is in item 002.

The license is MIT, the specification's proposed default. The copyright holder is the author already named in `pyproject.toml`.

### D2. Module layout

Follows section 15 of the specification, with two additions that the foundation needs (`core/`, `diagnostics/`):

```
src/sinsekvo/
  __init__.py            __version__
  __main__.py            runs cli.app
  cli.py                 Typer app, --version, command registration
  errors.py              SinsekvoError hierarchy and exit codes
  output.py              JSON envelope, stdout/stderr helpers, error-handling decorator
  config.py              schema, loader, defaults, digest, legacy detection
  core/
    identifiers.py       slug validation
    paths.py             root discovery, layout, containment
    atomic.py            atomic replacement
    clock.py             UTC timestamps
    hashing.py           SHA-256 helpers
    process.py           shell-free subprocess execution
  openspec/
    compat.py            compatibility matrix
    models.py            Pydantic decoders for upstream JSON
    adapter.py           executable, version, structured reads
    inspect.py           active changes, archives, base specs (filesystem)
    workflows.py         workflow skill discovery
  agents/
    router.py            stage -> worker, model, effort
  installer/
    initialize.py        base init
  diagnostics/
    registry.py          Check, Finding, Report, runner
    checks.py            the checks of this change
  resources/
    templates/config.yaml
  plans/ execution/ persistence/ verification/   (created by later items, not now)
```

Empty packages for later items are not created: an empty package is a placeholder, and the plan forbids placeholders.

### D3. Errors, exit codes and the JSON envelope

`errors.py` defines `SinsekvoError(message, code, remediation=None)` with a class attribute `exit_code` and one subclass per class of failure:

| Class | Exit code |
| --- | --- |
| `InvalidInputError` (arguments, identifiers, paths, configuration) | 2 |
| `BlockedError` | 3 |
| `IncompatibleEnvironmentError` | 4 |
| `LockConflictError` | 5 |
| `ApprovalMismatchError` | 6 |

Codes 3, 5 and 6 are defined now so the table has a single home; their first raisers arrive in item 003. Anything else exits with 1 after a one-line message on stderr; a stack trace is printed only when `SINSEKVO_DEBUG=1`.

The specification requires the entry point to be the Typer object itself (`sinsekvo.cli:app`), so there is no wrapper function around `app()` in which to catch errors. Each command is therefore decorated with `@command_errors`, which converts a `SinsekvoError` into stderr text, the optional JSON error object and `typer.Exit(exit_code)`. Typer's own usage errors already exit with 2. The app is created with `add_completion=False`, `no_args_is_help=True` and `pretty_exceptions_enable=False` so output is deterministic and plain.

The JSON envelope is flat, matching the `list --json` example in section 10.1 of the specification: `{"schemaVersion": 1, ...command fields}`. A failure under `--json` prints `{"schemaVersion": 1, "error": {"code": "<stable-code>", "message": "...", "remediation": "..."}}` on stdout and the human message on stderr. JSON is serialized with sorted keys and a trailing newline.

- *Alternative: wrap payloads in `{"data": ...}`.* Rejected: it would contradict the specification's own example.

### D4. Root discovery and layout

`find_repository_root(start)` walks up from the start directory and returns the first ancestor that contains, in this order of preference at each level: `sinsekvo/config.yaml`, then an `openspec/` directory, then a `.git` entry. If none is found the command fails with exit code 4. Git is not required; the specification's "repository" is treated as the directory that holds the OpenSpec root. No `git` subprocess is used.

`ProjectLayout(root)` exposes the fixed paths of section 5: `sinsekvo/`, `plans/`, `archive/`, `.runtime/`, `config.yaml`, `.installation.json`.

### D5. Identifier and path safety

Identifiers match `^[a-z0-9]+(-[a-z0-9]+)*$`, which is exactly what OpenSpec accepts for change names (probed above). Length limits: plan ID 64, item ID 32, change ID 128, chosen so that a dated archive directory name stays well below the 255-byte filename limit.

`resolve_within(root, candidate)` rejects absolute paths, `..` components and NUL bytes on the unresolved value, then resolves symbolic links and requires the result to be inside the resolved root. A link that stays inside the root is allowed. Every function that writes takes paths produced by this function or by `ProjectLayout`.

### D6. Atomic replacement, timestamps, hashing, subprocess

- `atomic_write_bytes(path, data)`: write to a uniquely named temporary file in the same directory, flush, `fsync`, `os.replace`, then `fsync` the directory where the platform supports it. The existing file's mode is kept. On any failure the temporary file is removed and the original is untouched.
- `utc_now()` returns an aware `datetime`; `format_timestamp` emits `YYYY-MM-DDTHH:MM:SSZ`; `parse_timestamp` rejects naive values.
- `sha256_hex(data)` returns the hexadecimal digest and `sha256_digest(data)` the `sha256:<hex>` form used in reports.
- `run_command(argv, cwd, timeout, env=None)` always uses `shell=False`, validates that `argv` is a non-empty sequence of strings without NUL bytes, captures stdout and stderr as UTF-8, and raises `IncompatibleEnvironmentError` when the executable is missing or the timeout expires. The default timeout is 60 seconds.

### D7. Configuration

Pydantic v2 models with `extra="forbid"` and strict types mirror section 12. The loader uses `yaml.safe_load`, requires a mapping, validates, and never writes. Pydantic errors are translated into `InvalidInputError` messages that carry the dotted key path.

Omitted values resolve from the bundled template `resources/templates/config.yaml`, which is the single source of defaults: the template is parsed once and deep-merged under the user's values before validation. A test asserts that the template's content equals the example in section 12.

- *Alternative: defaults as Pydantic field defaults.* Rejected: defaults would exist twice (template and code) and could drift.

**Digest.** `config_digest` is the SHA-256 of the canonical JSON (sorted keys, compact separators, UTF-8) of the fully resolved configuration. Comments, key order and omitting a value equal to its default therefore do not change it; any resolved value does.

**Legacy verify override.** `openspec.models.verify` is the one key outside the schema that the loader recognizes. It is removed before validation, never applied, and surfaced as `LoadedConfig.legacy_findings`. Doctor reports it as an error, because running with a setting the user believes is in effect, but is not, would silently change verification routing. Migration itself belongs to `update` (item 005).

**Codex.** The specification requires explicit Codex model mappings and forbids reusing Claude aliases, but defines no schema; item 005 owns that. The minimal rule now: with `agent.provider: codex`, a stage resolves only if its model was set explicitly in the file and is not a Claude alias (`fable`, `opus`, `sonnet`, `haiku`, `default`, `inherit`, or anything starting with `claude-`). Otherwise the router raises a "missing Codex model mappings" error naming the stages. The loader keeps track of which stage models were explicit to support this.

**Model identifiers** are non-empty strings of at most 128 characters without whitespace or control characters; aliases stay host-resolved and are not checked against a hardcoded list for Claude Code.

### D8. Stage router

`agents/router.py` defines the `Stage` enumeration (`explore`, `propose`, `apply`, `verify`, `archive`) and `resolve_routes(config) -> dict[Stage, StageRoute]` with `StageRoute(stage, worker, model, effort, skill_owner)`. Worker names are the constants of section 4.3. Verify reads only from `verification`. The function is pure, so doctor, `run next` (item 003) and subagent rendering (item 005) share it.

### D9. OpenSpec adapter

**Executable.** `openspec.executable` is trusted project configuration. A bare name is resolved with `shutil.which`; a value containing a path separator is resolved relative to the repository root. Absolute values are allowed: the executable is an external program that legitimately lives outside the repository, so the containment rule of D5, which protects repository content, does not apply to it.

**Version.** Read from `openspec --version` and parsed as a strict `MAJOR.MINOR.PATCH`. This form exists in every release; `openspec version --json` is newer and is not needed.

**Compatibility matrix** (`compat.py`, versioned as data in code):

| Field | Value |
| --- | --- |
| Supported range | `>=2.2.0, <3.0.0` |
| Tested releases | `2.2.0` |

Classification: `tested`, `untested` (inside the range, not listed; warning) or `unsupported` (outside; exit code 4). Accepting untested releases inside the range avoids breaking users on every upstream patch; the strict decoders are the safety net if a patch changes a response.

- *Alternative: accept only tested releases.* Rejected: a patch release of OpenSpec would block every user until Sinsekvo ships an update.
- *Alternative: include 2.0.x and 2.1.x.* Rejected: their output was not tested here.

**Decoders.** Pydantic models with `extra="ignore"` and strict required fields for the four commands in the Context table. Unknown fields are ignored because upstream adds fields between releases; a missing or mistyped field that Sinsekvo consumes is an `IncompatibleEnvironmentError` naming the command and field.

**Missing changes.** Because `validate` does not report an unknown change as missing, `validate_change` and `apply_progress` first confirm the change through `list --json` and raise `ChangeNotFoundError` themselves. It is a subclass of `BlockedError` (exit code 3): a change that should exist and does not is a blocked state in the specification's recovery rules, not an incompatible environment. No command in this change surfaces it; item 003 does. `change_status` maps the upstream `change_error` response to the same error.

**Root and schema.** OpenSpec commands run from the directory that contains the configured OpenSpec root, which is the repository root under the default configuration. The `root.path` returned by `list --json` must equal that directory; otherwise the setup is rejected (external stores are out of MVP scope). The schema is read from `<openspec.root>/config.yaml` with `yaml.safe_load`, defaulting to `spec-driven` when the key is absent, and must equal `openspec.schema`.

**Filesystem inspection** (`inspect.py`): active changes are the directories under `<root>/changes/` except `archive`; archives of a change are the directories under `changes/archive/` whose name is `YYYY-MM-DD-` followed by the exact identifier, returned as a list so the caller can detect ambiguity; base capabilities are the relative parent paths of every `spec.md` under `<root>/specs/`.

**Environment.** Child processes inherit the caller's environment with `NO_COLOR=1` added. Sinsekvo does not alter OpenSpec's own settings, including its telemetry preference.

### D10. Workflow skill discovery

Required skills: `openspec-explore`, `openspec-propose`, `openspec-apply-change`, `openspec-archive-change`. `openspec-sync-specs` is reported as optional, because the archive skill falls back to an inline merge without it. No verify skill is looked for.

Search order for the `claude-code` provider, first match wins: `<root>/.claude/skills`, `<root>/.agents/skills`, `~/.claude/skills`, `~/.agents/skills`. A skill counts as present when `<dir>/<name>/SKILL.md` is a regular file whose front matter `name` equals the directory name. Each result records the scope (`project` or `user`) and the path. The search locations are data keyed by provider so item 005 can add Codex paths. The home directory comes from `Path.home()`, which tests redirect through `HOME`.

The OpenSpec profile name is not consulted: this machine runs a `custom` profile that contains every required workflow.

### D11. Doctor as a check registry

```
Check(id, requires: tuple[str, ...], run: Callable[[DoctorContext], list[Finding]])
Finding(check, severity: error|warning|info, message, remediation)
Report(results: [CheckResult(id, status: passed|warning|failed|skipped)], findings, facts)
```

`run_checks(context, checks)` executes checks in registration order. A check whose `requires` include a failed or skipped check is recorded as `skipped` without findings. `DoctorContext` carries the root, layout and lazily computed, cached values (loaded configuration, adapter, detected version) so checks do not repeat work, and a `facts` dictionary that checks fill for the JSON output (resolved stages, digest, OpenSpec details).

Checks in this change, in order: `repository.root`, `project.layout`, `config.valid`, `config.legacy`, `routing.stages`, `openspec.executable`, `openspec.version`, `openspec.root`, `openspec.schema`, `openspec.responses`, `openspec.workflows`. `openspec.root` checks that the OpenSpec directory exists; `openspec.responses` decodes `list --json` and checks that OpenSpec resolved that same root. A classified error raised inside a check becomes an error finding of that check, with a generic remediation when the error carries none, so every error and warning finding is actionable. When the project is not initialized, `project.layout` fails and the configuration checks run against the bundled defaults, so the OpenSpec checks still report useful results.

`Report.blocking` returns the error findings. Doctor exits with 4 when it is non-empty and 0 otherwise; item 003's preflight will call `run_checks` and raise `IncompatibleEnvironmentError` on the same condition. A module-level `default_checks()` returns the ordered list, and later items append to it.

- *Alternative: doctor exits with 2 for an invalid configuration.* Rejected: doctor aggregates many findings in one run, so a single "environment not ready" code (4) is clearer; commands that load the configuration directly still exit with 2.

### D12. Base `init`

Order of work, with no mutation before step 4:

1. Discover the root (D4).
2. Check conflicts: each layout path, if it exists, must be a directory inside the root (D5); an existing `config.yaml` must load.
3. Check OpenSpec: executable found, version not `unsupported`, OpenSpec root directory present and accepted (D9). Missing workflow skills produce a warning that points to `doctor`, not a failure, following section 3.1 of the specification.
4. Create missing directories; write `config.yaml` from the template bytes only if absent; update `.gitignore`.
5. Print the summary (text or `--json`).

`.gitignore` handling: the entry is `sinsekvo/.runtime/`. The file is treated as already ignoring it when any line, stripped, equals `sinsekvo/.runtime/`, `sinsekvo/.runtime`, `/sinsekvo/.runtime/` or `/sinsekvo/.runtime`. Otherwise the entry is appended, adding a line break first when the file does not end with one and using the file's existing line-ending style. The write is atomic.

`init --json` is provided although section 10 lists `init` without it; it costs nothing and makes the result checkable by agents and tests.

### D13. Test infrastructure

- `tests/fixtures/`: `git_repo` (temporary repository created with `git init`), `openspec_repo` (adds a minimal OpenSpec root), `initialized_repo` (adds the Sinsekvo layout through the real `init` code path), and `home_dir` (redirects `HOME`).
- **Fake OpenSpec** (`tests/fixtures/fake_openspec.py`): a Python script installed as an executable named `openspec` in a temporary directory that the fixture puts first on `PATH`. The search path is used instead of `openspec.executable` because `init` must find the executable in a repository that has no configuration yet. By default it derives realistic responses from the repository's `openspec/changes/` tree, in the shapes recorded in the Context table. A scenario file next to the script overrides behavior per command for failure injection: fixed stdout, stderr, exit code, a reported version, malformed JSON, or a delay. It implements `archive` as a dated move so later items can inject archive side effects, and appends every invocation to a log that tests can assert on.
- **Contract tests** (`tests/contract/`, marker `contract`): run the adapter against the real executable in a temporary repository. They are skipped when `openspec` is not on `PATH`, unless `SINSEKVO_REQUIRE_OPENSPEC=1`, in which case absence is a failure; CI sets that variable. One contract test runs the same decoder assertions against the fake, so the fake cannot drift from the real shapes unnoticed.
- **Packaging test** (marker `packaging`): runs `uv build` into a temporary directory and inspects the wheel and sdist; skipped when `uv` is unavailable.
- A test asserts that the OpenSpec version pinned in `.github/workflows/ci.yml` is one of the tested releases in `compat.py`, keeping the pin and the matrix in step.

### D14. CI and developer guidance

`.github/workflows/ci.yml`: matrix of `ubuntu-latest` and `macos-latest` with Python 3.12, 3.13 and 3.14; steps install uv, Node and `@fission-ai/openspec@2.2.0`, run `uv sync --locked`, then the four gates with `SINSEKVO_REQUIRE_OPENSPEC=1`.

`CLAUDE.md` states the development commands, the four gates, the module conventions of this design, how to make `openspec` available in non-interactive shells, that Sinsekvo is exercised only in temporary repositories, and that commit messages carry no AI attribution. `openspec/config.yaml` gains a short `context` naming the specification, the stack and the gates.

## Risks / Trade-offs

- [Whether Claude Code discovers skills in `.agents/skills/` is not verified here; OpenSpec writes its Claude skills there for project scope] → Discovery reports the path and scope of every skill it finds, so the result is inspectable; item 005 verifies host discovery paths against the Claude Code documentation and adjusts the search list, which is plain data.
- [The fake OpenSpec could diverge from the real CLI] → A contract test applies the same decoders to both, and CI runs it against the pinned release.
- [Upstream changes a response shape in a patch release] → Strict decoders fail loudly with exit code 4 and name the field; the matrix marks such releases `untested` with a warning beforehand.
- [Contract tests are skipped locally when nvm is not loaded, hiding a regression until CI] → `CLAUDE.md` documents loading nvm, and the tasks require one local run with the real executable before the change is considered implemented.
- [The CI workflow cannot be executed locally] → Its YAML is parsed in a test and its pinned OpenSpec version is checked against the matrix; the first real run happens when the branch is pushed, which this change does not do.
- [The packaging test needs network access the first time, to fetch the build backend] → It is a separately marked test; a failure caused only by missing network is reported as such rather than hidden.
- [The minimal Codex rule may not match the mapping schema item 005 chooses] → The rule lives in one function of the router and is covered by its own requirement, so replacing it is a contained change.
- [Developing on Python 3.13 while supporting 3.12] → Ruff and mypy target 3.12, and the CI matrix runs 3.12.

## Open Questions

None that affect the specs, the approach or the tasks. Whether to publish under MIT is the owner's decision before any release; the license file can be replaced until then.

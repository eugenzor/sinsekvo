# Design

## Context

See `proposal.md` for the motivation. This is item 007 of `plan.md`; items 001 to 006 are complete, and their decisions are recorded in the designs under `openspec/changes/archive/`. The exploration for this item read the specification from top to bottom, had the 2,829 tests mapped to AC-01 to AC-48, had sections 3 to 13 compared with the code statement by statement, and ran four experiments in temporary directories. Its findings shape the design:

- **Acceptance scenarios.** No scenario is without evidence. AC-27 lacks its defining test (no test installs the wheel into a clean environment). AC-02, AC-04, AC-23 and AC-36 are demonstrated in full only by the stored real session `docs/smoke/2026-12-07-claude-code/`. For AC-04, AC-12, AC-13, AC-14, AC-16, AC-24, AC-25, AC-28, AC-29, AC-34, AC-44, AC-47 and AC-48 one clause of the expected result is asserted only indirectly or not through the command line.
- **Specification review.** About 350 normative statements conform. One defect: `approve_plan` (`src/sinsekvo/execution/approval.py`) treats a missing `state.json` as "never approved" and writes a new state at revision 1 even when `events.jsonl`, evidence or intents exist; only `run start` checks for such records (`observation.runtime_traces`). About thirty deviations exist, most already recorded in earlier designs, none collected in one place.
- **Packaging.** `pyproject.toml` has no classifiers, keywords or URLs. `resources/schemas/` of section 15 does not exist. The declared minimums are wrong: PyYAML 6.0 has no build for Python 3.12 (`uv pip install --resolution lowest-direct` fails in its build backend), and with Typer 0.12.0 the command line fails with `RuntimeError: Type not yet supported: str | None`; Typer releases up to 0.15.0 fail against the Click release the resolver selects.
- **Security.** The package has one `subprocess` call site (`core/process.py`, `shell=False`), no network import except `socket.gethostname()` in `persistence/lock.py`, and stores the run token only as a digest. Blocker messages copy the `summary` of an evidence file and OpenSpec's decoded validation issue messages; the standard output and standard error of Git and OpenSpec reach only error messages on stderr.
- **Performance.** On a 300-item plan, `status` and `list` take 0.37 s before any item started and 0.62 to 0.77 s when all 300 are completed (subprocess wall-clock on the development machine; `state.json` is then 7 MB). Driving 300 items through the simulated agent takes 26 minutes, so the measured state cannot be produced that way inside the suite.
- **Environment.** uv 0.12.3 has `uv audit`; on 2026-12-07 it reported no known vulnerability in the 25 locked packages. `https://pypi.org/pypi/sinsekvo/json`, `https://pypi.org/simple/sinsekvo/` and the TestPyPI lookup answered 404 on 2026-12-07. The remote is `github.com/eugenzor/sinsekvo`. Claude Code 2.1.332 and OpenSpec 2.3.0 are installed; CI pins OpenSpec 2.2.0; Codex is not installed.

## Goals / Non-Goals

**Goals:**

- Every claim of this item is backed by a test or a dated command result that a reviewer can repeat.
- Documents that state facts about the code (commands, exit codes, configuration keys, tested versions) are checked against the code, so they cannot drift silently.
- The defects found are fixed at their cause with a regression test each.

**Non-Goals:**

- No change to the bytes of the six skills, five command wrappers and five worker templates (decision D6).
- No new real agent session and no Codex session.
- No new command, option, exit code or output member.
- No performance optimization (decision D14).
- No upload, tag, push or release, and no workflow that could perform one.

## Decisions

### D1. The acceptance matrix is a table that a test parses

`docs/acceptance.md` holds one Markdown table with the columns `ID`, `Scenario`, `Evidence` and `Limits`, followed by a short section that explains the two evidence kinds. An evidence cell lists references separated by `<br>`:

- a test: an inline code span `tests/<path>.py::<test_name>` (or `::<Class>::<test_name>`);
- a record check: an inline code span with the path of a stored summary, `docs/smoke/<record>/summary.md`, followed by the check's text in double quotes, exactly as the `Checks` table of that summary states it.

`tests/fixtures/acceptance.py` parses the document with markdown-it-py (table rule enabled) and the scenario table of the specification, and returns problems: a missing, extra or misordered ID, a scenario text that differs from the specification, a row without evidence, a test whose file or function does not exist (resolved by parsing the test file with `ast`, so nothing is imported and a parametrized test counts once), a summary that does not exist, and a check that the summary does not list with `passed`. `tests/unit/test_acceptance_audit.py` asserts that the real document has no problem and, on altered copies, that each problem kind is reported.

*Why a table and `ast`:* the user asked for one row per scenario; resolving by `ast` needs no collection run and fails exactly when a referenced test is renamed or removed. *Alternative considered:* collecting node IDs with pytest inside a test, rejected because it is slow and recursive.

### D2. What counts as evidence

A test counts only for the clause it asserts. The `Limits` column says what is demonstrated by the real session only and what no evidence can show. Known limits to state: AC-02 has no deterministic demonstration (the simulated agent has no explore or propose workflow; tests guard the skill text and `plan record`); AC-20 is tested with synthetic bundles because only one release exists; AC-23 and AC-36 record the effective model from the host's stream, while the effective effort is `unknown` in all sixteen attempts of the record because Claude Code does not state it as a level.

### D3. Tests that close the gaps

Each is added to the test module that already covers the area, driven through the command line (`run_cli` or `invoke_cli`) as the existing tests are.

| AC | New assertion | Module |
| --- | --- | --- |
| AC-04 | Item 002 modifies the capability item 001 added: the base specification exists before 002's Explore, `run context` names 001's archive, and the merged base specification holds 002's version | `tests/integration/test_end_to_end.py`, with a per-item capability option on the simulated agent |
| AC-12 | A configured final check reported with a nonzero exit code keeps the plan non-complete and `archive` refuses | `tests/integration/test_completion.py` |
| AC-13 | A deleted installed `sinsekvo-verify` skill: `doctor` exits 4, `run start` exits 4 without a run | `tests/integration/test_run_preflight_assets.py` |
| AC-14 | Every command with a plan or item ID refuses unsafe identifiers before writing (shared with D13) | `tests/integration/test_entry_points.py` |
| AC-16 | Repeated `status --json` of a completed plan: identical output, content and modification times unchanged | `tests/integration/test_status_cli.py` |
| AC-24 | `run start` with a restricted `availableModels` exits 4 without a run | `tests/integration/test_run_preflight_assets.py` |
| AC-25 | `update` against a run started by `run start`: exit 5; state, events, manifest and managed files unchanged | `tests/integration/test_update.py` |
| AC-28 | `run start` with `agent.provider: codex` and no mapping exits 4 | `tests/integration/test_run_preflight_assets.py` |
| AC-29 | One mixed listing in text and JSON: scope, counts, relative time, completion date, order | `tests/integration/test_list_cli.py` |
| AC-34 | Start of a completed and of an archived plan compared with `tree_snapshot` (content and modification time), archive included | `tests/integration/test_apply_table.py` |
| AC-44 | After an interruption following the upstream archive, and after exhausted verification, the box is unchecked and `list`/`status` do not count the item | `tests/integration/test_interruptions.py`, `tests/integration/test_end_to_end.py` |
| AC-47 | Item title, goal and criterion edits refuse `run start` and `run transition` with exit 6 | `tests/integration/test_transitions.py`, `tests/integration/test_run_session.py` (parametrized) |
| AC-48 | A corrective item whose box is already checked does not start | `tests/integration/test_plan_approve_cli.py` or `test_run_session.py` |

If a new test shows behavior that differs from the specification, the behavior is fixed at its cause in this change, with the test as its regression test; a test is never weakened to pass.

### D4. The specification review is a document with a completeness check

`docs/spec-review.md` has one H2 per top-level section of the specification and one table row per numbered section and subsection (53 headings today) with: the number, the title, a status (`implemented`, `implemented with deviation`, `informative`, `not implemented by design`), where it is implemented (module, spec in `openspec/specs/`, or skill) and the IDs of its deviations. `not implemented by design` is allowed for 2.2 and 18 only. A `Deviations` table gives each deviation an ID (`DEV-01` …), the section, the specification's wording, what Sinsekvo does, the reason, and where it was decided (an archived design, or this change).

`tests/unit/test_spec_review.py` reads the numbered headings of the specification from its Markdown tokens and fails when a number has no row, a status is outside the vocabulary, `not implemented by design` is used elsewhere, a row names an unknown deviation ID, or a deviation is referenced by no row.

The review is written during implementation by reading each section again. The findings of the exploration are its starting list, to be verified one by one against the code and not copied:

- Sections 3 to 5 and 12: no conversion command for legacy plans (no earlier release exists); the baseline of a dirty worktree is recorded but conflicts are assessed by the developer, not the command line; Codex assets are installed while Codex is unsupported; `.agents/skills/` is written by the Codex adapter only; command wrappers live in `.claude/commands/sinsekvo/`; rendered definitions carry a generated-file comment; `execution.stop_on_failure: false` is refused; "actively executing" means the lock is held; stale definitions are refused more strictly than specified; a provenance mismatch needs a new approval; `--migrate-legacy-verify` drops YAML comments; `codex.models` extends the example configuration; `init` with unmapped Codex stages warns while `update` exits 3; `openspec.profile` and `agent.delegation` select nothing; a full model ID is matched by equality or alias prefix; a provider that does not match the installed adapters is reported by `doctor`, not `init`; the workflow restore advice names the Claude tools; `doctor --json` resolves stages for the provider only; a fresh clone needs `sinsekvo init` again because `sinsekvo/.runtime/` is ignored by Git.
- Sections 6 to 9, 11 and 13: only `proposal.md` is a companion digest input; skill versions are recorded per run; the attempt budget counts per approval; a blocked item is retried when the budget allows; a changed plan is invalidated by the next mutating command, while read-only views report the mismatch; the status text has two more lines than the example; the state document differs in shape from the abbreviated example; the reason of a spec-free change is reported by the propose worker and not checked by a gate; "explicitly approved alternative verification evidence" exists only as a configured check; the verifier computes the implementation diff itself; verification evidence has no artifact-reference member; the content rules of `report.md` and of evidence text are instructions of the skills, not checks of the command line.
- Sections 10, 14 and 15: the command line has more than section 10 lists (`plan record`, `--run-token`, `--final`, `--owner-pid`, `--take-over-lock`, `--acknowledge-provenance`, `--approve-baseline`, `update --migrate-legacy-verify`); the package has more subpackages than the tree of section 15; the effective effort of a worker is not observable in Claude Code.

*Added by the independent verification:* configured checks are run by the verify worker through the host's shell tool, never by the command line, which only compares the evidence's argument arrays and exit codes with the configuration; that is recorded as DEV-30 instead of being changed, because running checks belongs to the worker (section 4.1) and changing how the worker runs them needs new instructions (D6). DEV-22 is user-visible: after `--approve-baseline` the verifier's diff includes the developer's pre-existing work.

A statement of the starting list that turns out to be a missing MVP requirement, not a deviation with a defensible reason, is implemented in this change (within D6) or reported as a blocker.

### D5. `plan approve` refuses when the state is missing over runtime records

In `approve_plan`, when `load_for_update` returns no state and the plan's runtime directory holds records (the same test `run start` uses: a non-empty `events.jsonl`, or a non-empty evidence or intents directory), the command raises a blocked error with the existing code `state.missing` and the remediation `sinsekvo run recover <plan-id>`, before validation and before anything is written. The trace test moves from `reconcile/observe.py` to a place both can import without a cycle (`persistence/runtime.py`, as a method or function over `RuntimePaths`), so there is one definition.

*Why reuse `state.missing`:* it is the code `status` and `run recover` already use for exactly this situation, so the meaning is unchanged. *Why records in the runtime directory only:* checked boxes or completion metadata without any runtime record are a different situation (a new clone), which `run start` already handles; widening the refusal would change the approval of plans in new clones, which is outside the defect.

### D6. The bundled instructions stay byte for byte unchanged

The skills, wrappers and worker templates are the versions the stored real session ran. A changed instruction would be released without a real session behind it, and running a new session costs one to two hours of model usage that this item does not ask for. Therefore every finding that could only be closed by changing an instruction is recorded as a deviation with its reason (D4): the missing verification of a spec-free change's reason, the alternative verification evidence, the artifact references in verification evidence, and the host's per-invocation effort parameter, which the apply skill forbids for the model in words and for the effort only by implication. `tests/unit/test_released_assets.py` already fails if any released asset changes without a new version; this change adds no version.

*Alternative considered:* raising `sinsekvo-verify` and `sinsekvo-apply` to version 2 with the missing sentences. Rejected for this item because the release would then carry instructions no real session has run; it is listed in `docs/release.md` as the first change after the release.

### D7. Dependency minimums are found by bisection and kept by CI

The minimums are determined during implementation, not guessed: in a scratch environment on Python 3.12, install the built wheel together with the four runtime requirements as direct requirements under `--resolution lowest-direct`, run `tests/unit` and `tests/integration`, and raise the minimum of the failing dependency to the lowest release that passes. Known from the exploration: PyYAML needs at least 6.0.1, and Typer needs a release that supports both `X | None` annotations and the Click release the resolver selects (above 0.15.0). `pyproject.toml` then states these minimums, `uv lock` is run, and the lock must change only in its recorded requirement specifiers, not in any locked version.

The CI job `minimum-dependencies` (D11) repeats exactly that installation and runs the suite. The default local suite does not, because the old releases are not in the uv cache and would need the network.

*Alternative considered:* raising every minimum to the locked version. Rejected: it claims less than is true, forces needless upgrades on shared environments, and nothing would keep it true after the next lock update.

### D8. Project metadata

`pyproject.toml` gains: `keywords` (openspec, spec-driven development, agents, orchestration, cli); `classifiers` — `Development Status :: 3 - Alpha` (first release, one host proven by one real session), `Environment :: Console`, `Intended Audience :: Developers`, `Operating System :: POSIX :: Linux`, `Operating System :: MacOS`, `Programming Language :: Python :: 3` with `3.12`, `3.13`, `3.14` and `3 :: Only`, `Topic :: Software Development`, `Typing :: Typed` only if a `py.typed` marker is shipped (it is not today, so the classifier is omitted); `[project.urls]` with Homepage, Repository, Issues and Changelog under `https://github.com/eugenzor/sinsekvo`. No `License ::` classifier, because `license = "MIT"` is a license expression. The version stays `0.1.0`. The sdist `include` list gains `/CHANGELOG.md`.

Tests in `tests/integration/test_packaging.py` read the built wheel's `METADATA` and compare the Python classifiers with the CI matrix and with `requires-python`.

### D9. Schemas are generated from the models and checked for drift

`src/sinsekvo/resources/schemas/` holds one `<kind>.schema.json` for: `config` (`SinsekvoConfig`), `installation` (the manifest), `metadata` (plan metadata), `state` (`PlanState`), `event` (`Event`), `intent` (`IntentRecord`), `lock` (`LockRecord`) and `evidence` (the union of the five evidence kinds). Each document is the model's JSON Schema in validation mode with aliases, with `$schema` (draft 2020-12) and a `title`, serialized with sorted keys, two-space indentation and a final newline.

The generator is `tests/fixtures/schemas.py` (the list of kinds with their models, the rendering, and `python -m tests.fixtures.schemas` to rewrite the documents). `tests/unit/test_schemas.py` asserts that every bundled document equals the rendering, that the directory holds exactly the listed kinds, and that the check fails on an altered model. The packaging tests assert that the wheel and the sdist carry every document.

*Changed during implementation:* the minimum-dependency run showed that Pydantic 2.7 renders the same models with other keywords than the locked release (`enum` beside `const`, no `propertyNames`). The documents are rendered with the locked Pydantic, so the byte comparison runs only when the installed Pydantic is the locked one; the members and required members of every object are compared on every version, which is what a model change alters.

*Why in the tests and not in the package:* nothing in the command line reads a schema, so a generator in `src/` would be dead code there; the documents are data. *Why not in `resources/index.json`:* the index describes what the installer puts into a repository, and schemas are not installed. *Why no validation of real files against the schemas:* that needs a JSON Schema validator, a new dependency; the models themselves validate every file the command line reads, and the drift check ties the documents to the models. *Limit, stated in the README:* a schema expresses the structure, not the rules that validators add in code (for example that a check's `result` matches its exit code).

### D10. The clean-environment test

`tests/fixtures/distributions.py` provides two session-scoped fixtures, registered in `tests/conftest.py`: `distributions` (moved from `tests/integration/test_packaging.py`, so the wheel is built once per session) and `clean_install`, which

1. creates an environment with `uv venv --python <major.minor of the running interpreter>` in a temporary directory outside the repository;
2. writes the locked runtime versions with `uv export --frozen --no-dev --no-emit-project --no-hashes` and installs the wheel with `uv pip install --python <env> --constraint <file> <wheel>`;
3. returns the environment's `bin` directory and a runner that starts a program from it with a working directory outside the source tree, `PATH` led by that `bin`, a temporary `HOME`, and without `PYTHONPATH`, `VIRTUAL_ENV` and the variables of an enclosing agent session.

`tests/contract/test_clean_install.py` (markers `contract` and `packaging`) asserts the scenarios of "Built wheel works in a clean environment": version, help, the module file inside the environment, every bundled file read through the installed package and compared with the source tree, and `sinsekvo init` then `sinsekvo doctor` in a repository that the real `openspec init --tools claude --scope project` prepared, with the installed files compared against `tests/fixtures/release.py`.

*Why constraints from the lock:* the test must be deterministic and must not fail because a dependency published a release that day; the minimums are covered by D7 and CI. *Why a contract test:* "a fresh OpenSpec repository" means the real `openspec init`, which only the contract tests use. *Skipping:* without `uv` the fixtures skip, unless `SINSEKVO_REQUIRE_UV=1`, in which case they fail; without `openspec` the existing `SINSEKVO_REQUIRE_OPENSPEC=1` rule applies. CI sets both.

### D11. CI workflow

`.github/workflows/ci.yml` keeps its triggers, its read-only permission and the job `test` (Linux and macOS, Python 3.12 to 3.14, pinned OpenSpec 2.2.0, `uv sync --locked`, the four gates), which gains `SINSEKVO_REQUIRE_UV: "1"`. `uv run pytest` there already selects the contract tests and the packaging tests, so the clean-environment test runs in all six jobs on the job's Python. Three jobs are added, each on `ubuntu-latest`:

- `openspec-releases`: a matrix over every tested OpenSpec release other than the pinned one (today `2.3.0`), on the Python of `.python-version`; installs that release and runs `uv run pytest -m contract`.
- `minimum-dependencies`: Python 3.12, the pinned OpenSpec; installs the project's runtime requirements under `--resolution lowest-direct` with pytest into a fresh environment, installs the project without dependencies, and runs pytest from that environment.
- `audit`: `uv audit --locked`.

`tests/unit/test_ci_workflow.py` is extended: the releases installed across all jobs equal `TESTED_RELEASES` (the existing "exactly one pin" assertion becomes "exactly one pin in the `test` job"); the `minimum-dependencies` job uses the declared minimum Python and the lowest-direct resolution; the `audit` job runs the audit with `--locked`; no step of any job contains an upload, publish, push, tag or release command, and no job requests a write permission; the Python classifiers equal the matrix.

*Why every tested release:* the compatibility matrix says "tested"; a release that only one developer machine ran is not tested in a repeatable way. *Why separate jobs instead of a larger matrix:* twelve full jobs would double CI time for a difference that only the contract tests can show.

### D12. Documentation and its checks

- `README.md`: the sections of "README covers the use of the tool", written for a developer who has never seen Sinsekvo. The command-line reference is a table of every command with its purpose and options, followed by the exit code table. The configuration reference is a table of every key path with default and meaning. Links are absolute (`https://github.com/eugenzor/sinsekvo/blob/main/...`), because the README is the long description on the package index.
- `docs/compatibility.md`, `CHANGELOG.md` (format of Keep a Changelog, one entry `0.1.0` marked unreleased, no date), `docs/release.md` (D15).
- The specification: only line 14 changes, from `| Status | Proposed, not implemented |` to `| Status | MVP implemented in Sinsekvo 0.1.0; not published |`. The file's SHA-256 before the change is `3f3a1e4581d070d31ab3113dba6001c807d019ae9a28de97ab91eab034c1da3a`; the check restores the original row in memory and compares the digest with that constant.
- `CLAUDE.md`: a "Release conventions" section (which documents are checked against what, the two `REQUIRE` variables, the schema generator, the audit command) and the new commands in its table.

`tests/unit/test_documentation.py` checks: the README's sections; its `sinsekvo` commands and options with `check_document` and `command_tree` of `tests/fixtures/instructions.py`, and that every command path of the tree is named; the exit code table against `ExitCode`; every key path of the bundled configuration template with its default; that every link target is absolute or an anchor; the compatibility matrix against `SUPPORTED_RANGE`, `TESTED_RELEASES`, the stored summary's host, OpenSpec version and date, and the Python classifiers; the changelog's newest version against the package version; the specification's digest rule. Each check has a test on an altered copy that shows it fails.

### D13. Security checks

- **Static** (`tests/unit/test_security_static.py`): walk `src/sinsekvo/**/*.py` with `ast`. `subprocess` may be imported by `core/process.py` only; no call may pass `shell=True`; `os.system`, `os.popen`, the `os.exec*`, `os.spawn*` and `os.posix_spawn*` families, `pty`, `commands`, `eval` and `exec` are refused everywhere; the modules `http`, `urllib.request`, `ftplib`, `smtplib`, `poplib`, `imaplib`, `telnetlib`, `xmlrpc`, `ssl`, `asyncio`, `requests`, `httpx`, `aiohttp` and `urllib3` may not be imported; `socket` may be imported by `persistence/lock.py` only and used there for `gethostname` only. The runtime dependencies in `pyproject.toml` are exactly the four known ones. Self-tests feed the walker synthetic sources with each violation.
- **Runtime network guard** (`tests/fixtures/network_guard.py`, `tests/integration/test_no_network.py`): a directory with a `sitecustomize.py` is put first on `PYTHONPATH` of every child process. It installs an audit hook (`sys.addaudithook`) that, for the `socket.connect`, `socket.connect_ex`, `socket.sendto`, `socket.sendmsg`, `socket.getaddrinfo`, `socket.gethostbyname`, `socket.gethostbyaddr`, `socket.getnameinfo`, `http.client.connect` and `urllib.Request` events, appends a line to a log file and raises, and it appends `sys.orig_argv` of each process to a second log. *Changed during implementation:* the first draft replaced the socket functions; audit events cover the same calls and also those made through C-level paths and the standard library's HTTP clients, without patching any object. The test drives a complete initiative with the simulated agent in subprocess mode plus every remaining command, then asserts that the attempt log is empty, that the set of `sinsekvo` command paths in the argument log equals the command tree, and, in a separate test, that a child process that connects under the guard is logged. `socket.gethostname` stays untouched: it reads the local host name.
- **Stored records** (`tests/integration/test_stored_records.py`): the same kind of run with a marker value in an environment variable, and with the fake OpenSpec writing a second marker to standard error on every call and beside its JSON on a failing call (a new, off-by-default control of `tests/fixtures/fake_openspec.py`; the parity tests stay unchanged). The run includes a blocked stage and `run recover`. Afterwards no file under `sinsekvo/` and no captured standard output contains the run token or either marker. If a marker is found, the place that stored it is changed to store a reference or a decoded field instead.
- **Entry points** (`tests/integration/test_entry_points.py`): for every command of `command_tree()` that has a plan ID or item ID parameter, build a minimal invocation and run it with each unsafe value; assert exit code 2, the code `identifier.invalid`, and an unchanged repository, home directory and parent directory. A command with such a parameter that the test's table does not know fails the test. Evidence paths, run IDs, lock IDs, the provenance digest and the approval digest get one test each with path-like and shell-like values.
- **Audit**: `uv audit --locked` in CI (D11) and its dated result in `docs/release.md`.

*Why a `sitecustomize` guard:* it observes real processes started exactly as a user starts them, including the fake OpenSpec, without changing the package. *Alternative considered:* running under a network namespace, rejected because it is not available on macOS runners or without privileges.

### D14. Performance measurement without optimization

`tests/fixtures/large_plans.py` builds a plan of `n` chained items with the first `completed` of them completed, in seconds: it writes `plan.md` (boxes ticked with `write_marker`), the archive directory and merged base specification of each completed item, one verification evidence file per item with a fingerprint computed by `verification/fingerprint.py`, the completion intents, the events and a `PlanState` assembled from the record models with every digest computed by the package's own functions, and with `completed == n` the final acceptance, `report.md` and the completion record. Nothing is copied from a recorded run.

Two tests guard the builder: a two-item plan built by it and the same plan completed through the command line give the same `status --json` apart from timestamps, IDs and digests of content that differs by construction; and `run reconcile --json` on the built 300-item plan reports no finding. `tests/integration/test_performance.py` (marker `performance`) then runs `status`, `status --json`, `list`, `list --json` and `run reconcile --json` as subprocesses on the plan with 0 and with 300 completed items, takes the best of three runs each, and asserts less than 2.0 s.

*Why no optimization:* the measured worst case is 0.77 s, 2.6 times inside the limit. *Why best of three:* a wall-clock limit on shared CI runners needs protection against a single slow start; the limit itself is not relaxed. *Why not measure transitions:* the plan's criterion names status and list; a transition's time in the suite is dominated by the fake OpenSpec's process starts, so a limit would measure the fake. The exploration's figures (0.34 s per command at the start of a 300-item plan, 0.63 s near its end, in process) are recorded in `docs/spec-review.md` under section 14.

### D15. Release preconditions

`docs/release.md` records: the name lookup (the three addresses, HTTP 404 each, the date, and that an unregistered name is reserved only by the first upload and may still be refused for similarity); the license (MIT in `LICENSE` and the metadata; final confirmation is the owner's, as section 19 says "pending owner decision"); the compatibility matrix; the security checks with the audit's command, date and output; the acceptance audit; the clean-environment test; the minimum-dependency run. It lists the owner's open decisions (license confirmation, any trademark check, publishing) and the release steps in order, none performed. During implementation the lookup and the audit are repeated and the document carries the results of that day.

The lookup is `curl` with no credentials against the public JSON and simple-index addresses. It is not a test: the suite makes no network request about the name.

### D16. Order of work

Fix the defects first (D5, D7), so every later test runs against the corrected package; then packaging (D8 to D10), CI (D11), the security and performance tests (D13, D14), the gap tests (D3), and last the documents that cite all of them (D1, D4, D12, D15). Each group lands its own tests.

## Risks / Trade-offs

- [The wall-clock limit is flaky on a slow CI runner] → best of three runs, a limit 2.6 times above the measured worst case, and subprocess measurement so that the figure is what a user sees. If a runner still exceeds it, the profile of the exploration names the first candidates (state validation, the plan's Markdown parse).
- [The builder of D14 produces a state the engine would not produce, so the measured time is not that of a real plan] → the two guard tests (equivalence with a real two-item run, no finding at 300 items).
- [The clean-environment test needs the uv cache or the network for the locked dependencies and the build backend] → the same already holds for the existing packaging tests; versions are pinned by the lock, and CI always has both.
- [`uv audit` is marked experimental in uv 0.12.3 and its interface may change] → the command is in one CI step and one line of `CLAUDE.md`; a changed interface fails that job visibly and is a one-line fix. `uvx pip-audit` against `uv export` is the documented fallback.
- [A new advisory turns the audit job red on an unrelated pull request] → intended: the release must not carry a known vulnerability; `docs/release.md` describes how to record an advisory that does not apply.
- [Raising Typer's minimum past a release that an environment pins] → Sinsekvo is installed as an isolated uv tool, so its dependencies conflict with nothing else.
- [The network guard patches Python's `socket` only; a native library could connect without it] → the static check proves that the package imports no such library and the four dependencies are pure-Python or parsers; Git and OpenSpec are separate programs whose network behavior the specification leaves to them.
- [Documents checked against code can still be wrong in prose] → the independent verification before the archive reads them against the specification.
- [Deviations recorded instead of fixed (D6) leave four statements of sections 11 and 13 unenforced by a gate] → each is listed with its reason in `docs/spec-review.md` and among the known limitations of the README, and the follow-up is named in `docs/release.md`.
- [The digest constant of the specification (D12) blocks legitimate later edits] → that is the user's instruction for this item; a later change that edits the specification updates the constant in the same commit.

## Migration Plan

There is nothing to migrate: no persisted format, command or installed asset changes. `plan approve` newly refuses one corrupt situation and names the recovery command. The change is one commit on the current branch; reverting it restores the previous state.

## Open Questions

None that change the specs, the approach or the tasks. The exact minimum versions (D7) are an outcome of the implementation's bisection, not an open decision.

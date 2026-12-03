# Sinsekvo

Sinsekvo is a Python CLI that orchestrates sequences of OpenSpec changes. The governing document is `docs/sinsekvo-specification-v0.5.md`. `plan.md` lists the implementation items; each is one OpenSpec change, and the requirements already delivered are in `openspec/specs/`.

## Commands

| Purpose | Command |
| --- | --- |
| Install dependencies into `.venv` | `uv sync` |
| Run the CLI from the source tree | `uv run sinsekvo --help` |
| Lint | `uv run ruff check .` |
| Check formatting | `uv run ruff format --check .` |
| Type check | `uv run mypy` |
| Test | `uv run pytest` |
| Apply formatting | `uv run ruff format .` |
| Contract tests against the real OpenSpec only | `uv run pytest -m contract` |
| Build the wheel and sdist | `uv build` |

The four quality gates are lint, formatting, type check and test. All four must pass before a change is finished.

## Real OpenSpec in tests

Contract tests run the adapter against the real `openspec` executable. They are skipped when it is not on `PATH`, which is the case in non-interactive shells where nvm is not loaded. Before finishing a change, load nvm and require the executable so nothing is skipped:

```bash
. ~/.nvm/nvm.sh
SINSEKVO_REQUIRE_OPENSPEC=1 uv run pytest
```

CI sets `SINSEKVO_REQUIRE_OPENSPEC=1` and installs the OpenSpec release pinned in `.github/workflows/ci.yml`. That release must be listed in `TESTED_RELEASES` in `src/sinsekvo/openspec/compat.py`; a test enforces this.

## Code conventions

- Every command is decorated with `@command_errors` and raises a `SinsekvoError` subclass from `errors.py`; the subclass decides the exit code. Never call `sys.exit` or print a stack trace.
- A command that supports `--json` names the parameter `json_output` and prints its result with `emit_json`. Diagnostics go to stderr through `diagnostic`.
- Identifiers go through `core/identifiers.py` and repository paths through `core/paths.py` before any filesystem access.
- Files are rewritten with `atomic_write_bytes`. External programs run through `run_command` with an argument array, never through a shell.
- Everything Sinsekvo knows about OpenSpec's command line lives in `src/sinsekvo/openspec/`. Decode its JSON with the models in `models.py`; do not read raw dictionaries elsewhere.
- New environment checks are added to `default_checks()` in `diagnostics/checks.py`, so `doctor` and execution preflight both run them.
- Defaults live only in `resources/templates/config.yaml`.
- Register a command only when its behavior is implemented. No placeholders, stubs or TODOs.

## Plan conventions

- Everything Sinsekvo knows about the plan grammar lives in `src/sinsekvo/plans/`. Only `blocks.py` imports markdown-it-py; the other modules work on its top-level blocks.
- No regular expressions in `src/sinsekvo/plans/`. Structure comes from Markdown tokens, and exact forms (the completion line, the fence delimiters) are compared with literal bytes of the token's source line.
- Plan problems are diagnostics, not exceptions. A new rule needs a code constant in `plans/diagnostics.py` (also listed in `ALL_CODES`), a fixture in `tests/fixtures/plans/invalid/` and its entry in `tests/fixtures/plan_corpus.py`. A code is never reused for a different meaning.
- Positions are byte offsets into the file, computed by `plans/source.py`, never offsets into decoded text.
- `plan.md` is changed only through `write_marker` in `plans/completion.py`, which changes one byte. Nothing reformats, converts or rewrites a plan, and `plan validate` writes nothing.
- A change of the digest inputs or framing in `plans/digest.py` needs a new `DIGEST_VERSION`.

## Execution conventions

- `state.json` changes only through the transition builder: `next_state` copies the state with the next revision and a new transition, the caller adjusts the copy, and `persist` writes it atomically and then appends its event. Only the first approval builds a state from scratch. Nothing else writes `state.json` or `events.jsonl`.
- Every mutating command uses the lock protocol in `persistence/lock.py`: one-shot commands (`plan approve`, `plan record`) hold a `command_lock`; `run start` acquires a run lock; every other run command presents the run ID and token through `verify_run_owner` and works under `state_mutex`. No lock is ever removed because of its age.
- Write the intent record before a stage whose worker mutates the repository or OpenSpec, and order completion as intent, state, event, then `plan.md` or `metadata.json`.
- The CLI runs only read-only Git and OpenSpec commands. `execution/worktree.py` is the only module that names `git` (`rev-parse`, `status`, `ls-files`); the OpenSpec adapter has no mutating method. The CLI never resets, cleans, checks out, stashes or rolls anything back.
- A change of the evidence schema needs a new `EVIDENCE_SCHEMA_VERSION`, and a change of the fingerprint inputs or framing a new `FINGERPRINT_VERSION`, like `DIGEST_VERSION` for plans.
- `tests/fixtures/agent.py` is the simulated Apply skill. Engine scenarios drive it in process (`invoke_cli`); end-to-end tests drive it through `run_cli` with the Git wrapper and check that Sinsekvo only read Git and OpenSpec.

## Test conventions

- `tests/unit` needs no executable; `tests/integration` uses the fake OpenSpec from the `fake_openspec` fixture; `tests/contract` uses the real one.
- The fake (`tests/fixtures/fake_openspec.py`) must keep answering like the real CLI. `tests/contract/test_fake_parity.py` compares them.
- Command-line tests start the real CLI in a subprocess through `run_cli`, so stdout, stderr and the exit code are observed as a user would see them.
- Tests are type-checked in strict mode like the source.
- The plan fixtures in `tests/fixtures/plans/` are compared byte for byte and are excluded from ruff. `tests/fixtures/plans.py` renders plans for tests that need other sizes, line endings or checkbox states.

## Rules

- Exercise Sinsekvo only in temporary repositories. Never run `sinsekvo init` inside this repository.
- Commit only when asked. Commit messages carry no Co-Authored-By trailer or any other AI attribution.
- Do not push, tag or publish.

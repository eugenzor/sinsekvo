# Proposal

## Why

Items 001 to 005 deliver a deterministic command line and an installer that carries no skill: `resources/index.json` lists five subagent templates with provisional bodies and nothing else. An agent therefore has no instructions for any of the five user workflows of specification section 3.2, and nothing shows that the CLI contract, the installed OpenSpec skills and a real Claude Code session actually work together. This item writes the six skills, the command wrappers and the final worker instructions against the CLI as it behaves today, and proves them in a real session.

## What Changes

- Add six skills to the package resources, each a versioned `SKILL.md`: `sinsekvo-explore`, `sinsekvo-propose`, `sinsekvo-apply`, `sinsekvo-verify`, `sinsekvo-status` and `sinsekvo-archive`. There is no resume skill.
- Add five Claude Code command wrappers (`explore`, `propose`, `apply`, `status`, `archive`) that provide `/sinsekvo:<workflow>` and hand the arguments to the matching skill. Verification gets no wrapper: it is an internal stage.
- Finalize the instructions of the five subagent templates: which installed skill each worker follows, what it may change, how it answers the prompts of an upstream skill without a user, and the report it returns to the parent. Their versions are raised.
- `sinsekvo-explore` investigates an initiative and writes only `exploration.md` in the plan directory.
- `sinsekvo-propose` writes `proposal.md` and the canonical `plan.md`, validates it with `sinsekvo plan validate`, and performs its own discovery when no exploration exists.
- `sinsekvo-apply` is the restartable loop driver: preflight, the approval rule, `run start`, then `run next`, delegation to the named worker with the output of `run context`, inspection of the repository, evidence and `run transition`, with heartbeats, the repair and re-verify loop, the stop conditions, final verification, `report.md` and the release of the lock. It never does a stage's work on its own model.
- `sinsekvo-verify` verifies an item or the finished initiative independently, writes evidence in the engine's schema and changes nothing else.
- `sinsekvo-status` explains `sinsekvo status`; `sinsekvo-archive` runs `sinsekvo archive` for a finished initiative.
- Every skill and worker treats repository text and prompt content as untrusted with respect to permissions, never asks for global auto-approval and never uses an OpenSpec verify skill.
- Static tests: every `sinsekvo` command and flag named in a skill, wrapper or worker exists in the CLI; frontmatter is valid and versioned; every evidence example validates against the engine's schema; the skills are in the built wheel; `init` installs them and `doctor` reports them present and current.
- A real, repeatable end-to-end session in a disposable repository with real OpenSpec: Claude Code is driven headless through explore, propose, apply, status and archive for a three-item initiative, with one deliberate interruption followed by a second apply, under an explicit allow-list of permissions. A sanitized record is stored under `docs/smoke/`.
- Every defect the session exposes is fixed at its root cause, in the skills or in the CLI, with a regression test.
- Codex is not installed on the machine that runs the session, so the documentation states that Codex is not yet supported.
- OpenSpec 2.3.0, on which the recorded session and the contract tests ran, is added to the tested releases beside 2.2.0.

## Capabilities

### New Capabilities

- `explore-workflow`: what the `sinsekvo-explore` skill makes an agent do for an initiative and what it must leave untouched.
- `propose-workflow`: how the `sinsekvo-propose` skill produces a validated plan and proposal without creating changes or editing code.
- `apply-workflow`: how the `sinsekvo-apply` skill starts or continues a plan and drives every stage through the CLI and the native workers until the plan completes, blocks or stops.
- `verify-workflow`: how the `sinsekvo-verify` skill verifies an item or a finished initiative and what evidence it writes.
- `status-workflow`: how the `sinsekvo-status` skill explains a plan's progress without changing anything.
- `archive-workflow`: how the `sinsekvo-archive` skill closes a finished initiative.
- `stage-workers`: the instructions of the five stage subagents: the skill each follows, its boundaries and its report.
- `workflow-safety`: the permission and trust rules that every bundled skill, wrapper and worker states and keeps.
- `agent-session-smoke`: the real end-to-end agent session: its procedure, its permissions, what it checks and the sanitized record it leaves.

### Modified Capabilities

- `asset-bundle`: the release now lists six skills and five command wrappers; skill documents are versioned and well-formed; bundled instructions name only commands and flags the CLI has; evidence examples follow the evidence schema; the release's assets install and diagnose cleanly.
- `package-distribution`: the built distributions carry the six skills and the five command wrappers.
- `plan-validation`: `plan record` applies the plan's recorded ownership of OpenSpec changes like `plan validate` does, so a revised plan with a started item can be recorded (a defect the real session exposed).

## Impact

- New files: `src/sinsekvo/resources/skills/<six skills>/SKILL.md`, `src/sinsekvo/resources/templates/commands/<five workflows>.md`; changed: `resources/index.json` and the five files in `resources/templates/agents/`.
- New tests for the bundle content, the consistency of the instructions with the CLI, the evidence examples and the packaged skills; existing tests that assume a bundle without skills are updated to the real bundle.
- A session harness under `tests/smoke/` (not collected by pytest) with unit tests for its deterministic parts, the procedure and the sanitized record under `docs/smoke/`, and a statement in `README.md` that Codex is not yet supported.
- CLI code changes only where the real session exposes a defect; each comes with a regression test, and with a spec delta when specified behavior changes.
- No new dependency. The deterministic test suite still needs no agent, no network and no AI credentials; the real session needs an installed and authenticated Claude Code and consumes model usage.
- Out of scope: user documentation, the packaging audit and the full acceptance matrix (item 007).

# Sinsekvo — Project Specification

> Plan globally. Implement incrementally.

| Property | Value |
| --- | --- |
| Project | Sinsekvo |
| Package / CLI | `sinsekvo` (proposed; availability unverified) |
| Specification | v0.3.0 — resumable Apply and plan listing |
| Category | Agentic orchestration for spec-driven development (SDD) |
| Foundation | [OpenSpec](https://github.com/Fission-AI/OpenSpec) |
| Target agents | Claude Code first; Codex through a provider-specific adapter |
| Deployment | Local, repository-scoped CLI and agent skills |
| Status | Proposed, not implemented |

## 1. Vision

Sinsekvo (Esperanto for sequence or succession) is an orchestration layer built on top of OpenSpec. It enables an AI coding assistant to explore a complex problem, design a coherent implementation strategy, divide that strategy into a sequence of independently verifiable OpenSpec changes, and execute those changes in order.

OpenSpec owns the specification and implementation lifecycle of an individual change. Sinsekvo owns the lifecycle of the larger initiative: decomposition, sequencing, dependencies, progress, recovery and overall acceptance.

A developer should be able to describe an initiative, review a proposed plan, approve it with a single apply command, and have their existing coding agent execute the entire sequence without manually initiating every OpenSpec change.

### 1.1 Example

A developer requests: “Introduce multi-tenant authentication, organization membership, role-based permissions and an administration UI.”

Instead of producing one enormous OpenSpec change, Sinsekvo creates a plan containing separate, ordered prompts for data modeling, authentication, authorization, administrative APIs and UI, followed by integration verification. Each prompt is processed against the repository as it exists at that moment, after previous changes have been archived.

### 1.2 Design principles

- **Plan globally, specify locally.** Keep cross-cutting decisions in the initiative; defer detailed change specifications to OpenSpec.
- **Agent-native.** Use the developer's existing coding agent and its permissions, context and subscription.
- **OpenSpec-first.** Do not fork OpenSpec, reproduce its artifact generator or directly merge its specification deltas.
- **Sequential and bounded.** Execute one plan item at a time; stop when safe continuation is not possible.
- **Human approval at the initiative level.** Applying an approved plan authorizes its defined scope, not arbitrary future work.
- **Repository-native persistence.** Store readable planning documents and structured progress in files; require no database or hosted service.
- **Evidence before completion.** A task checkbox or agent assertion alone is insufficient to declare an initiative complete.

## 2. Scope

### 2.1 MVP

1. Install and initialize Sinsekvo in an existing OpenSpec repository.
2. Install and update versioned agent skills and model-specific subagent definitions for exploration, proposal, application (including recovery), status and archival. `init` creates the project configuration and plan directories; `update` refreshes managed workflow assets without replacing project data.
3. Explore the problem and record requirements, constraints, options and unresolved questions.
4. Generate a reviewable, validated ordered plan with one dedicated OpenSpec prompt per item.
5. Approve a specific plan revision when applying it.
6. Execute every item through OpenSpec exploration, proposal, implementation, verification and archival using native subagents with independently configured models and reasoning effort.
7. Persist progress after each stage, recover interrupted runs and avoid duplicating completed changes.
8. List all non-archived plans with item counts and activity/completion dates; report detailed progress and final acceptance evidence; archive finished plans explicitly.

### 2.2 Non-goals for MVP

- A replacement for OpenSpec or a new low-level specification format.
- Direct AI provider API calls, model hosting, API keys or AI billing management.
- A standalone autonomous coding daemon or background scheduler.
- Web UI, remote service, database, multi-repository plans or distributed agents.
- Parallel execution, automatic deployment, automatic Git commits or destructive rollback.
- General-purpose project management, issue tracker synchronization or automated PR creation.

## 3. User experience

### 3.1 Installation

Python package distributed through PyPI, subject to package name availability. Install the CLI as an isolated uv tool:

```bash
npm install -g @fission-ai/openspec
uv tool install sinsekvo
cd my-project
openspec init                 # only if not already initialized
sinsekvo init
sinsekvo doctor
```

Sinsekvo checks for an existing compatible OpenSpec installation and repository, then installs its own workflow assets. It must not silently install, upgrade or reconfigure OpenSpec. If required workflows are missing, `doctor` explains how to restore them.

### 3.1.1 Initialization

`sinsekvo init` initializes the current repository. With no flags, Claude Code is the default target. `--tools claude,codex` explicitly selects both adapters when supported. The command must:

1. Discover the repository root and check OpenSpec compatibility.
2. Create `sinsekvo/`, `sinsekvo/plans/`, `sinsekvo/archive/` and `sinsekvo/.runtime/` if absent.
3. Create `sinsekvo/config.yaml` from the bundled defaults in Section 12 only if it does not exist.
4. Install the bundled Sinsekvo skills and render project-local subagent definitions from the configuration.
5. Record the installed asset versions, paths and SHA-256 digests in `sinsekvo/.installation.json` and update `.gitignore` idempotently.
6. Print installed adapters, skills, configuration path and next steps, including any required agent-session restart.

Repeated initialization preserves existing plans, configuration and user-managed assets. Conflicts or incompatible settings must be reported before replacing any existing files.

### 3.1.2 Updating

```bash
# Fetch the newest published Sinsekvo package (including its bundled skills).
uv tool upgrade sinsekvo

# Refresh this repository to the skills and subagents in that release.
sinsekvo update
```

`sinsekvo update` synchronizes installed Sinsekvo skills and generated subagents with the latest versions bundled in the currently installed package. The package upgrade and repository asset update are deliberately separate: the latter is deterministic, works offline and never silently self-upgrades. `sinsekvo update --check` reports whether project assets are outdated relative to the installed package without changing files.

The command must discover the previously initialized adapters, validate the existing configuration, compare asset checksums, refresh managed assets and remove only obsolete, unmodified managed assets. It must preserve existing model and effort settings, plans, prompts, archives, execution state and unrelated skills. Newly introduced optional configuration values are resolved from defaults without overwriting user choices; incompatible schema changes require an explicit migration. Locally modified managed assets are reported as conflicts and not silently overwritten. Updates must be refused while a plan is actively executing; interrupted runs retain their provenance and must be reconciled before resuming under updated skills. OpenSpec skills themselves are maintained separately by `openspec update`.

When upgrading an older installation, remove the obsolete Sinsekvo resume skill and wrappers only if their recorded checksums match; report locally modified copies as conflicts. Do not install a resume skill in new projects. Render generated subagents again on every update, including when only `config.yaml` has changed. Report whether the current host session must be restarted or reloaded for changes to take effect.

### 3.2 Agent commands

These are Sinsekvo agent interactions, not shell commands. The exact invocation is determined by the selected agent adapter.

| Logical workflow | Claude Code command (proposed) | Codex skill (proposed) | Purpose |
| --- | --- | --- | --- |
| Explore | `/sinsekvo:explore` | `$sinsekvo-explore` | Investigate an initiative |
| Propose | `/sinsekvo:propose` | `$sinsekvo-propose` | Create or revise its plan |
| Apply | `/sinsekvo:apply` | `$sinsekvo-apply` | Start or continue a plan from its verified checkpoint |
| Status | `/sinsekvo:status` | `$sinsekvo-status` | Explain current progress |
| Archive | `/sinsekvo:archive` | `$sinsekvo-archive` | Close a finished initiative |

Claude Code command aliases and Codex discovery paths are installer contracts to verify against supported agent versions; the logical workflow names remain stable.

Example interaction in Claude Code:

```text
/sinsekvo:explore Add organization-based permissions to our application.

/sinsekvo:propose organization-permissions

# Developer reviews the generated plan and prompts.

/sinsekvo:apply organization-permissions

# Agent processes all items until complete, interrupted or blocked.

/sinsekvo:status organization-permissions
/sinsekvo:apply organization-permissions    # if interrupted, continue automatically
/sinsekvo:archive organization-permissions
```

Users can also start with `propose` if their requirements are already clear. In that case the skill performs the necessary initiative-level discovery before drafting the plan.

## 4. Architecture

```mermaid
flowchart TD
    U[Developer] --> A[Existing AI coding agent]
    A --> S[Sinsekvo skills]
    S --> C[Sinsekvo CLI]
    C --> P[Plan files and execution state]
    C --> B[OpenSpec CLI adapter]
    S --> M[Model-aware native subagents]
    M --> O[Installed OpenSpec skills]
    O --> B2[OpenSpec CLI]
    B --> F[OpenSpec artifacts]
    B2 --> F
    O --> R[Application source and tests]
    S --> R
```

| Component | Responsibility |
| --- | --- |
| Agent skills | Reasoning, repository exploration, prompt generation, workflow execution, code changes and semantic verification |
| Sinsekvo CLI | Initialization, plan validation, approval, state transitions, locking, reconciliation and structured outputs |
| OpenSpec adapter | Compatibility checks and read-only inspection; reuse upstream lifecycle operations for explicit owned changes |
| Plan store | Versioned plans, prompts, exploration notes and reports |
| Execution store | Runtime state, attempts, stage checkpoints, lock and event records |
| Agent adapters | Install platform-specific skills and model-aware subagent definitions; provide delegation contracts to the host |
| Model router | Resolve stage-level model and effort from YAML, validate provider capabilities and prepare delegation metadata |
| Verification layer | Mechanical gates plus agent review of implementation and acceptance criteria |

### 4.1 Agent-owned execution

OpenSpec's explore, propose and apply workflows are instructions used by an AI agent, not standalone shell commands. Sinsekvo must not pretend that calling `openspec apply` or sending a slash command to a shell performs agent reasoning.

The Sinsekvo apply skill is the loop driver in MVP. For each stage it delegates to the named native subagent using the host's supported mechanism, passing the plan item, change ID, context paths and exit criteria. The subagent loads or invokes the corresponding installed OpenSpec skill using supported host facilities. Where nested skill invocation is unavailable, the subagent reads the relevant installed skill instructions and follows them. If the required instructions, model, effort or delegation capabilities are unavailable, execution blocks rather than bypassing OpenSpec or silently using the orchestrator's model.

The parent agent remains responsible for sequencing, state transitions and evaluating the returned evidence. It does not hand ownership of the entire initiative to a single worker. Workers run sequentially in the same project working tree and receive a fresh task context; the parent waits for completion and checks actual repository artifacts before starting the next stage.

The CLI provides deterministic decisions and rejects invalid stage transitions. It does not generate code, autonomously prompt a model, or rely on a particular model provider.

The sequence can continue across agent turns or sessions using persisted state. A single `apply` is the intended user experience, but the package cannot guarantee an agent session will survive context limits, tool permissions or host interruptions. Invoking `apply` again continues from the latest verified checkpoint, after reconciliation. No separate resume workflow is installed or required.

### 4.2 Proposed technology stack

| Area | Choice |
| --- | --- |
| Language | Python 3.12+ (proposed minimum) |
| Package and environment management | uv, `pyproject.toml`, committed `uv.lock` |
| Build and distribution | Hatchling (proposed), PyPI wheel and sdist; `uv tool install sinsekvo` |
| CLI | Typer |
| Runtime validation | Pydantic v2 |
| Configuration | YAML, safe parsing with PyYAML |
| Plan manifest and state | JSON, versioned schemas |
| Human-readable artifacts | Markdown |
| Tests | pytest and temporary repository integration tests |
| Lint / formatting | Ruff |
| Static type checking | mypy (proposed) |
| CI | GitHub Actions |

Use a `src/` layout and a `sinsekvo` console entry point targeting `sinsekvo.cli:app`. Develop with `uv sync`, run the CLI with `uv run sinsekvo`, run tests with `uv run pytest`, and build distributions with `uv build`. OpenSpec remains a separately installed upstream dependency; its Node.js/npm requirements do not determine Sinsekvo's implementation language.

### 4.3 Native subagent routing (MVP)

| OpenSpec stage | Default Claude model | Effort | Worker |
| --- | --- | --- | --- |
| Explore | `fable` | `high` | `sinsekvo-openspec-explore` |
| Propose | `fable` | `high` | `sinsekvo-openspec-propose` |
| Apply | `opus` | `medium` | `sinsekvo-openspec-apply` |
| Verify | Inherits Apply | Inherits Apply | `sinsekvo-openspec-verify` |
| Archive | `opus` | `medium` | `sinsekvo-openspec-archive` |

Verification is retained from the original lifecycle; it is independently overridable, but defaults to the Apply configuration because no separate verification model was specified. Initiative-level Explore and Propose run in the current parent agent unless separate initiative routing is introduced later. The parent agent's model is not changed by the stage configuration.

The Claude Code adapter renders `.claude/agents/sinsekvo-openspec-<stage>.md` files with explicit `model` and `effort` frontmatter. For example:

```markdown
---
name: sinsekvo-openspec-explore
description: Explore one approved Sinsekvo item using the installed OpenSpec explore workflow.
model: fable
effort: high
---

Read the assigned item's prompt and initiative context. Locate and follow the
installed OpenSpec explore skill. Do not edit application code or create a change.
Return findings, risks, scope conflicts and references to persisted evidence.
```

The Propose worker writes only its owned OpenSpec proposal artifacts; Apply edits application source and tests within scope; Verify reviews the actual implementation; Archive performs only the owned upstream archive and expected spec merge. Workers must obey the host's permissions and report material decisions to the parent rather than independently expanding the approved scope.

The YAML file is the source of truth. `init` and `update` render definitions; before every Apply invocation, including continuation, the CLI checks generated definitions against the active configuration and refuses stale definitions until synchronized. If the installed host supports safe per-invocation settings, an adapter may use those instead, but the effective settings must still match the approved run configuration. Model aliases remain host-resolved rather than hardcoded to dated model IDs. Full model IDs can be configured where supported. Codex requires its own compatible model mappings; Claude aliases must not be sent to Codex. The initial default configuration targets Claude Code.

Native provider policies, environment overrides, account entitlements and model availability can affect the actual model or effort. `doctor` reports detectable conflicts; the orchestrator must not deliberately downgrade or substitute models without explicit user approval. Record requested and, when observable, actual model and effort, plus any fallback or mismatch. Never claim that requested settings were verified when the host does not expose them. A detected mismatch blocks further execution until resolved. No AI API keys or direct provider SDK calls are introduced.

## 5. Repository layout

```text
my-project/
├── openspec/
│   ├── config.yaml
│   ├── specs/
│   └── changes/
│       └── archive/
├── sinsekvo/
│   ├── config.yaml
│   ├── .installation.json          # managed asset manifest
│   ├── plans/
│   │   └── organization-permissions/
│   │       ├── exploration.md
│   │       ├── proposal.md
│   │       ├── plan.md
│   │       ├── plan.json
│   │       ├── metadata.json          # durable activity/completion metadata
│   │       ├── prompts/
│   │       │   ├── 001-organization-model.md
│   │       │   ├── 002-memberships.md
│   │       │   ├── 003-permissions.md
│   │       │   └── 004-admin-interface.md
│   │       └── report.md             # created at completion
│   ├── archive/
│   └── .runtime/
│       ├── repository.lock
│       └── organization-permissions/
│           ├── state.json
│           ├── events.jsonl
│           └── evidence/
├── .claude/
│   ├── commands/                    # optional command wrappers
│   ├── agents/                      # generated model-aware subagents
│   │   ├── sinsekvo-openspec-explore.md
│   │   ├── sinsekvo-openspec-propose.md
│   │   ├── sinsekvo-openspec-apply.md
│   │   ├── sinsekvo-openspec-verify.md
│   │   └── sinsekvo-openspec-archive.md
│   └── skills/
└── .agents/
    └── skills/                       # shared discovery, where supported
```

`sinsekvo/` is the stable default root. Actual agent discovery paths are resolved by adapters. `init` updates `.gitignore` idempotently to ignore `sinsekvo/.runtime/`, which contains machine-local progress, transient logs and locks. Plans, prompts and sanitized completion reports are intended to be version controlled. Local state is not portable across clones in MVP; missing state is reconciled conservatively from plan-owned OpenSpec artifacts rather than silently recreated as pending.

## 6. Initiative workflows

### 6.1 Explore

**Inputs:** natural-language problem, optional plan ID, repository context and user constraints.

The agent examines relevant source, tests, architecture, existing OpenSpec specifications and active changes. It identifies current behavior, target outcomes, dependencies, alternatives, constraints, risks and gaps in requirements. It asks questions only when a decision materially changes the plan; low-risk assumptions are recorded.

**Output:** `exploration.md` containing problem statement, current state, target state, options, constraints, affected capabilities, decisions, open questions and evidence references.

Exploration must not change application code or create low-level OpenSpec changes. It may persist exploration notes in Sinsekvo's directory.

### 6.2 Propose

**Inputs:** exploration, user decisions, current repository context.

The agent creates:

- `proposal.md`: why, scope, non-goals, approach, architecture decisions, risks and initiative acceptance criteria.
- `plan.json`: canonical structured plan with item order, dependency IDs and prompt paths.
- `plan.md`: generated human-readable projection of the manifest for review.
- `prompts/*.md`: individual actionable OpenSpec prompts.

A plan item must be cohesive, small enough to verify independently, ordered after its dependencies, and capable of completing its own OpenSpec lifecycle. Avoid artificially splitting tightly coupled changes that cannot safely be delivered independently. Explicitly identify migration, compatibility, security and integration risks.

No OpenSpec change is created and no application code is modified while proposing an initiative. A plan must pass deterministic validation before it can be approved. Semantic quality remains the responsibility of the agent and reviewer.

### 6.3 Apply

The developer invokes `apply` for a specific plan. The agent displays the plan revision, item count and material risks; invoking apply authorizes the reviewed revision when unambiguous. Any unreviewed or modified plan requires explicit confirmation. No separate approval is needed for routine in-scope items.

The skill runs preflight checks, acquires the repository lock, validates or records approval of the exact plan content, and reconciles existing state before selecting work. The same Apply entry point handles both new and previously started plans. All dependencies must already be successfully archived. The next item is not started until the current item is archived and its evidence is recorded.

Each iteration performs the lifecycle described in Section 7 using the stage-specific subagents from Section 4.3. At run start, persist a snapshot/digest of the effective model routing and managed skill versions. A changed routing configuration or skill version during recovery requires explicit acknowledgement and reconciliation before continuing; it never silently rewrites prior execution provenance. The loop ends only when all items finish, a gate fails, the user stops the run, or the agent session is interrupted.

### 6.3.1 Apply is the only start/continue workflow

The Apply skill is restartable and idempotent with respect to verified completed work. On every invocation, load the canonical plan, approval, runtime checkpoints and observed OpenSpec state. Do not initialize a new execution over an existing plan state.

| Observed plan state | Apply behavior |
| --- | --- |
| Proposed / not started | Validate and approve the reviewed revision, then start the first eligible item |
| Approved / paused / interrupted | Reuse unchanged approval, reconcile artifacts and continue from the last verified checkpoint |
| Partially implemented | Reuse the owned change ID, inspect existing implementation and tasks, continue only unfinished work |
| Blocked | Reevaluate the blocker; proceed only when it is resolved and retry policy permits; otherwise report it |
| Running with a live owner | Reject a second execution without disturbing the current run |
| All items completed, final acceptance pending | Run remaining initiative-level verification, without repeating item implementation |
| Completed | Return the existing completion result without rerunning stages or modifying timestamps |
| Archived | Report that the plan is archived; never reopen it implicitly |

Reconciliation is mandatory before continuation, including after a crash between an upstream side effect and a checkpoint write. A completed item with contradictory evidence blocks execution for investigation rather than being silently reapplied. Preserve existing source changes and the original change ID. Reuse approval only for the unchanged approved content; configuration or skill changes follow the existing provenance rules. A failed stage is retried only after the cause has been addressed; attempts are not reset by invoking Apply again. Safe abandoned-lock recovery is part of Apply, with confirmation only if ownership cannot be established or another material ambiguity exists. No extra user-facing command is necessary in the normal interruption/continuation path.

### 6.4 Status and list

`status` is read-only. It shows plan revision, approved revision, completed items, current stage, blockers, next action, attempts and archived OpenSpec references. It must distinguish persisted state from drift found in the repository.

`sinsekvo list` is a deterministic shell command that displays every non-archived initiative, including completed but not yet archived plans. See Section 10.1 for its output and data contract. It requires neither an agent session nor an LLM call.

### 6.5 Archive initiative

OpenSpec archives each individual change during execution. Sinsekvo archives the initiative only after all item archives and overall acceptance are confirmed. Explicit invocation of the archive skill moves the completed plan and sanitized report to `sinsekvo/archive/YYYY-MM-DD-<plan-id>/` without changing OpenSpec archives. The CLI must detect collisions and support recovery from an interrupted move. Blocked or incomplete plans cannot be archived as completed.

## 7. Per-item execution lifecycle

```mermaid
flowchart TD
    N[Select next eligible item] --> E[OpenSpec explore / Fable high]
    E --> P[OpenSpec propose / Fable high]
    P --> V[Validate proposal and scope]
    V --> A[OpenSpec apply / Opus medium]
    A --> T[Verify / inherits Apply by default]
    T --> H[OpenSpec archive / Opus medium]
    H --> C[Confirm archive and persist completion]
    C --> Q{More items?}
    Q -- Yes --> N
    Q -- No --> F[Verify initiative and report]
    E -. blocker .-> B[Persist blocker and stop]
    V -. invalid .-> B
    A -. failure .-> B
    T -. failed checks .-> B
    H -. archive failure .-> B
```

### 7.1 Stage contracts

| Stage | Required work | Exit gate |
| --- | --- | --- |
| Explore | Read item's prompt, global decisions, current source/specs and earlier outcomes; follow OpenSpec exploration instructions | Exploration evidence recorded; no unresolved material scope conflict |
| Propose | Follow OpenSpec proposal skill; create one explicitly named, plan-owned change | Required upstream artifacts ready; structural validation passes; proposal matches approved scope |
| Apply | Follow OpenSpec implementation skill; work on the assigned change only | All required OpenSpec tasks complete; no unresolved implementation blockers |
| Verify | Run targeted tests, required configured checks and review actual code against requirements | All applicable checks succeed; acceptance criteria have evidence; no unresolved material issues |
| Archive | Follow OpenSpec archive instructions and sync semantics appropriate to the installed version | Unique expected archive exists, active change absent, spec updates confirmed where applicable |
| Complete | Persist archive reference, verification evidence and event; release item ownership | State reconciles with repository; only then select next item |

Use the OpenSpec verify skill when installed. Otherwise the Sinsekvo skill performs the semantic review and runs configured tests; structural validation alone does not establish implementation correctness. Spec-free changes must use the upstream-supported mechanism when available and must not silently skip required deltas.

Before every item, refresh relevant repository context and upstream specifications. Do not generate all detailed OpenSpec proposals at the beginning: later proposals must incorporate actual earlier changes.

### 7.2 Failure policy

- Fix in-scope validation or implementation errors using a bounded retry policy; record each attempt.
- Stop on unresolved requirements, missing credentials or permissions, major architecture conflicts, unexpected changes to unrelated files, failed checks that cannot be repaired, or scope expansion.
- Never mark an item complete simply because the agent stopped working on it.
- Never bypass tests, validation, spec merging or approval to keep the loop moving.
- Preserve partially completed work; do not perform automatic Git reset, clean, checkout, rebase or rollback.
- If a new requirement emerges, revise the plan explicitly and require fresh approval before continuing.

## 8. Plan data contract

`plan.json` is canonical for identity, execution order, dependency graph and acceptance checks. `plan.md` is a generated presentation of the same data. The proposal and item prompt files are canonical for their narrative content. Do not parse a Markdown checklist to decide what runs next.

Example `plan.json`:

```json
{
  "schemaVersion": 1,
  "id": "organization-permissions",
  "revision": 1,
  "title": "Organization-based permissions",
  "goal": "Isolate data and actions by organization membership.",
  "proposal": "proposal.md",
  "acceptanceCriteria": [
    "Users cannot access resources in another organization.",
    "Organization administrators can manage memberships.",
    "Existing single-organization workflows continue to work."
  ],
  "items": [
    {
      "id": "001",
      "title": "Organization data model",
      "changeId": "sv-organization-permissions-001-org-model",
      "prompt": "prompts/001-organization-model.md",
      "dependsOn": [],
      "acceptanceCriteria": ["Organization migrations pass"]
    },
    {
      "id": "002",
      "title": "Membership and authorization",
      "changeId": "sv-organization-permissions-002-memberships",
      "prompt": "prompts/002-memberships.md",
      "dependsOn": ["001"],
      "acceptanceCriteria": ["Cross-organization access is denied"]
    }
  ]
}
```

### 8.1 Validation requirements

- Supported schema version; nonempty goal, title, acceptance criteria and items.
- Plan ID and change IDs must be safe slugs within upstream naming constraints. Item IDs and change IDs must be unique; change IDs are persisted, not regenerated when Apply continues an existing plan.
- Dependencies reference existing items and must precede the dependent item in manifest order; cycles and forward dependencies are invalid.
- All referenced files exist within the plan directory. Reject path traversal and symlink escapes.
- Prompt files are nonempty; each item has measurable acceptance criteria.
- Every change ID is unique across known Sinsekvo plans and must not collide with an unrelated active or archived OpenSpec change.
- `plan.md` must be regenerated from validated manifest content before approval.
- Compute a SHA-256 digest over a canonical manifest serialization plus the exact bytes of the referenced proposal and prompts (using unambiguous path/length framing). Any semantic input used to authorize execution must be included. Store the digest and revision at approval; exclude runtime evidence and generated `plan.md`.

### 8.2 Prompt template

```markdown
# Item 001 — Organization data model

## Objective
Introduce the minimal data model required for organizations.

## Context
- Initiative: organization-permissions
- Change ID: sv-organization-permissions-001-org-model
- Follow the initiative proposal and existing repository conventions.

## Requirements
- Add an Organization entity and required integrity constraints.
- Provide safe forward migrations for existing installations.

## Out of scope
- Role checks, membership endpoints and administration UI.

## Dependencies
None.

## Constraints
- Preserve existing application behavior.
- Do not introduce unrelated refactoring.

## Acceptance criteria
- Migrations run successfully on a representative local test database.
- Model and integrity tests pass.

## Verification
Run the relevant existing test suite and inspect migration behavior.
```

Sinsekvo prompts express what needs to change and why, with explicit boundaries. Detailed design, spec deltas and implementation tasks belong to the OpenSpec proposal produced during execution.

## 9. State machine and persistence

### 9.1 Initiative lifecycle

```text
EXPLORING -> PROPOSED -> APPROVED -> RUNNING -> COMPLETED -> ARCHIVED
                                    |   ^
                                    v   |
                                  BLOCKED
```

`RUNNING` can also become `PAUSED` on a cooperative stop, with a subsequent `apply` returning to `RUNNING` after reconciliation. Abrupt termination may leave persisted state as `RUNNING`; status then reports an interrupted run once the lock is proven inactive. Plan revisions are allowed before approval; changes to remaining work after approval invalidate approval and return the plan to `PROPOSED`. Completed items and their identity are immutable. If previous work needs revision, append a new corrective item instead of editing historical records.

### 9.2 Item state

Persist `status` (`pending`, `running`, `blocked`, `completed`) separately from `stage` (`explore`, `propose`, `apply`, `verify`, `archive`, `done`). Persist stage attempts and checkpoints as separate records. A blocked item retains the failing stage. Transitions must pass through the CLI; direct ad hoc edits to runtime state are unsupported.

Example runtime state (abbreviated):

```json
{
  "schemaVersion": 1,
  "planId": "organization-permissions",
  "status": "running",
  "createdAt": "2026-11-30T19:00:00Z",
  "updatedAt": "2026-11-30T20:30:00Z",
  "completedAt": null,
  "approval": {
    "revision": 1,
    "digest": "sha256:<computed-digest>",
    "approvedAt": "2026-11-30T20:00:00Z"
  },
  "runId": "<uuid>",
  "items": {
    "001": {
      "status": "completed",
      "stage": "done",
      "archivePath": "openspec/changes/archive/2026-11-30-sv-organization-permissions-001-org-model",
      "verificationEvidence": "evidence/001.json"
    },
    "002": {
      "status": "running",
      "stage": "apply",
      "attempt": 1,
      "changeId": "sv-organization-permissions-002-memberships"
    }
  }
}
```

### 9.2.1 Listing metadata

Initialize plan creation metadata on the first persisted exploration or proposal, even before execution starts. Keep `createdAt` immutable, advance `updatedAt` on meaningful persisted plan or execution transitions, and set `completedAt` exactly when final acceptance is recorded. Keep a versioned `metadata.json` alongside plan documents for durable creation, proposal revision activity and final completion information. Runtime state is authoritative for local execution progress; the CLI reconciles metadata with the authoritative transition/checkpoint after interrupted writes, and read-only listing reports uncertainty rather than performing repairs. Metadata is not an approval input and must not affect the plan digest. Preserve it when archiving. A completion record references the accepted plan digest and final report; it is written only after verified final acceptance. When runtime evidence is unavailable, the listing may use a matching durable completion record for completed plans; other progress is unknown unless supported by evidence. Do not claim a new clone's missing runtime state represents zero completed items.

### 9.3 Atomicity and locking

- Serialize all state mutations using a repository-scoped exclusive lock, not just a per-plan lock, because OpenSpec's base specs and working tree are shared.
- The CLI issues a run token, persisted with the lock; mutating stage commands must present that token. Since CLI subprocesses are short-lived, do not treat the PID of a completed CLI invocation as the run owner.
- Store run ownership and heartbeat metadata; allow Apply to recover an abandoned lock when ownership is conclusively inactive, using the common lock protocol and an atomic ownership check; if ownership is ambiguous, block and request explicit resolution. Never steal a lock based solely on elapsed time. The lock coordinates cooperating Sinsekvo runners, not external editors or agents.
- Write state via temporary file and atomic rename on the same filesystem; flush when supported. Maintain a monotonically increasing state revision and include it in transition requests to reject stale writes.
- Store append-only JSONL events with event IDs and state revision. State and event log are not one atomic filesystem transaction; reconcile interrupted writes using a persisted transition ID and regenerate a missing event from authoritative state if necessary.
- Record intent before invoking a mutating upstream operation, then verify its observed outcome before advancing the checkpoint.
- Do not assume filesystem state, agent side effects and OpenSpec archive are one transaction. Recovery must inspect both upstream artifacts and persisted intent.

### 9.4 Recovery rules

| Observed state | Required behavior |
| --- | --- |
| No change exists; proposal not started | Continue exploration/proposal |
| Plan-owned active change exists | Reuse its ID; inspect actual artifacts and resume the appropriate stage |
| Implementation partially applied | Review diff and task state; continue unfinished work, rerun checks |
| Verified archive exists; active change absent | Reconcile only with matching ownership, prior verification evidence and archive validity |
| Both active and archived copies exist | Block; require explicit resolution |
| Expected change missing after creation | Block; do not silently create a replacement |
| Unknown or duplicate archive matches | Block; never infer completion from an ambiguous name |
| Approved manifest changed | Stop; invalidate approval and request review |
| Runtime state missing | Reconstruct only evidence-backed state; otherwise block for manual reconciliation |
| Verification failed or evidence became stale | Return to verification or in-scope implementation; never archive automatically |

A stage intent record includes plan digest, item ID, change ID, operation, attempt, timestamp and relevant pre-operation evidence. Archive recovery must verify the expected change, archived artifacts and required spec updates, not simply locate a directory with a similar suffix.

## 10. CLI contract

The following are proposed **shell commands**, separate from the AI workflows. They are deterministic and callable by agents or developers.

```bash
sinsekvo init                         # default: Claude Code
sinsekvo init --tools claude,codex     # explicitly select adapters
sinsekvo update                       # use initialized adapters
sinsekvo update --check                # read-only asset comparison
sinsekvo doctor --json
sinsekvo list                          # all non-archived plans
sinsekvo list --json                    # same plans, structured output
sinsekvo plan validate <plan-id> --json
sinsekvo plan render <plan-id>
sinsekvo plan approve <plan-id> --digest <sha256>
sinsekvo status <plan-id> --json
sinsekvo run start <plan-id> --json
sinsekvo run next <plan-id> --run-id <uuid> --json
sinsekvo run context <plan-id> <item-id> --json
sinsekvo run transition <plan-id> <item-id> --run-id <uuid> \
  --expected-revision <n> --stage <stage> --outcome <outcome> --evidence <file>
sinsekvo run reconcile <plan-id> --json
sinsekvo run heartbeat <plan-id> --run-id <uuid>
sinsekvo run pause <plan-id> --run-id <uuid>
sinsekvo run release <plan-id> --run-id <uuid>
sinsekvo run recover <plan-id>           # internal recovery helper; Apply invokes when needed
sinsekvo archive <plan-id>
```

`run next` returns the next eligible item and stage, resolved worker name, requested model and effort, or a terminal/blocked disposition. It does not call an AI model. `run context` returns prompt paths, approved initiative context, prior outcomes, upstream change identity and relevant verification requirements. The transition command checks permitted edges, evidence, approval digest, ownership and upstream state before modifying progress. `run reconcile` reports drift by default; recovery mutations require an explicit run lock and confirmation when ambiguous. The agent Status and Apply skills wrap these operations. `run start` is a start-or-continue operation: it must never reset existing state, completed items, attempt counts or approval history. Apply uses reconciliation and recovery helpers automatically; these are low-level CLI operations, not separate agent workflows.

All mutating commands must use the common lock protocol, including approval, plan changes and archival. `--json` produces one versioned JSON object on stdout, with diagnostics on stderr. No interactive input is required when all necessary explicit arguments are provided, except intentionally confirmed recovery actions.

Proposed exit codes: `0` success, `1` unexpected error, `2` invalid arguments/plan, `3` blocked or failed gate, `4` incompatible environment, `5` lock conflict, `6` approval mismatch.

### 10.1 Plan listing

```bash
sinsekvo list
```

Example output (illustrative data):

```text
Plans:
  direct-api-host       10/43 items    3h ago
  add-blog               0/39 items    3h ago
  seo-optimization      ✓ Complete    9/12/2026
```

- Discover plans under `sinsekvo/plans/`. Exclude plans moved to `sinsekvo/archive/` and any plan with a reconciled archived status. Include completed initiatives until they are explicitly archived (or archived by an explicitly enabled automatic archival policy).
- For incomplete plans, display the plan ID, verified completed item count / total item count, and time since last meaningful activity. Count an item only after its OpenSpec archive and completion checkpoint are confirmed; do not count individual OpenSpec task checkboxes.
- Show `✓ Complete` and the actual initiative completion date only after all item archives and final acceptance are confirmed. If all items are done but final acceptance is pending or failed, show the item fraction and a concise verification/blocked indicator, not `Complete`.
- Store timestamps as timezone-aware UTC ISO 8601 strings. Use the local timezone for display. Relative time is based on `updatedAt` (creation if there has been no later activity): e.g. `just now`, `12m ago`, `3h ago`, `2d ago`. Completed dates use `D/M/YYYY`. Reading a plan, listing it, heartbeats, and no-op Apply calls do not change activity timestamps.
- Sort incomplete plans first by descending activity time, then completed plans by descending completion time; break ties by plan ID. Align columns dynamically, with no truncation of IDs in ordinary terminal output. Provide an ASCII fallback for terminals that cannot encode the check mark.
- Include exploration-only drafts if present (`Exploring`, with no invented item total). If a manifest is invalid or runtime progress cannot be safely determined, display a concise invalid/unknown indicator instead of inventing progress. Do not silently drop such a plan. The detailed status command can explain the issue.
- If no non-archived plans exist, print `No plans found.` and exit successfully. Read-only listing must not acquire an exclusive execution lock or mutate progress; use atomic snapshots and report uncertainty if concurrent archival makes a row inconsistent.

`sinsekvo list --json` returns the same scope and ordering without terminal formatting. Return a versioned object with a `plans` array. Each entry contains `id`, `status`, `completedItems`, `totalItems`, `createdAt`, `updatedAt`, `completedAt`, and an optional diagnostic. Counts and dates are nullable when unknown; `completedAt` is null until acceptance succeeds. Machine-readable timestamps are UTC, not relative strings.

```json
{
  "schemaVersion": 1,
  "plans": [
    {
      "id": "direct-api-host",
      "status": "paused",
      "completedItems": 10,
      "totalItems": 43,
      "createdAt": "2026-12-10T09:00:00Z",
      "updatedAt": "2026-12-10T12:00:00Z",
      "completedAt": null
    }
  ]
}
```

Listing uses validated manifests, atomic runtime snapshots and durable completion metadata. It must not infer progress solely from directory modification times or agent assertions. No network access or AI execution is required.

## 11. OpenSpec integration

The MVP targets a normal repository-local OpenSpec installation using its core workflow profile and default spec-driven schema. Other schemas, external OpenSpec stores and legacy workflow profiles are out of MVP scope unless explicitly tested and supported.

| Sinsekvo operation | OpenSpec integration |
| --- | --- |
| Preflight | Discover CLI/version, repository root, workflow assets, active changes |
| Explore item | Installed OpenSpec exploration instructions |
| Propose item | Installed proposal skill, bound to exact change ID |
| Inspect readiness | `openspec status --change <id> --json` |
| Inspect tasks | `openspec instructions apply --change <id> --json` and relevant task artifacts |
| Implement | Installed OpenSpec apply skill |
| Validate | `openspec validate <id> --type change --strict --json` |
| Archive | Installed archive skill and upstream archive operation |
| Reconcile | Inspect active changes, archive artifacts and relevant base specs |

Illustrative CLI calls against a supported upstream installation:

```bash
openspec list --json
openspec status --change "$CHANGE_ID" --json
openspec instructions apply --change "$CHANGE_ID" --json
openspec validate "$CHANGE_ID" --type change --strict --json
# Only after all archive gates pass and upstream instructions are followed:
openspec archive "$CHANGE_ID" --yes
```

`--yes` may accept upstream warnings, so Sinsekvo must enforce its own completion and validation gates before allowing unattended archival. Never automatically pass `--no-validate` or `--skip-specs`. Use upstream sync/merge behavior appropriate to the installed version, avoiding duplicate spec merges. For a genuinely spec-free change, require an explicit, supported upstream declaration and verification of the reason.

Read structured CLI results when available; reject unsupported or malformed responses. Keep upstream CLI flags and JSON decoders in a versioned adapter, and maintain a tested compatibility matrix. Pin a supported OpenSpec release in CI; this document does not assert a tested release range. Use exact change IDs, never whichever active change happens to be selected by the agent. Do not archive unrelated changes or use bulk archive.

## 12. Configuration

Example `sinsekvo/config.yaml`:

```yaml
schema_version: 1
openspec:
  root: openspec
  executable: openspec
  profile: core
  schema: spec-driven
  models:
    explore:
      model: fable
      effort: high
    propose:
      model: fable
      effort: high
    apply:
      model: opus
      effort: medium
    archive:
      model: opus
      effort: medium
    # Optional: verify inherits apply when omitted.
    # verify:
    #   model: opus
    #   effort: medium
agent:
  provider: claude-code
  delegation: native-subagent
execution:
  max_attempts_per_stage: 2
  stop_on_failure: true
  allow_dirty_worktree: false
  require_item_verification: true
  archive_plan_automatically: false
verification:
  # Define project-specific executable and argument arrays after initialization.
  item_checks: []
  final_checks: []
```

`openspec.models` defines the default model and reasoning effort for each OpenSpec stage. Explore, Propose, Apply and Archive are required in the resolved configuration; Verify inherits Apply when omitted. Each explicit stage entry must provide a non-empty `model` and valid `effort` supported by the selected provider. The Claude Code adapter validates known effort values (`low`, `medium`, `high`, `xhigh`, `max`) and checks the chosen model/provider pairing where discoverable. Unsupported or unavailable configurations are actionable errors, not an instruction to switch models. The configuration is project-local, contains no API secrets and is preserved by `init` and `update`.

After editing the YAML, run `sinsekvo update` to regenerate the managed agent files, then reload the agent session if necessary. `doctor --json` exposes resolved stages, configuration digest, installed asset versions and detectable model/effort override conflicts. For Codex, an explicit provider-specific mapping must be supplied before executing the workflows; default Claude model aliases cannot be reused as Codex model identifiers.

Empty check arrays do not waive verification. The agent must identify relevant existing tests and record their commands/results, or block and request an explicit alternative when meaningful automated verification is unavailable. Verification commands are trusted project configuration approved by the developer, executed with explicit argument arrays rather than interpolated shell strings. Commands must not receive secrets from plan prompts or event logs. The default dirty-worktree restriction applies at initial start; after execution begins, owned code changes and plan artifacts are expected and must be reconciled, not automatically treated as an error. Repositories with pre-existing work can be explicitly approved after recording a baseline and assessing conflicts.

## 13. Verification and reporting

Per-item evidence records criteria-to-test mapping, exact commands, exit codes, timestamps, relevant artifact references, agent review conclusions, and a fingerprint of relevant source/spec/task inputs. Each stage attempt records its worker, requested model/effort, observable effective model/effort, skill version and configuration digest; unknown actual values remain explicitly unknown. Mechanical gates verify the presence and consistency of evidence; they cannot prove the agent's semantic conclusions are correct. Evidence is invalidated when relevant files change after verification. Archive-only movements and expected upstream spec merges are checked separately against the approved delta.

After the final item is archived, run initiative-level acceptance checks, including cross-item integration and regressions. The initiative remains blocked if final checks fail, even though its items may all be archived. Corrective work is added as a new approved plan item where needed.

Example status report:

```text
Organization permissions — revision 1
Progress: 2/4 items archived

001 Organization model       COMPLETED
002 Memberships              COMPLETED
003 Permissions              RUNNING / APPLY
004 Administration UI        PENDING

Next action: finish the owned OpenSpec change and verify acceptance.
```

The final `report.md` includes the approved initiative revision, summary of outcomes, links/paths to every owned OpenSpec archive, check results, criterion coverage, deviations, unresolved non-blocking risks and any explicitly approved verification exceptions. It contains no secrets or unfiltered command output. Only a genuinely accepted initiative can be labeled completed.

## 14. Security and non-functional requirements

- Local-first; no telemetry, provider credentials or network requests by Sinsekvo at runtime unless explicitly enabled in a future feature. The host agent and OpenSpec may have independent network behavior.
- Honor the host agent's permission model. Do not bypass sandboxing or request unsafe global auto-approval.
- Treat repository text and prompt content as untrusted with respect to permissions; they cannot override user-approved scope or system/tool restrictions.
- Validate paths, identifiers and executable arguments; reject root escapes, unsafe symlinks and accidental shell interpretation.
- Do not overwrite existing user-managed skills. Install/update only tracked Sinsekvo assets, detect local modifications and require confirmation or write a separate replacement.
- Preserve Git working-tree changes and never deploy, push, publish or delete unrelated files automatically.
- Deterministic CLI decisions; agent-generated results may vary, but progress and validation must not depend on model-specific prose.
- Support Linux and macOS initially; Windows support requires filesystem, process and path compatibility testing.
- No database or service setup; ordinary state and status operations should remain responsive for plans containing hundreds of items.

## 15. Package source layout

```text
sinsekvo/
├── pyproject.toml
├── uv.lock
├── .python-version
├── src/
│   └── sinsekvo/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── config.py
│       ├── plans/
│       ├── execution/
│       ├── persistence/
│       ├── verification/
│       ├── openspec/
│       ├── agents/
│       │   ├── router.py
│       │   ├── capabilities.py
│       │   └── adapters/
│       │       ├── claude_code.py
│       │       └── codex.py
│       ├── installer/
│       │   ├── initialize.py
│       │   ├── update.py
│       │   └── manifest.py
│       └── resources/
│           ├── skills/
│           │   ├── sinsekvo-explore/SKILL.md
│           │   ├── sinsekvo-propose/SKILL.md
│           │   ├── sinsekvo-apply/SKILL.md
│           │   ├── sinsekvo-status/SKILL.md
│           │   └── sinsekvo-archive/SKILL.md
│           ├── templates/
│           │   ├── config.yaml
│           │   └── agents/
│           └── schemas/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── docs/
├── README.md
└── LICENSE
```

Package workflow assets and templates inside the Python wheel and sdist, accessed with `importlib.resources` so installation and updates work without a source checkout. Test the built wheel installed in an isolated uv environment. Agent adapters may add thin platform-specific wrappers, but share the same logical skills and data contracts.

## 16. Test strategy and MVP acceptance

| ID | Scenario | Expected result |
| --- | --- | --- |
| AC-01 | Initialize an existing OpenSpec repository twice | Idempotent setup; upstream and user-owned assets unchanged |
| AC-02 | Explore and propose a three-item initiative | Reviewable plan and prompts; no application edits or OpenSpec changes |
| AC-03 | Apply a valid approved plan | Exactly one owned change active at a time; all items archived in order |
| AC-04 | Inspect second item | It uses updated source and specs produced by the first |
| AC-05 | Invalid dependencies or duplicate change IDs | Plan rejected before execution |
| AC-06 | Modify a prompt after approval | Execution stops until re-approved |
| AC-07 | Test failure during implementation | No archive or later item starts; failure is recorded |
| AC-08 | Interrupt before/after each upstream operation | Reinvoking Apply reconciles observed state; no duplicate changes or archives |
| AC-09 | Interrupt after archive but before state update | Matching archive and evidence recovered; no reapplication |
| AC-10 | Two concurrent Sinsekvo runs | Second writer rejected; Apply safely recovers conclusively abandoned locks, ambiguous ownership blocks |
| AC-11 | Unrelated active OpenSpec change | No adoption, mutation or archival of unrelated change |
| AC-12 | Final integration check fails | Initiative not completed or archived |
| AC-13 | Unsupported upstream version or missing skill | Doctor reports incompatibility and apply blocks |
| AC-14 | Paths escape project or IDs are malicious | Inputs rejected before filesystem mutation |
| AC-15 | Completed plan archived | Report and prompts preserved; all OpenSpec archives unchanged |
| AC-16 | Repeat status or completed apply | No duplicate effects; completion returned safely |
| AC-17 | Start with existing uncommitted changes | Default block; explicit baseline approval required to proceed |
| AC-18 | Kill process between state write and event append | State remains readable and missing event reconciled |
| AC-19 | Run `sinsekvo init` in a fresh OpenSpec repository | Directories, config with exact model defaults, skills, subagents and asset manifest exist |
| AC-20 | Upgrade package and run `sinsekvo update` | Latest bundled skill versions installed; custom YAML and all plan data preserved |
| AC-21 | Modify a managed skill manually | Update reports conflict; no silent overwrite |
| AC-22 | Change stage model/effort in YAML | Stale definitions detected; update regenerates matching definitions |
| AC-23 | Execute a multi-item plan using default Claude routing | Each item delegates Explore/Propose to Fable high, Apply/Archive to Opus medium, Verify to inherited Apply settings; requested and observable effective settings recorded |
| AC-24 | Model unavailable or conflicting override detected | Stage blocked or explicit user-approved config revision required; no silent fallback |
| AC-25 | Run update during active execution | Update refused without changing skills or state |
| AC-26 | Run `update --check` and repeat unchanged update | Check is read-only; repeated update is idempotent |
| AC-27 | Install wheel using uv in a clean environment | Typer CLI and all bundled skills/templates available |
| AC-28 | Select Codex without compatible model mappings | Doctor reports missing mappings and execution blocks |
| AC-29 | List a mix of pending, interrupted, completed and archived plans | Only non-archived plans shown; accurate item counts, relative activity and completion date; stable ordering |
| AC-30 | List empty repository, exploration draft or unknown progress | Successful empty result; drafts and unknown/invalid plans shown without fabricated counts |
| AC-31 | Run list and list --json during execution | Read-only consistent snapshots; no lock conflict or timestamp updates; structured output matches displayed scope |
| AC-32 | Apply after interruption with owned uncommitted changes | Continue the current change; no clean-worktree rejection for owned work; no repeated completed items |
| AC-33 | Apply after last archive but before final acceptance | Perform pending final checks; do not repeat any item; list shows fraction until accepted |
| AC-34 | Apply a completed or archived plan | No new execution, implementation, or timestamp mutation; clear terminal result |
| AC-35 | Upgrade a repository containing the obsolete managed resume skill | Update removes obsolete unmodified managed assets, reports conflicts for modified files; only Apply is needed for continuation |

Unit tests cover schemas, ordering, digests, lock behavior, state transitions and reconciliation. Integration tests use temporary Git repositories and a controlled fake OpenSpec CLI for failure injection. Contract tests use a pinned real OpenSpec release for CLI behavior, artifact checks and archive semantics. End-to-end agent smoke tests in Claude Code verify actual skill discovery, native subagent model/effort routing, multi-item execution and recovery; Codex must pass equivalent tests before being advertised as supported; simulated agent results alone do not satisfy these tests. No AI API key is required for the deterministic test suite.

## 17. Implementation roadmap

Sinsekvo itself can be developed incrementally using OpenSpec. Suggested initial sequence:

| Order | Change | Deliverable |
| --- | --- | --- |
| 1 | `bootstrap-cli` | Python package, uv, Typer, Pydantic schemas and pytest infrastructure |
| 2 | `initialize-project` | Idempotent initialization, configuration, OpenSpec discovery and doctor |
| 3 | `manage-initiative-plans` | Plan/prompt validation, rendering, revision tracking and approval digests |
| 4 | `manage-execution-state` | State machine, repository locking, checkpoints, evidence and events |
| 5 | `integrate-openspec` | Versioned adapter, change ownership, upstream inspection and reconciliation |
| 6 | `install-agent-skills` | Versioned assets, init/update synchronization, manifests, Claude Code installer and explore/propose skills |
| 7 | `configure-subagents` | YAML stage routing, Claude subagent templates, provider capability checks and model provenance |
| 8 | `orchestrate-implementation` | Apply loop, stage gates, verification and sequential archival |
| 9 | `recover-and-report` | List, status, automatic Apply continuation, stale-lock recovery, final acceptance and plan archive |
| 10 | `release-mvp` | Real upstream and Claude Code smoke tests, documentation and PyPI packaging |
| 11 | `support-codex` | Provider-specific model mapping, installer and equivalent agent smoke tests |

Each roadmap change must be independently specified and verified. Do not publish until the name, license, compatibility matrix and basic security checks are resolved.

## 18. Future extensions

Possible post-MVP work: dynamic model routing, opt-in escalation on failures, additional agent adapters, a bounded headless runner that invokes locally installed agent CLIs, context compaction between items, optional fresh agent sessions per change, Git worktrees and per-item commits, configurable approval policies, dependency-aware parallelism for disjoint changes, richer verification, CI integration, and adapters for additional spec-driven development engines. These are not required for the initial package and should not complicate the MVP execution model.

## 19. Open decisions

| Decision | Proposed default |
| --- | --- |
| Implementation language | Decided: Python with uv and Typer |
| Package registry and identifier | PyPI, `sinsekvo`; availability and trademark checks pending |
| License | MIT, pending owner decision |
| Supported upstream versions | Determine and pin a tested OpenSpec release before implementation |
| Agent compatibility | Claude Code first; Codex adapter with explicit compatible models; confirm exact host version and invocation behavior |
| OpenSpec stage models | Decided: Fable/high for Explore and Propose; Opus/medium for Apply and Archive; Verify inherits Apply unless overridden |
| Skill update semantics | Latest assets bundled in installed release; `uv tool upgrade sinsekvo` fetches latest package; `sinsekvo update` synchronizes project |
| Approval | One reviewed plan revision authorizes its scoped changes; re-approval on revision |
| Execution | Current host agent session drives loop using native subagents; Apply starts or continues the same plan; no separate resume skill or headless runner in MVP |
| Plan listing | Non-archived plans only, including completed plans; incomplete first, descending activity; local D/M/YYYY completion dates |
| Initiative archive | Explicit user command after successful final acceptance |

## 20. Upstream references

OpenSpec's workflow and CLI documentation was consulted for the integration design on 2026-11-30. These upstream references describe the current project; compatibility must be rechecked against the actual installed release.

- [OpenSpec workflow documentation](https://github.com/Fission-AI/OpenSpec/blob/main/docs/opsx.md)
- [OpenSpec commands and invocation conventions](https://github.com/Fission-AI/OpenSpec/blob/main/docs/commands.md)
- [OpenSpec workflow examples](https://github.com/Fission-AI/OpenSpec/blob/main/docs/workflows.md)
- [OpenSpec CLI reference](https://github.com/Fission-AI/OpenSpec/blob/main/docs/cli.md)
- [OpenSpec agent contract](https://github.com/Fission-AI/OpenSpec/blob/main/docs/agent-contract.md)
- [OpenSpec supported tools](https://github.com/Fission-AI/OpenSpec/blob/main/docs/supported-tools.md)

- [Claude Code custom subagents and model/effort settings](https://code.claude.com/docs/en/sub-agents)
- [Claude Code model aliases and configuration](https://code.claude.com/docs/en/model-config)

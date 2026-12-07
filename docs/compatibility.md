# Compatibility

What Sinsekvo 0.1.0 runs on and what each claim rests on. `tests/unit/test_documentation.py` checks
the versions, releases and operating systems of this document against the package's compatibility
data, its classifiers, the CI matrix and the stored real-session record.

## Python and operating systems

| Python | Status | Tested by |
| --- | --- | --- |
| 3.12 | supported | CI: the four gates on Linux and macOS; the suite on the minimum dependency versions |
| 3.13 | supported | CI: the four gates on Linux and macOS |
| 3.14 | supported | CI: the four gates on Linux and macOS |

| Operating system | Status |
| --- | --- |
| Linux | supported |
| macOS | supported |
| Windows | not supported |

Windows needs its own file system, process and path compatibility work (section 14 of the
specification) and is not tested.

## OpenSpec

Sinsekvo accepts OpenSpec releases in the range `>=2.2.0, <3.0.0`. `doctor` and `run start` refuse a
release outside it and warn about a release inside it that is not listed below.

| Release | Tested by |
| --- | --- |
| 2.2.0 | CI: contract tests in every job of the matrix (the pinned release) |
| 2.3.0 | CI: contract tests in the `openspec-releases` job; the real Claude Code session |

The contract tests run the OpenSpec adapter, the installer and the clean-environment installation
against the real `openspec` executable. Sinsekvo requires the OpenSpec workflows of the `core`
profile and the `spec-driven` schema.

## Agent hosts

| Host | Version | Status | Evidence |
| --- | --- | --- | --- |
| Claude Code | 2.1.332 | supported | The real end-to-end session of 2026-12-07 with OpenSpec 2.3.0, recorded in `docs/smoke/2026-12-07-claude-code/` |
| Codex | none | not supported | The adapter installs the skills and, with model mappings in `codex.models`, the agent definitions, but no Codex session has passed the end-to-end procedure; execution with Codex requires explicit model mappings |

A newer Claude Code release is expected to work as long as it keeps the discovery paths
(`.claude/skills/`, `.claude/commands/`, `.claude/agents/`) and the `model` and `effort` frontmatter
of subagent definitions; it is listed here only after it has passed the procedure in
`docs/smoke/README.md`.

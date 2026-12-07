# Sinsekvo

Sinsekvo orchestrates sequences of OpenSpec changes with the coding agent you already use: it
plans a larger initiative as ordered items, and has the agent take each item through its own
OpenSpec change, with independent verification before anything is archived. The governing document
is `docs/sinsekvo-specification-v0.5.md`.

## Supported agents

- **Claude Code** is supported. `docs/smoke/` holds the procedure and the record of a real
  end-to-end session: explore, propose, apply with an interruption, status and archive.
- **Codex is not yet supported.** The installer can place the skills and, with model mappings in
  `codex.models`, the agent definitions for Codex, but no Codex session has proven the workflows.
  Codex will be listed as supported once it has passed the session described in
  `docs/smoke/README.md`.

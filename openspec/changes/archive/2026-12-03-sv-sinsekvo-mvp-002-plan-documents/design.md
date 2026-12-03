# Design

## Context

See `proposal.md` for motivation. The governing document is `docs/sinsekvo-specification-v0.5.md` (below: "the specification"); this change is item 002 of `plan.md` and implements section 8 together with sections 6.2, 9.2.1 and the legacy-plan rules of 3.1.2.

What item 001 delivered and this change builds on:

- `errors.py`: `InvalidInputError` (exit 2), `BlockedError` (exit 3) and the other classified errors; `output.py`: `emit_json`, `emit_text`, `diagnostic`, `@command_errors`.
- `core/identifiers.py`: `validate_plan_id`, `validate_item_id`, `validate_change_id` (lowercase letters, digits, single hyphens; at most 64, 32 and 128 characters).
- `core/paths.py`: `ProjectLayout` (`plans_dir`, `archive_dir`, `runtime_dir`), `find_repository_root`, `resolve_within`, `assert_contained`, `validate_relative_path`.
- `core/atomic.py`: `atomic_write_bytes`; `core/clock.py`: `utc_now`, `format_timestamp`, `parse_timestamp`; `core/hashing.py`: `sha256_digest`.
- `openspec/inspect.py`: `active_changes`, `find_archives`, `base_capabilities`, all reading the directory tree without the executable.
- `config.py`: `load_config`, `default_config`; `openspec.root` names the OpenSpec directory.
- The `plans/` package of specification section 15 does not exist yet. markdown-it-py is declared (`>=3.0`) and locked at 4.3.0 but unused.

markdown-it-py behavior probed on 2026-12-03 with `MarkdownIt("commonmark")`, identical on 3.0.0 and 4.3.0, which the parser relies on:

| Input | Observed tokens |
| --- | --- |
| ATX or setext heading | `heading_open` with `tag` `h1` to `h6`, `level` 0 at top level, `map` `[first line, end)`; the following `inline` token's `content` is the heading text without the `#` markers |
| Bullet list | `bullet_list_open`, then per entry `list_item_open` (`level` 1, `map[0]` is the line that holds the marker), `paragraph_open`, `inline` with the raw entry text, `paragraph_close`, `list_item_close` |
| `- [x] Complete` | An ordinary list entry whose inline `content` is `[x] Complete`; CommonMark has no task-list syntax |
| Entries using `*` or `+` | A separate `bullet_list_open` per marker character |
| Fenced block | One `fence` token at `level` 0 with `markup` (the opening delimiter characters), `info` (the raw info string), `content` (newline-normalized) and `map` covering both delimiter lines |
| Heading, list or metadata text inside a fence | Part of `fence.content`; no token |
| Heading inside a list item or block quote | `heading_open` with `level` greater than 0 |
| Unclosed fence | `map` runs to the end of the document and `content` swallows everything after the opening line |
| Fence closed by four backticks, or opened with one to three spaces of indentation | Still a `fence` token with `markup` of three backticks; only the source lines show the difference |
| Line endings | CRLF and lone CR are normalized to LF before tokenizing, so line numbers equal a split of the bytes on CRLF, CR and LF. Form feed, U+2028 and other separators do not end a line |
| NUL byte | Replaced by U+FFFD; a byte order mark is kept as text, so `﻿# Title` is a paragraph |

Measured on this machine: tokenizing the root `plan.md` (68 kB, 7 items) takes about 7 ms, a generated 500-item plan (121 kB) about 100 ms, and importing the CLI about 250 ms.

## Goals / Non-Goals

**Goals:**

- One parser for the plan grammar, with all knowledge of markdown-it-py confined to one module.
- Every rule of section 8.2 expressed once, reported with a stable code and a line, and collected in a single pass over the document.
- A validated plan object that later items consume directly: ordered items, verbatim prompts, criteria, marker offsets and the exact source bytes.
- A digest and a marker update that are pure functions of validated bytes, so item 003 can call them under its lock without re-deriving anything.

**Non-Goals:**

- Approval records, runtime state, the repository lock, `plan approve`, `run context` (item 003); `status`, `list`, plan archive and reconciliation of checkboxes against evidence (item 004); `update` (item 005).
- A converter for legacy plans. No earlier release exists, so detection and reporting are sufficient.
- Semantic review of a plan. Whether criteria are measurable or items well cut stays with the agent and the reviewer; validation checks only what is mechanically decidable.
- A doctor check for plans. Plan validity is a property of one plan, not of the environment; `run start` (item 003) validates the plan it runs.

## Decisions

### D1. Module layout

```
src/sinsekvo/plans/
  __init__.py
  diagnostics.py   Diagnostic, the code constants, the collector, ordering
  source.py        decoded text, line index, byte offsets, encoding checks
  blocks.py        markdown-it tokens -> top-level blocks (the only markdown-it import)
  parser.py        blocks -> raw outline with line numbers + structural diagnostics
  rules.py         identity, identifier, uniqueness and dependency rules
  models.py        Pydantic models: Plan, PlanItem; PlanDocument (plan + source bytes)
  directory.py     the plan directory: companion files, containment, legacy detection
  collisions.py    change IDs of other plans and of OpenSpec changes
  digest.py        approval digest
  completion.py    completion-marker update and write
  metadata.py      metadata.json model, transitions, load and save
  service.py       validate_plan and record_activity: the two use cases the CLI exposes
```

`cli.py` gains a `plan` Typer sub-application with `validate` and `record`; both bodies stay thin and call `service.py`. `openspec/inspect.py` gains `archived_changes`.

- *Alternative: one `plans/plan.py`.* Rejected: the grammar, the digest and the metadata change for different reasons, and item 003 imports only some of them.

### D2. Source text and line index

`source.py` holds the exact file bytes and derives everything positional from them:

- Decode as strict UTF-8. Invalid UTF-8, a leading byte order mark or a NUL byte yields `plan.file.encoding` and stops the analysis of that file, because markdown-it would silently alter such input and positions could no longer be trusted.
- Build the line index by scanning the bytes for CRLF, lone CR and LF. This matches markdown-it's normalization exactly (table above). `str.splitlines` is not used: it also splits on form feed and Unicode separators, which markdown-it does not.
- Offer `line_bytes(n)` (without its line ending) and `line_start(n)` for zero-based token lines. Diagnostics use one-based lines.

Byte offsets are computed on the encoded bytes, never on the decoded string, so multi-byte characters before a marker cannot shift it.

### D3. Blocks: the boundary to markdown-it

`blocks.py` creates one module-level `MarkdownIt("commonmark")` and converts the flat token list into the top-level blocks the grammar needs:

| Block | Derived from | Carries |
| --- | --- | --- |
| Heading | `heading_open` at `level` 0 and its `inline` | level 1 to 6, text, line |
| Bullet list | `bullet_list_open` at `level` 0 up to its close | entries: line of the marker, text, whether the entry is simple |
| Fence | `fence` at `level` 0 | `markup`, `info`, first and end line |
| Other | any other token that opens or stands at `level` 0 (paragraph, ordered list, block quote, code block, HTML block, thematic break) | first line |

An entry is *simple* when it consists of exactly one paragraph on one line. Its text is the raw `content` of that paragraph's `inline` token, so inline markup and link reference definitions elsewhere in the file cannot change what is compared. The text of a non-simple entry is the `content` of every `inline` token inside it joined with newlines; it can serve as a criterion but never as a field or a completion line.

Only `type`, `tag`, `level`, `map`, `content`, `info` and `markup` are read. No renderer is used and no plugin is enabled, so GFM task lists, tables and front matter are not interpreted.

- *Alternative: `SyntaxTreeNode` from markdown-it-py.* Rejected: it adds a second representation without removing the need to know the token shapes, and the flat walk is a few dozen lines.
- *Alternative: accept only ATX headings.* Rejected: a setext heading is a heading token like any other; treating it as prose would be reading structure from source characters instead of tokens. A paragraph directly followed by `---` therefore becomes an unknown level-2 section, which is reported.

### D4. Grammar: segmentation first, then per-segment checks

`parser.py` walks the blocks once and assigns each to a container; headings open containers:

```
document
  title            the level-1 heading that is the first block
  preamble         blocks between the title and the first level-2 heading
  section*         opened by a level-2 heading: Goal, Acceptance criteria, Items, or unknown
    (Items) lead   blocks before the first level-3 heading
    (Items) item*  opened by a level-3 heading
      header       blocks before the first level-4 heading
      subsection*  opened by a level-4 heading: Acceptance criteria, Prompt, or unknown
```

Each container is then checked independently, so a problem in one item never hides a problem in another. Headings where the grammar has no place for them (level 1 after the first block, level 3 outside `Items`, level 4 outside an item) are reported with `plan.title.duplicate` or `plan.heading.unexpected` and open nothing. Headings of level 5 and 6 are ordinary content.

Strictness choices, all in the direction of "reject rather than guess" (specification section 8.2):

- Section and subsection names, metadata labels and field labels are matched exactly, case-sensitively, after trimming surrounding spaces.
- The preamble must be exactly one bullet list of simple entries. The order of the three metadata entries is not enforced: they are labeled, so order carries no meaning. The same holds for `Change ID` and `Depends on`.
- A field or metadata entry is `label: value`, split at the first colon; the value is trimmed of spaces and tabs.
- An item heading is split at the first occurrence of space, em dash (U+2014), space. Both parts must be non-empty.
- In an item header every top-level bullet list entry is a field entry, whichever list it is in; any non-list block is `plan.content.unexpected`.
- `Depends on` is `none`, or a comma-separated list whose parts are trimmed; an empty part, a part `none` or a part that is not a safe item identifier is `plan.dependency.format`.
- Goal: at least one block and at least one character that is not whitespace, judged as the validated model judges it, so a paragraph of a form feed or a no-break space is `plan.goal.empty` and never a model error. Its text is the verbatim source of the section with leading and trailing blank lines removed.
- A link reference definition yields no token at all, so it would be invisible where the grammar permits no content. The parser therefore also reports every run of non-blank source lines that belongs to no top-level block, in the places where nothing may stand: before the title and in the preamble, between `## Items` and the first item, and in an item header (`plan.content.unexpected`), and in a `Prompt` section (`plan.prompt.extra_content`). In `Goal` and the criteria sections such definitions are ordinary prose.
- Criteria: every top-level entry with non-blank text, of every top-level bullet list in the section, in order. Ordered lists and paragraphs are prose.

### D5. Completion line: token first, then the exact source line

A field entry whose text starts with `[` is a completion candidate. It is the item's completion line only if all of these hold:

1. the entry is simple and its text is exactly `[ ] Complete` or `[x] Complete`;
2. the source line of the entry's marker, without its line ending, is exactly the bytes `- [ ] Complete` or `- [x] Complete`.

Then the marker offset is `line_start + 3`, and the byte there is a space or `x`. Any other candidate is `plan.item.completion_unsupported`. This covers `[X]`, `[-]`, `[]`, other wording, `*` or `+` bullets, indentation, a tab or two spaces after the bullet, trailing whitespace and a marker split over two lines.

Per item: no candidate at all is `plan.item.completion_missing`; a second candidate is `plan.item.completion_duplicate`; a valid completion line that is not the first entry of the first block after the heading is `plan.item.completion_position`.

Comparing one token-identified line with two literals is not "regex over arbitrary Markdown": the token decides *which* line is the completion line, and the literal comparison guarantees that the byte to change is at a fixed offset. No regular expression is used anywhere in `plans/`.

- *Alternative: locate the bracket by searching the line.* Rejected: it would accept forms whose rewritten result differs from the canonical line, and "only the single validated checkbox character may be changed" is easiest to guarantee when there is one accepted form.

### D6. Prompt fence: token for identity, source lines for exactness

In a `Prompt` subsection:

- no fence block is `plan.prompt.missing`; a second fence is `plan.prompt.multiple`; every non-fence block is `plan.prompt.extra_content`.
- For the first fence, with `[first, end)` its line range:
  - `markup` must be three backticks, `info` must equal `text`, and the source line `first` must be exactly `` ```text ``; otherwise `plan.prompt.fence_format`.
  - If the fence has no line after the opening one, or its last line `end - 1` is not a closing delimiter, the fence is unclosed: `plan.prompt.unclosed`. A line is a closing delimiter when, after trimming spaces and tabs, it consists only of the fence's own delimiter character and has at least as many of them as the opening line; for the one accepted opening that is a line of three or more backticks. Using the fence's own character keeps a correctly closed tilde or four-backtick fence from being reported as unclosed in addition to `plan.prompt.fence_format`.
  - If the last line is a closing delimiter but not exactly three backticks at column 0, `plan.prompt.fence_format`.
  - The prompt is `source[line_start(first + 1) : line_start(end - 1)]`: the exact bytes between the delimiter lines, line endings included. If it holds no non-whitespace character, `plan.prompt.empty`.

The prompt is sliced from the file bytes, not taken from `fence.content`, because the token content has normalized line endings and, for an indented fence, stripped indentation.

A prompt that itself contains a line of three or more backticks closes the fence early. What follows becomes extra content or a second fence, both rejected, so such a prompt cannot be represented and the author must rephrase it, as section 8.2 requires. An unclosed fence swallows the rest of the document; the only diagnostics are then the unclosed prompt and whatever the truncated outline lacks.

### D7. Diagnostics

`Diagnostic` is a frozen value with `code`, `severity` (`error` or `warning`), `message`, `path` (repository-relative, forward slashes) and `line` (one-based, or `None`). All checks append to one collector; nothing raises for a plan problem. The result is sorted by `(line or 0, code, path, message)`. A plan is valid when no diagnostic has severity `error`.

Codes are constants in `diagnostics.py`. They are part of the command's contract: a code is never reused for a different meaning.

| Code | Meaning | Line |
| --- | --- | --- |
| `plan.file.missing` | the plan directory has neither `plan.md` nor `plan.json` | none |
| `plan.file.encoding` | not UTF-8, byte order mark, or NUL byte | none |
| `plan.legacy.json_plan` | `plan.json` is present | none |
| `plan.legacy.no_completion_markers` | Markdown plan in which no item has a completion candidate | `Items` heading |
| `plan.companion.escapes` | a companion resolves outside the plan directory | none |
| `plan.companion.not_a_file` | a companion exists but is not a regular file | none |
| `plan.title.missing` | the first block is not a level-1 heading | 1 |
| `plan.title.duplicate` | another level-1 heading | that heading |
| `plan.title.empty` | the title has no text | title |
| `plan.metadata.missing` | a metadata entry, or the whole list, is absent | title |
| `plan.metadata.duplicate` | a metadata label appears again | second entry |
| `plan.metadata.unknown` | an entry that is not one of the three, or not `label: value` on one line | entry |
| `plan.id.invalid` | `Plan ID` is not a safe identifier | entry |
| `plan.id.mismatch` | `Plan ID` differs from the directory name | entry |
| `plan.schema_version.unsupported` | `Schema version` is not `2` | entry |
| `plan.revision.invalid` | `Revision` is not a positive decimal integer in canonical form | entry |
| `plan.section.missing` | a required level-2 section is absent | title |
| `plan.section.duplicate` | a level-2 section appears again | second heading |
| `plan.section.unknown` | a level-2 heading with another name | heading |
| `plan.section.order` | a known section stands before one that must precede it | heading |
| `plan.heading.unexpected` | a level-3 or level-4 heading where no item or subsection can start | heading |
| `plan.content.unexpected` | a block where the grammar allows none | block |
| `plan.goal.empty` | `Goal` has no content | heading |
| `plan.criteria.empty` | the plan's `Acceptance criteria` has no entry with text | heading |
| `plan.items.empty` | `Items` has no item | heading |
| `plan.item.heading_format` | not `<item-id> — <title>` | heading |
| `plan.item.id_invalid` | the item identifier is not a safe identifier | heading |
| `plan.item.id_duplicate` | the item identifier was used by an earlier item | heading |
| `plan.item.completion_missing` | no completion candidate | item heading |
| `plan.item.completion_duplicate` | a second completion candidate | that entry |
| `plan.item.completion_unsupported` | a candidate that is not one of the two exact lines | that entry |
| `plan.item.completion_position` | the completion line is not directly after the heading | that entry |
| `plan.item.field_missing` | `Change ID` or `Depends on` is absent | item heading |
| `plan.item.field_duplicate` | a field label appears again | second entry |
| `plan.item.field_unknown` | another entry, or not `label: value` on one line | entry |
| `plan.item.section_missing` | `Acceptance criteria` or `Prompt` is absent | item heading |
| `plan.item.section_duplicate` | a level-4 section appears again | second heading |
| `plan.item.section_unknown` | a level-4 heading with another name | heading |
| `plan.item.section_order` | `Prompt` before `Acceptance criteria` | heading |
| `plan.item.criteria_empty` | an item's `Acceptance criteria` has no entry with text | heading |
| `plan.change_id.invalid` | not a safe change identifier | entry |
| `plan.change_id.duplicate` | used by an earlier item of this plan | entry |
| `plan.change_id.plan_collision` | used by another plan, active or archived | entry |
| `plan.change_id.openspec_collision` | equals an active or archived OpenSpec change the plan does not own | entry |
| `plan.dependency.format` | not `none` or a comma-separated list of item identifiers | entry |
| `plan.dependency.duplicate` | the same dependency listed twice | entry |
| `plan.dependency.unknown` | names no item of the plan | entry |
| `plan.dependency.forward` | names an item that appears later | entry |
| `plan.dependency.cycle` | the item depends on itself or is part of a cycle | entry of the cycle's first item |
| `plan.prompt.missing` | no fence in `Prompt` | heading |
| `plan.prompt.multiple` | a second fence | that fence |
| `plan.prompt.extra_content` | any other block in `Prompt` | block |
| `plan.prompt.fence_format` | wrong delimiter, indentation or info string | opening line |
| `plan.prompt.unclosed` | the fence is not closed | opening line |
| `plan.prompt.empty` | no non-whitespace character in the prompt | opening line |
| `plan.collision.unverified` (warning) | another plan is invalid, legacy or unreadable, so its change IDs are not fully known | none |

Errors that are not about plan content are raised as classified errors instead: `plan.not_found` (no plan directory), `plan.file.unreadable` (a companion of the validated plan passed its containment check but the operating system refuses to read it; invalid input, like `config.unreadable` of item 001), `plan.item.not_found`, `plan.changed_on_disk`, `plan.invalid`, `plan.exploration_missing` and the `metadata.*` codes of D13.

The legacy rule: when the outline has at least one item and no item has any completion candidate, one `plan.legacy.no_completion_markers` replaces the per-item `plan.item.completion_missing` diagnostics. All other diagnostics are still reported.

### D8. Rules and the validated model

`rules.py` checks, on the raw outline and with line numbers: plan identity (D7 codes `plan.id.*`, `plan.schema_version.unsupported`, `plan.revision.invalid`), safe item and change identifiers through `core/identifiers.py`, uniqueness, and dependencies.

- Revision: ASCII digits only, no leading zero, value at least 1, at most 18 digits. The bound keeps the value inside a signed 64-bit integer for every consumer of the JSON output; some bound is unavoidable, because Python refuses to convert a decimal string of more than 4300 digits and an unbounded revision would end in an unexpected error instead of `plan.revision.invalid`. Schema version: the string `2`.
- Duplicates are reported at the later occurrence and name the line of the first.
- Dependencies are checked per entry (duplicate, unknown, forward) and then for cycles on the graph of known items: a self-reference, or a strongly connected component with more than one item, yields one `plan.dependency.cycle` at the `Depends on` entry of the component's first item in document order, naming all its items. A two-item cycle therefore reports both `forward` (for the item that looks ahead) and `cycle`; a self-reference reports only `cycle`.

When no error was collected, the outline is turned into Pydantic models (`models.py`, strict, frozen, `extra="forbid"`):

- `PlanItem`: `id`, `title`, `line`, `checked`, `marker_offset`, `change_id`, `depends_on` (tuple), `criteria` (non-empty tuple of non-blank strings), `prompt` (non-blank string).
- `Plan`: `plan_id`, `title`, `schema_version` (`Literal[2]`), `revision` (at least 1), `goal`, `criteria`, `items` (non-empty tuple), with a model validator for unique item and change identifiers and for dependencies that name earlier items.
- `PlanDocument` (frozen dataclass): `path`, `source` (the exact bytes that were validated) and `plan`.

The identifier types reuse the item 001 validators through `AfterValidator`, and the model validator calls the same pure functions as `rules.py`, so no rule exists in two wordings. The models make an invalid plan unrepresentable for later items and for tests that build plans directly; the diagnostics pass exists because Pydantic errors carry no source lines. A model error after a clean diagnostics pass would be a defect in Sinsekvo and surfaces as an unexpected error, not as a plan diagnostic.

- *Alternative: let Pydantic produce the diagnostics and map error locations to lines.* Rejected: cross-item rules need several located errors from one validator, which Pydantic validators cannot raise, so two mechanisms would remain anyway.

### D9. The plan directory, companions and containment

`directory.py` resolves `sinsekvo/plans/<plan-id>` after `validate_plan_id`, through `resolve_within`, so a plan directory that leads outside the repository fails as invalid input before anything is read. A missing directory raises `plan.not_found`.

The companion files are a fixed set: `plan.md`, `proposal.md`, `exploration.md`, `metadata.json`, `report.md`. The grammar of schema version 2 has no field that names another file, so "all referenced files" of section 8.2 are exactly the files Sinsekvo itself opens in the plan directory. Paths written in prose or prompts are text for the agent and are not opened or checked; the root `plan.md` of this repository names `docs/sinsekvo-specification-v0.5.md` and must stay valid.

For each companion that exists or is a symbolic link: it must resolve inside the resolved plan directory (`plan.companion.escapes`) and be a regular file (`plan.companion.not_a_file`). A failing companion is never opened. A link to another file inside the same plan directory is accepted, consistent with item 001's rule for links that stay inside their root.

Legacy JSON detection is the presence of `plan.json` in the directory. Analysis of `plan.md`, when it also exists, still runs so that all problems are reported together.

### D10. Collisions

Other plans: every directory under `sinsekvo/plans/` except the validated one, and every directory under `sinsekvo/archive/`. Each `plan.md` found there is read with the same containment check and parsed by the same parser; the change IDs of all its items that carry a safe `Change ID` are collected, also when that plan has errors. If that plan is not fully valid, is legacy or cannot be read, one `plan.collision.unverified` warning names it: its identifiers may be incomplete, and when it is repaired its own validation will detect the collision from the other side. The parse of other plans skips collision checks, so there is no recursion. An archived plan lives in a directory with a date prefix, so its `Plan ID` is not compared with the directory name (`parse_plan` takes `plan_id=None` for it). A directory with neither `plan.md` nor `plan.json`, such as an exploration-only draft, has no change IDs and yields no warning; a directory that is the validated plan itself reached through a link is skipped.

OpenSpec changes: `inspect.active_changes(openspec_dir)` and the new `inspect.archived_changes(openspec_dir)`, which lists the archive once and returns each `YYYY-MM-DD-<change-id>` directory with its identifier. `find_archives` is kept and now shares that enumeration. The OpenSpec directory comes from the configuration (`openspec.root`), or from the bundled defaults when the repository has no `sinsekvo/config.yaml`; a missing directory means no changes.

- *Decision: read the directory tree, do not start the executable.* A directory in `openspec/changes/` blocks `openspec new change <id>` whether or not `openspec list` reports it, so the tree is the conservative source; archives can only be read from disk in any case. Validation thereby stays deterministic, fast and usable when Node is not on the search path. `inspect.py` is the on-disk half of the item 001 adapter, so the rule that all OpenSpec knowledge lives in `src/sinsekvo/openspec/` holds.

"Unrelated" changes: validation takes `owned_change_ids`, the change IDs the caller knows the plan owns; these never collide. Ownership is established by the runtime state of item 003, which does not exist yet, so `plan validate` passes the empty set: a plan that has never been started owns nothing, and any existing OpenSpec change with one of its identifiers is unrelated. Item 003 passes the identifiers its state records when it validates a running plan. A checked box is deliberately not treated as ownership: section 8.2 says a checkbox never proves completion.

### D11. Approval digest, version 1

```
u64(n)  = n as 8 bytes, unsigned, big-endian
stream  = b"sinsekvo plan digest v1\n"
        + u64(number of inputs)
        + for each input, in order:
            u64(len(name)) + name + u64(len(content)) + content
value   = "sha256:" + lowercase hexadecimal SHA-256 of stream
```

- `name` is the plan-relative POSIX path in UTF-8. The first input is always `plan.md`; companions follow sorted by their name bytes.
- The content of `plan.md` is `PlanDocument.source` with the byte at every item's `marker_offset` set to `0x20`. No other normalization exists: line endings, trailing whitespace and blank lines are covered as they are.
- Version 1 has one approved companion input, `proposal.md`, included when the file exists. An absent proposal is distinguishable from an empty one because the input count and names are framed.
- `exploration.md` is not an input. Section 8.2 names `proposal.md` as the approved companion; exploration notes are the working record that precedes the proposal and are superseded by it. Consequence for item 003: `run context` may present only digest inputs as approved initiative context.
- The function takes the companion list as a parameter, so a later digest version can add inputs; doing so requires a new version number, because approvals store the version next to the value.

The result is `ApprovalDigest(algorithm="sha256", version=1, value, inputs)`. It is computed only for a valid plan, since the bytes to normalize are known only then.

Why every non-marker edit changes it: an edited file differs from the original at a byte that was not a marker. The normalized streams can only coincide if that byte is a marker in the edited file and was a space before, but then the same line was already `- [ ] Complete` at the same place in the original and the byte was a marker there too. The tests check this exhaustively on a small plan rather than relying on the argument.

- *Alternative: hash a canonical re-serialization of the parsed plan.* Rejected by section 8.2: formatting edits must also invalidate approval.
- *Alternative: textual framing such as `name:length:`.* Rejected: fixed-width binary lengths need no escaping rules.

### D12. Completion-marker primitive

`completion.py`:

- `marker_update(document, item_id, *, checked) -> bytes`: a copy of `document.source` with the item's marker byte set to `x` or space. An unknown item raises `InvalidInputError` with `plan.item.not_found`. The function is pure.
- `write_marker(document, item_id, *, checked) -> bool`: reads the file again; if its bytes differ from `document.source`, raises `BlockedError` with `plan.changed_on_disk`; if the marker already has the requested state, returns `False` without writing; otherwise calls `atomic_write_bytes` and returns `True`.

The write goes to the resolved path of `plan.md`, so a link that stays inside the plan directory (accepted by D9) remains a link. `record_activity` writes `metadata.json` the same way.

The compare-before-write guard belongs to the primitive, not to item 003's drift detection: without it, the primitive would replace whatever is on disk with stale bytes. Item 003 adds what needs state: the lock, the evidence gates and the comparison with the approved digest. Unchecking is supported because section 8.4 has the engine restore a marker, and because the digest tests enumerate all states.

No command exposes the primitive in this change; the item completion transition of item 003 is its first caller.

### D13. Metadata and the `plan record` command

`metadata.json` (camelCase members, like the runtime state example in section 9.2):

```json
{
  "schemaVersion": 1,
  "planId": "organization-permissions",
  "createdAt": "2026-12-03T10:00:00Z",
  "updatedAt": "2026-12-03T11:30:00Z",
  "exploration": { "digest": "sha256:…", "recordedAt": "2026-12-03T10:00:00Z" },
  "proposalRevisions": [
    { "revision": 1, "digest": "sha256:…", "digestVersion": 1, "recordedAt": "2026-12-03T11:30:00Z" }
  ],
  "completion": null
}
```

`completion`, when set, is `{ "completedAt", "digest", "digestVersion", "report" }` with `report` a plan-relative path.

The model is strict with unknown members forbidden. Loading checks the schema version first (`metadata.unsupported_schema_version`), then the members: canonical UTC timestamps, `planId` equal to the directory name, `updatedAt` not before `createdAt`, non-decreasing revisions, digests of the form `sha256:<64 hex>` (`metadata.invalid`, naming the member). A file that fails is never overwritten.

Transitions are pure functions that return the same object when nothing changes, which is how the caller knows whether to write:

- `record_exploration(metadata, plan_id, digest, at)`: sets the `exploration` entry when the digest differs.
- `record_proposal(metadata, plan_id, revision, digest, at)`: appends when revision or digest differs from the last entry; a lower revision raises `metadata.revision_regressed`.
- `record_completion(metadata, digest, report, at)`: sets `completion` once.

Each creates the metadata with `createdAt = at` when given none, keeps `createdAt` otherwise, and sets `updatedAt = max(updatedAt, at)`. Metadata with a completion record accepts no further transition (`metadata.completed`, blocked). The file is written with `atomic_write_bytes` as indented JSON with members in declaration order and a final newline.

**The CLI surface for creation and revision activity.** Section 10 names none, and section 9.2.1 requires metadata from "the first persisted exploration or proposal". The decision is one command:

```
sinsekvo plan record <plan-id> --activity exploration|proposal [--json]
```

- The explore skill calls it with `exploration` after writing `exploration.md`; the propose skill calls it with `proposal` after `plan validate` succeeds. Both are idempotent, so a skill can call them unconditionally.
- `exploration` needs only `exploration.md`, so an exploration-only draft gets its creation time (section 10.1 lists such drafts). `proposal` validates the plan itself and records the plan revision and approval digest; with errors it fails with `plan.invalid` and prints the diagnostics to stderr.
- Content digests make "nothing new" detectable, which section 10.1 requires: reading, listing and no-op calls must not move activity timestamps. A checkbox-only change does not alter the approval digest and therefore records nothing.
- A changed digest under an unchanged revision number is recorded as a new entry rather than rejected. The specification makes the digest, not the revision number, the binding of an approval; forcing a revision bump for every draft edit would add ceremony without adding safety.

Alternatives considered:

- *Record implicitly inside `plan validate`.* Rejected: validation must be read-only, and status and list (item 004) call it.
- *Two commands, or a generic `metadata set`.* Rejected: a larger surface, and a generic setter would let a caller write timestamps, which must come from the CLI clock.
- *Derive activity from file modification times.* Rejected by section 10.1.

`record_completion` has no command here. Item 003 calls it when final acceptance succeeds; it is delivered now, with the schema, so that the write-once rule lives beside the other transitions.

### D14. The `plan validate` command

`service.validate_plan(layout, plan_id, *, openspec_dir, owned_change_ids=frozenset())` returns a `ValidationResult`: the plan ID, the repository-relative plan path, the sorted diagnostics, the legacy format or `None`, and, only when valid, the `PlanDocument` and the `ApprovalDigest`. A pure `parse_plan(data, *, plan_id, path)` underneath takes bytes and returns the outline diagnostics and the model, for unit tests and for reading other plans.

JSON (through `emit_json`, which adds `schemaVersion`):

```json
{
  "planId": "organization-permissions",
  "path": "sinsekvo/plans/organization-permissions/plan.md",
  "valid": true,
  "legacyFormat": null,
  "title": "Organization-based permissions",
  "planSchemaVersion": 2,
  "revision": 1,
  "items": [
    { "id": "001", "title": "Organization data model",
      "changeId": "sv-organization-permissions-001-org-model",
      "dependsOn": [], "checked": true, "line": 19 }
  ],
  "digest": { "algorithm": "sha256", "version": 1, "value": "sha256:…", "inputs": ["plan.md"] },
  "diagnostics": []
}
```

For an invalid plan `title`, `planSchemaVersion`, `revision`, `items` and `digest` are `null`: a partial summary of a plan that failed validation would invite callers to act on guessed structure. `legacyFormat` is `json-plan`, `markdown-without-checkboxes` or `null`. The item flag is named `checked`, not `completed`, because it reports the checkbox and nothing more. Prompts are not part of the summary; `run context` (item 003) exposes them.

Text, on stdout:

```
Plan organization-permissions: valid
  Title:    Organization-based permissions
  Revision: 1
  Items:    2 (1 checked)
    [x] 001 — Organization data model (sv-organization-permissions-001-org-model; depends on: none)
    [ ] 002 — Membership and authorization (sv-organization-permissions-002-memberships; depends on: 001)
  Digest:   sha256:… (sha256, version 1; inputs: plan.md)
```

and for diagnostics, in both the valid-with-warnings and the invalid case:

```
Plan alpha: invalid
  error    sinsekvo/plans/alpha/plan.md:12  plan.item.completion_missing  item 002 has no completion line …
Result: 1 error(s), 0 warning(s)
```

The exit code is 2 when invalid, set with `raise typer.Exit` after the report is printed, as `doctor` does for its own non-zero code; with `--json` each diagnostic is also written to stderr through `diagnostic`. The command resolves the repository root, loads the configuration only to learn `openspec.root`, and writes nothing.

### D15. Tests

- `tests/fixtures/plans/valid/` and `tests/fixtures/plans/invalid/`: Markdown fixture files. A table in `tests/fixtures/plan_corpus.py` maps every invalid file to its expected `(code, line)` pairs; a test fails when a corpus file has no table entry or a table entry has no file, and another when a code that a single file can trigger is produced by no fixture. The codes that need a directory (missing file, legacy JSON, companions, collisions) are covered by tests in temporary repositories.
- The section 8.1 example is cut out of `docs/sinsekvo-specification-v0.5.md` at test time (between the four-backtick fence lines) and the root `plan.md` is read from the repository root, so neither can drift from its source. Item 001 tests already read repository files this way.
- `tests/fixtures/plans.py`: a small renderer that builds plan text from item specifications and a newline style, used for the size test, the marker-state combinations, collisions and CRLF variants.
- Single-byte digest test: for every byte offset of a small valid plan that is not a marker, substitute a space-to-`x` or `x`-to-space swap where applicable and one other differing byte, and assert the result is invalid or has a different digest.
- Marker tests compare old and new bytes position by position and assert exactly one differing offset.
- Size test: the two-second bound of the acceptance criterion is asserted on `validate_plan` in process for a generated 500-item plan. The same plan is also validated through the CLI in a subprocess, asserting the result but not the wall-clock time, because interpreter start-up on a loaded CI runner is not what the criterion measures.
- Command tests use `run_cli` and `snapshot_tree` from item 001 to assert exit codes, stdout, stderr and that the repository is byte-identical after `plan validate`.

- `tests/fixtures/plans/` is excluded from ruff in `pyproject.toml`: ruff also reads Markdown files, the encoding fixtures are deliberately not UTF-8, and no tool may reformat files that are compared byte for byte.

Unit tests need no executable; the integration tests of both commands need only a temporary Git repository, since neither command starts OpenSpec.

## Risks / Trade-offs

- **[Strict forms reject plans a human would call fine]** (trailing space on a completion line, a `*` bullet, a hyphen instead of the em dash) → Each such case has its own code and a message that states the exact accepted form. The strictness is what makes the one-byte update and the digest exclusion provably safe.
- **[`plan record` mutates without the repository lock]** The lock protocol arrives with item 003, and section 10 requires all mutating commands to use it. → The write is atomic, so a reader never sees a partial file; item 003 must wrap `record_activity` in its lock protocol when it introduces it. The call site is one function in `service.py`.
- **[`plan validate` reports the plan's own OpenSpec changes as collisions once the plan runs]** until item 003 supplies `owned_change_ids`. → The parameter exists and is covered by a test now; item 003 only has to pass its recorded identifiers. Before item 003 no plan can be started by Sinsekvo, so no released behavior is affected.
- **[A broken plan elsewhere weakens the collision check]** → Reported as a warning naming that plan, and the collision is caught when that plan is validated.
- **[An unclosed fence hides the rest of the document]** → Reported at the opening line with a message that says the remaining items were not read.
- **[markdown-it-py token shapes could change in a future major release]** → Only seven token attributes are read, all in `blocks.py`, with unit tests on the block conversion; the probe table above was confirmed on the oldest allowed release (3.0.0) and the locked one (4.3.0).
- **[The plan grammar may gain file references later]** → Containment is implemented for the fixed companion set; a future schema version that references files must extend `directory.py` and the digest version together.
- **[Timing assertion in CI]** → Measured in process with a twentyfold margin over the observed time.

## Migration Plan

Nothing is migrated: no earlier release exists and no repository holds Sinsekvo plans. The change only adds commands and modules. Rolling back is reverting the commit.

## Open Questions

None.

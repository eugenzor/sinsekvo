"""The plan corpus: what every fixture file under ``tests/fixtures/plans`` must yield.

Every corpus plan declares ``Plan ID: demo`` unless its point is the plan ID.
``INVALID`` lists the complete diagnostics of a file as ``(code, line)``
pairs in report order; ``VALID`` lists the items as ``(item id, checked)``.
A new rule needs a code constant, a fixture file and its entry here.
"""

from pathlib import Path

from sinsekvo.plans import diagnostics as codes

CORPUS_PLAN_ID = "demo"
CORPUS_DIR = Path(__file__).parent / "plans"
VALID_DIR = CORPUS_DIR / "valid"
INVALID_DIR = CORPUS_DIR / "invalid"

Expected = tuple[tuple[str, int | None], ...]

_TWO_ITEMS = (("001", False), ("002", True))
_THREE_ITEMS = (("001", False), ("002", True), ("003", False))

VALID: dict[str, tuple[tuple[str, bool], ...]] = {
    "minimal.md": _TWO_ITEMS,
    "reference-definitions.md": _TWO_ITEMS,
    "no-final-newline.md": _TWO_ITEMS,
    "dependency-chain.md": _THREE_ITEMS,
    "item-order.md": (("010", False), ("002", True), ("a-1", False)),
    "reordered-entries.md": _TWO_ITEMS,
    "mixed-bullets.md": _TWO_ITEMS,
    "unicode.md": _TWO_ITEMS,
    "setext-headings.md": _TWO_ITEMS,
    "literal-prompt.md": _TWO_ITEMS,
    "whitespace-prompt.md": _TWO_ITEMS,
    "prose-and-lists.md": _TWO_ITEMS,
    "stages.md": _TWO_ITEMS,
    "stages-crlf.md": _TWO_ITEMS,
}

INVALID: dict[str, Expected] = {
    # Encoding
    "encoding-bom.md": ((codes.FILE_ENCODING, None),),
    "encoding-nul.md": ((codes.FILE_ENCODING, None),),
    "encoding-invalid-utf8.md": ((codes.FILE_ENCODING, None),),
    # Title and metadata
    "title-missing.md": ((codes.TITLE_MISSING, 1),),
    "title-paragraph.md": ((codes.CONTENT_UNEXPECTED, 1), (codes.TITLE_MISSING, 1)),
    "title-duplicate.md": ((codes.TITLE_DUPLICATE, 11),),
    "title-empty.md": ((codes.TITLE_EMPTY, 1),),
    "metadata-missing-revision.md": ((codes.METADATA_MISSING, 1),),
    "metadata-missing-list.md": (
        (codes.METADATA_MISSING, 1),
        (codes.METADATA_MISSING, 1),
        (codes.METADATA_MISSING, 1),
    ),
    "metadata-duplicate.md": ((codes.METADATA_DUPLICATE, 6),),
    "metadata-unknown-label.md": ((codes.METADATA_UNKNOWN, 6),),
    "metadata-no-colon.md": ((codes.METADATA_UNKNOWN, 6),),
    "metadata-multiline.md": ((codes.METADATA_MISSING, 1), (codes.METADATA_UNKNOWN, 5)),
    "metadata-second-list.md": ((codes.METADATA_MISSING, 1), (codes.CONTENT_UNEXPECTED, 5)),
    "content-before-metadata.md": ((codes.CONTENT_UNEXPECTED, 3),),
    # Link reference definitions yield no Markdown token but are content all the same
    "reference-before-title.md": ((codes.CONTENT_UNEXPECTED, 1),),
    "reference-before-metadata.md": ((codes.CONTENT_UNEXPECTED, 3),),
    "reference-before-first-item.md": ((codes.CONTENT_UNEXPECTED, 17),),
    "reference-in-item-header.md": ((codes.CONTENT_UNEXPECTED, 23),),
    "reference-before-prompt-fence.md": ((codes.PROMPT_EXTRA_CONTENT, 45),),
    "reference-after-prompt-fence.md": ((codes.PROMPT_EXTRA_CONTENT, 49),),
    # Sections
    "section-missing-criteria.md": ((codes.SECTION_MISSING, 1),),
    "section-duplicate-goal.md": ((codes.SECTION_DUPLICATE, 11),),
    "section-unknown.md": ((codes.SECTION_UNKNOWN, 11),),
    "section-setext-unknown.md": ((codes.GOAL_EMPTY, 7), (codes.SECTION_UNKNOWN, 9)),
    "section-order.md": ((codes.SECTION_ORDER, 11),),
    "heading-unexpected-level3.md": ((codes.HEADING_UNEXPECTED, 9),),
    "heading-unexpected-level4.md": ((codes.HEADING_UNEXPECTED, 13),),
    "heading-unexpected-level4-goal.md": ((codes.HEADING_UNEXPECTED, 9),),
    "goal-empty.md": ((codes.GOAL_EMPTY, 7),),
    "goal-whitespace-only.md": ((codes.GOAL_EMPTY, 7),),
    "criteria-empty.md": ((codes.CRITERIA_EMPTY, 11),),
    "items-empty.md": ((codes.ITEMS_EMPTY, 15),),
    "items-lead-content.md": ((codes.CONTENT_UNEXPECTED, 17),),
    # Item headings
    "item-heading-hyphen.md": ((codes.ITEM_HEADING_FORMAT, 33),),
    "item-heading-no-title.md": ((codes.ITEM_HEADING_FORMAT, 33),),
    "item-id-duplicate.md": ((codes.ITEM_ID_DUPLICATE, 33),),
    "item-id-unsafe.md": ((codes.ITEM_ID_INVALID, 33),),
    # Completion line
    "completion-missing.md": ((codes.ITEM_COMPLETION_MISSING, 33),),
    "completion-duplicate.md": ((codes.ITEM_COMPLETION_DUPLICATE, 20),),
    "completion-uppercase.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-dash.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-empty-brackets.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-wording.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-star-bullet.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-plus-bullet.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-indented.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-two-spaces.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-tab.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-trailing-space.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-split-lines.md": ((codes.ITEM_COMPLETION_UNSUPPORTED, 19),),
    "completion-not-first.md": ((codes.ITEM_COMPLETION_POSITION, 20),),
    "completion-after-paragraph.md": (
        (codes.CONTENT_UNEXPECTED, 19),
        (codes.ITEM_COMPLETION_POSITION, 21),
    ),
    "legacy-no-checkboxes.md": ((codes.LEGACY_NO_COMPLETION_MARKERS, 15),),
    # Item fields
    "item-header-content.md": ((codes.CONTENT_UNEXPECTED, 23),),
    "field-missing-depends.md": ((codes.ITEM_FIELD_MISSING, 17),),
    "field-missing-change-id.md": ((codes.ITEM_FIELD_MISSING, 33),),
    "field-duplicate.md": ((codes.ITEM_FIELD_DUPLICATE, 21),),
    "field-duplicate-with-prompt-text.md": ((codes.ITEM_FIELD_DUPLICATE, 21),),
    "field-unknown.md": ((codes.ITEM_FIELD_UNKNOWN, 22),),
    "field-no-colon.md": ((codes.ITEM_FIELD_UNKNOWN, 22),),
    "change-id-duplicate.md": ((codes.CHANGE_ID_DUPLICATE, 36),),
    "change-id-traversal.md": ((codes.CHANGE_ID_INVALID, 36),),
    "change-id-uppercase.md": ((codes.CHANGE_ID_INVALID, 36),),
    "change-id-empty.md": ((codes.CHANGE_ID_INVALID, 36),),
    # Dependencies
    "dependency-format-empty.md": ((codes.DEPENDENCY_FORMAT, 37),),
    "dependency-format-double-comma.md": ((codes.DEPENDENCY_FORMAT, 37),),
    "dependency-format-none-mixed.md": ((codes.DEPENDENCY_FORMAT, 37),),
    "dependency-format-unsafe.md": ((codes.DEPENDENCY_FORMAT, 37),),
    "dependency-unknown.md": ((codes.DEPENDENCY_UNKNOWN, 37),),
    "dependency-forward.md": ((codes.DEPENDENCY_FORWARD, 21),),
    "dependency-self.md": ((codes.DEPENDENCY_CYCLE, 37),),
    "dependency-cycle-two.md": ((codes.DEPENDENCY_CYCLE, 21), (codes.DEPENDENCY_FORWARD, 21)),
    "dependency-cycle-three.md": ((codes.DEPENDENCY_CYCLE, 21), (codes.DEPENDENCY_FORWARD, 21)),
    "dependency-duplicate.md": ((codes.DEPENDENCY_DUPLICATE, 37),),
    # Item sections
    "item-section-missing-prompt.md": ((codes.ITEM_SECTION_MISSING, 33),),
    "item-section-missing-criteria.md": ((codes.ITEM_SECTION_MISSING, 33),),
    "item-section-order.md": ((codes.ITEM_SECTION_ORDER, 39),),
    "item-section-duplicate.md": ((codes.ITEM_SECTION_DUPLICATE, 49),),
    "item-section-unknown.md": ((codes.ITEM_SECTION_UNKNOWN, 49),),
    "item-criteria-empty.md": ((codes.ITEM_CRITERIA_EMPTY, 39),),
    "item-stages-unchecked.md": ((codes.ITEM_STAGES_UNCHECKED, 33),),
    # Prompt fence
    "prompt-missing.md": ((codes.PROMPT_MISSING, 43), (codes.PROMPT_EXTRA_CONTENT, 45)),
    "prompt-multiple.md": ((codes.PROMPT_MULTIPLE, 49),),
    "prompt-extra-content.md": ((codes.PROMPT_EXTRA_CONTENT, 49),),
    "prompt-fence-tilde.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-four-backticks.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-indented.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-no-info.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-info-markdown.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-info-extra.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-closing-four.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-closing-indented.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-fence-closing-trailing-space.md": ((codes.PROMPT_FENCE_FORMAT, 45),),
    "prompt-empty.md": ((codes.PROMPT_EMPTY, 45),),
    "prompt-blank-lines.md": ((codes.PROMPT_EMPTY, 45),),
    "prompt-unclosed.md": ((codes.PROMPT_UNCLOSED, 45),),
    "prompt-unclosed-no-body.md": ((codes.PROMPT_UNCLOSED, 45),),
    "prompt-closing-fence-inside.md": (
        (codes.PROMPT_EXTRA_CONTENT, 48),
        (codes.PROMPT_MULTIPLE, 49),
    ),
    # Plan identity
    "plan-id-mismatch.md": ((codes.ID_MISMATCH, 3),),
    "plan-id-traversal.md": ((codes.ID_INVALID, 3),),
    "plan-id-uppercase.md": ((codes.ID_INVALID, 3),),
    "schema-version-1.md": ((codes.SCHEMA_VERSION_UNSUPPORTED, 4),),
    "schema-version-3.md": ((codes.SCHEMA_VERSION_UNSUPPORTED, 4),),
    "revision-zero.md": ((codes.REVISION_INVALID, 5),),
    "revision-negative.md": ((codes.REVISION_INVALID, 5),),
    "revision-decimal.md": ((codes.REVISION_INVALID, 5),),
    "revision-leading-zero.md": ((codes.REVISION_INVALID, 5),),
    "revision-word.md": ((codes.REVISION_INVALID, 5),),
    "revision-too-long.md": ((codes.REVISION_INVALID, 5),),
}

DIRECTORY_ONLY_CODES = frozenset(
    {
        codes.FILE_MISSING,
        codes.LEGACY_JSON_PLAN,
        codes.COMPANION_ESCAPES,
        codes.COMPANION_NOT_A_FILE,
        codes.CHANGE_ID_PLAN_COLLISION,
        codes.CHANGE_ID_OPENSPEC_COLLISION,
        codes.COLLISION_UNVERIFIED,
    }
)
"""Codes that need a plan directory and cannot come from parsing one file."""


def valid_plan(name: str) -> bytes:
    return (VALID_DIR / name).read_bytes()


def invalid_plan(name: str) -> bytes:
    return (INVALID_DIR / name).read_bytes()

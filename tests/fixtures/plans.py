"""Building plan documents for tests and reading the two plans the repository ships."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sinsekvo.plans.models import ParsedPlan, PlanDocument, parse_plan

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SPECIFICATION = REPOSITORY_ROOT / "docs" / "sinsekvo-specification-v0.5.md"
ROOT_PLAN = REPOSITORY_ROOT / "plan.md"
ROOT_PLAN_ID = "sinsekvo-mvp"
EXAMPLE_PLAN_ID = "organization-permissions"

_EXAMPLE_OPENING = "````markdown"
_EXAMPLE_CLOSING = "````"
_PROMPT_OPENING = b"```text"
_PROMPT_CLOSING = b"```"


# The lines of a ``Stages`` section as Sinsekvo writes it, without the empty line above it.
STAGES_LINES: tuple[str, ...] = (
    "#### Stages",
    "",
    "| Action  | Model | Effort | Tokens | Price  | Started at        | Duration |",
    "| ------- | ----- | ------ | ------ | ------ | ----------------- | -------- |",
    "| explore | fable | high   | 210k   | ~$0.40 | 2026-12-17 09:02Z | 4m       |",
)


@dataclass(frozen=True)
class ItemSpec:
    """One item of a rendered plan. ``prompt`` uses LF and ends with one.

    ``stages`` holds the lines of a ``Stages`` section after the prompt, each
    without its line ending; ``None`` renders none.
    """

    item_id: str
    change_id: str
    depends_on: tuple[str, ...] = ()
    checked: bool = False
    title: str = "An item"
    criteria: tuple[str, ...] = ("The item is done.",)
    prompt: str = "Implement the item.\n"
    stages: tuple[str, ...] | None = None


def render_plan(
    plan_id: str,
    items: Sequence[ItemSpec],
    *,
    title: str = "Demo plan",
    schema_version: str = "2",
    revision: int = 1,
    goal: str = "Deliver the demonstration.",
    criteria: Sequence[str] = ("The demonstration works.",),
    newline: str = "\n",
    final_newline: bool = True,
) -> bytes:
    """Render a plan in the canonical layout with the given line ending."""
    lines = [
        f"# {title}",
        "",
        f"- Plan ID: {plan_id}",
        f"- Schema version: {schema_version}",
        f"- Revision: {revision}",
        "",
        "## Goal",
        "",
        goal,
        "",
        "## Acceptance criteria",
        "",
        *(f"- {criterion}" for criterion in criteria),
        "",
        "## Items",
    ]
    for item in items:
        lines += [
            "",
            f"### {item.item_id} \N{EM DASH} {item.title}",
            "",
            f"- [{'x' if item.checked else ' '}] Complete",
            f"- Change ID: {item.change_id}",
            f"- Depends on: {', '.join(item.depends_on) or 'none'}",
            "",
            "#### Acceptance criteria",
            "",
            *(f"- {criterion}" for criterion in item.criteria),
            "",
            "#### Prompt",
            "",
            "```text",
            *item.prompt.removesuffix("\n").split("\n"),
            "```",
        ]
        if item.stages is not None:
            lines += ["", *item.stages]
    text = newline.join(lines) + (newline if final_newline else "")
    return text.encode("utf-8")


def chained_items(count: int, plan_id: str = "demo") -> list[ItemSpec]:
    """``count`` items numbered from 001, each depending on its predecessor."""
    return [
        ItemSpec(
            item_id=f"{number:03d}",
            change_id=f"sv-{plan_id}-{number:03d}-step",
            depends_on=(f"{number - 1:03d}",) if number > 1 else (),
            title=f"Step {number}",
            prompt=f"Implement step {number}.\n",
        )
        for number in range(1, count + 1)
    ]


def section_8_1_example() -> bytes:
    """The example plan of specification section 8.1, cut from the specification itself."""
    lines = SPECIFICATION.read_text(encoding="utf-8").split("\n")
    start = lines.index(_EXAMPLE_OPENING)
    end = lines.index(_EXAMPLE_CLOSING, start + 1)
    return ("\n".join(lines[start + 1 : end]) + "\n").encode("utf-8")


def root_plan() -> bytes:
    """This repository's own plan."""
    return ROOT_PLAN.read_bytes()


def fenced_prompts(data: bytes) -> list[bytes]:
    """The bytes between each ```text line and the next ``` line of an LF document.

    A plain line scan, independent of the parser: it is valid only for
    documents whose every such fence is a prompt, like the two shipped plans.
    """
    prompts: list[bytes] = []
    current: list[bytes] | None = None
    for line in data.split(b"\n"):
        if current is None:
            if line == _PROMPT_OPENING:
                current = []
        elif line == _PROMPT_CLOSING:
            prompts.append(b"".join(part + b"\n" for part in current))
            current = None
        else:
            current.append(line)
    return prompts


def strip_stages(data: bytes, plan_id: str = "demo") -> bytes:
    """The bytes of a valid plan without the recorded range of any ``Stages`` section."""
    plan = parse(data, plan_id).plan
    assert plan is not None
    kept = bytearray()
    position = 0
    for item in plan.items:
        if item.stages_range is not None:
            start, end = item.stages_range
            kept += data[position:start]
            position = end
    return bytes(kept + data[position:])


def stages_of(data: bytes, item_id: str, plan_id: str = "demo") -> bytes | None:
    """The bytes of the recorded ``Stages`` section of ``item_id``, or ``None``."""
    plan = parse(data, plan_id).plan
    assert plan is not None
    item = plan.item(item_id)
    assert item is not None
    if item.stages_range is None:
        return None
    start, end = item.stages_range
    return data[start:end]


def parse(data: bytes, plan_id: str = "demo") -> ParsedPlan:
    """Parse plan bytes as the plan of the directory ``plan_id``."""
    return parse_plan(data, plan_id=plan_id, path=f"sinsekvo/plans/{plan_id}/plan.md")


def document_for(data: bytes, plan_id: str = "demo", path: Path | None = None) -> PlanDocument:
    """The validated document of plan bytes that must be valid."""
    parsed = parse(data, plan_id)
    assert parsed.plan is not None, parsed.diagnostics
    return PlanDocument(path or Path("plan.md"), data, parsed.plan)


def write_plan(repo: Path, plan_id: str, data: bytes) -> Path:
    """Write ``data`` as ``sinsekvo/plans/<plan_id>/plan.md`` and return the plan directory."""
    directory = repo / "sinsekvo" / "plans" / plan_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "plan.md").write_bytes(data)
    return directory

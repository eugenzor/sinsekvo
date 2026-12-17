"""The validated plan model."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sinsekvo.plans.models import Plan, PlanDocument, PlanItem, parse_plan
from tests.fixtures.plan_corpus import INVALID, invalid_plan, valid_plan
from tests.fixtures.plans import document_for, parse


def _item(**changes: Any) -> PlanItem:
    values: dict[str, Any] = {
        "id": "001",
        "title": "First item",
        "line": 17,
        "checked": False,
        "marker_offset": 200,
        "change_id": "sv-demo-001-first",
        "depends_on": (),
        "criteria": ("The first item is done.",),
        "prompt": "Implement the first item.\n",
    }
    values.update(changes)
    return PlanItem(**values)


def _plan(**changes: Any) -> Plan:
    values: dict[str, Any] = {
        "plan_id": "demo",
        "title": "Demo plan",
        "schema_version": 2,
        "revision": 1,
        "goal": "Deliver the demonstration.",
        "criteria": ("The demonstration works.",),
        "items": (_item(),),
    }
    values.update(changes)
    return Plan(**values)


def test_clean_outline_yields_the_model_of_the_fixture() -> None:
    data = valid_plan("minimal.md")
    parsed = parse(data)

    assert parsed.diagnostics == ()
    assert parsed.plan == Plan(
        plan_id="demo",
        title="Demo plan",
        schema_version=2,
        revision=1,
        goal="Deliver the demonstration.",
        criteria=("The demonstration works.",),
        items=(
            PlanItem(
                id="001",
                title="First item",
                line=17,
                checked=False,
                marker_offset=data.index(b"- [ ] Complete") + 3,
                end_offset=data.index(b"\n### 002"),
                change_id="sv-demo-001-first",
                depends_on=(),
                criteria=("The first item is done.",),
                prompt="Implement the first item.\n",
            ),
            PlanItem(
                id="002",
                title="Second item",
                line=33,
                checked=True,
                marker_offset=data.index(b"- [x] Complete") + 3,
                end_offset=len(data),
                change_id="sv-demo-002-second",
                depends_on=("001",),
                criteria=("The second item is done.",),
                prompt="Implement the second item.\n",
            ),
        ),
    )


@pytest.mark.parametrize("name", sorted(INVALID))
def test_outline_with_errors_yields_no_model(name: str) -> None:
    assert parse(invalid_plan(name)).plan is None


def test_parse_plan_reports_the_given_path_and_reads_nothing_from_disk() -> None:
    parsed = parse_plan(invalid_plan("goal-empty.md"), plan_id="demo", path="some/where/plan.md")

    assert [item.path for item in parsed.diagnostics] == ["some/where/plan.md"]


def test_item_lookup_by_identifier() -> None:
    plan = document_for(valid_plan("minimal.md")).plan

    found = plan.item("002")

    assert found is not None
    assert found.title == "Second item"
    assert plan.item("999") is None


def test_models_are_frozen() -> None:
    plan = _plan()

    with pytest.raises(ValidationError):
        plan.revision = 2  # type: ignore[misc]
    with pytest.raises(ValidationError):
        plan.items[0].checked = True  # type: ignore[misc]


def test_document_keeps_the_exact_bytes() -> None:
    data = valid_plan("unicode.md")

    document = document_for(data, path=Path("somewhere/plan.md"))

    assert document == PlanDocument(Path("somewhere/plan.md"), data, document.plan)
    assert document.source is data


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "1/2"},
        {"id": "Bad"},
        {"id": ""},
        {"change_id": "../x"},
        {"change_id": "Sv-Demo"},
        {"depends_on": ("Bad_ID",)},
        {"criteria": ()},
        {"criteria": ("  ",)},
        {"prompt": ""},
        {"prompt": " \n\t\n"},
        {"title": " "},
        {"line": 0},
        {"marker_offset": -1},
        {"checked": 1},
        {"depends_on": ["001"]},
        {"unknown": "member"},
    ],
)
def test_item_that_breaks_a_rule_cannot_be_constructed(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _item(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"plan_id": "../escape"},
        {"plan_id": "Demo"},
        {"revision": 0},
        {"revision": -1},
        {"revision": "1"},
        {"schema_version": 1},
        {"schema_version": 3},
        {"title": ""},
        {"goal": "\n"},
        {"criteria": ()},
        {"criteria": ("",)},
        {"items": ()},
    ],
)
def test_plan_that_breaks_a_rule_cannot_be_constructed(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _plan(**changes)


def test_duplicate_item_id_cannot_be_constructed() -> None:
    items = (_item(), _item(change_id="sv-demo-001-other"))

    with pytest.raises(ValidationError, match="item identifiers must be unique"):
        _plan(items=items)


def test_duplicate_change_id_cannot_be_constructed() -> None:
    items = (_item(), _item(id="002"))

    with pytest.raises(ValidationError, match="change identifiers must be unique"):
        _plan(items=items)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("002",), ()),
        ((), ("002",)),
        ((), ("999",)),
        ((), ("001", "001")),
        (("002",), ("001",)),
    ],
    ids=["forward", "self", "unknown", "repeated", "cycle"],
)
def test_broken_dependencies_cannot_be_constructed(
    first: tuple[str, ...], second: tuple[str, ...]
) -> None:
    items = (
        _item(depends_on=first),
        _item(id="002", change_id="sv-demo-002-second", depends_on=second),
    )

    with pytest.raises(ValidationError, match="every dependency must name an earlier item"):
        _plan(items=items)


def test_valid_plan_with_dependencies_can_be_constructed() -> None:
    items = (_item(), _item(id="002", change_id="sv-demo-002-second", depends_on=("001",)))

    assert _plan(items=items).items[1].depends_on == ("001",)

"""Identifier validation."""

import pytest

from sinsekvo.core.identifiers import (
    WORKER_ID_MAX_LENGTH,
    IdentifierKind,
    validate_change_id,
    validate_identifier,
    validate_item_id,
    validate_plan_id,
    validate_worker_id,
)
from sinsekvo.errors import InvalidInputError


def test_valid_identifiers_are_accepted() -> None:
    assert validate_plan_id("organization-permissions") == "organization-permissions"
    assert validate_item_id("001") == "001"
    assert (
        validate_change_id("sv-organization-permissions-001-org-model")
        == "sv-organization-permissions-001-org-model"
    )


@pytest.mark.parametrize(
    "value",
    [
        "",
        "a/b",
        "a\\b",
        "a.b",
        "..",
        "../etc",
        "a b",
        " a",
        "a\n",
        "a\tb",
        "Abc",
        "a\0b",
        "a--b",
        "-a",
        "a-",
        "a_b",
        "ä",
        "$(id)",
    ],
)
@pytest.mark.parametrize("kind", list(IdentifierKind))
def test_malformed_identifiers_are_rejected(value: str, kind: IdentifierKind) -> None:
    with pytest.raises(InvalidInputError) as raised:
        validate_identifier(value, kind)

    assert raised.value.exit_code == 2
    assert raised.value.code == "identifier.invalid"


@pytest.mark.parametrize(
    ("kind", "limit"),
    [(IdentifierKind.PLAN, 64), (IdentifierKind.ITEM, 32), (IdentifierKind.CHANGE, 128)],
)
def test_length_limits(kind: IdentifierKind, limit: int) -> None:
    assert validate_identifier("a" * limit, kind) == "a" * limit
    with pytest.raises(InvalidInputError):
        validate_identifier("a" * (limit + 1), kind)


def test_non_string_is_rejected() -> None:
    with pytest.raises(InvalidInputError):
        validate_identifier(7, IdentifierKind.PLAN)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["a1b2c3", "agent_7-X", "A" * WORKER_ID_MAX_LENGTH, "0"])
def test_valid_worker_identifiers_are_accepted(value: str) -> None:
    assert validate_worker_id(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "../../etc",
        "a/b",
        "a\\b",
        ".",
        "..",
        "a.b",
        "a b",
        "a\x00b",
        "a\nb",
        "\u00e9",
        "A" * (WORKER_ID_MAX_LENGTH + 1),
    ],
)
def test_malformed_worker_identifiers_are_rejected(value: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        validate_worker_id(value)

    assert caught.value.code == "identifier.invalid"

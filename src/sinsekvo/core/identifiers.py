"""Validation of plan, item and change identifiers.

Identifiers end up in file and directory names, so they are restricted to the
slug form OpenSpec itself accepts for change names: lowercase letters, digits
and single hyphens between them.
"""

import re
from enum import Enum

from sinsekvo.errors import InvalidInputError

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class IdentifierKind(Enum):
    """The kinds of identifier and their maximum lengths."""

    PLAN = ("plan", 64)
    ITEM = ("item", 32)
    CHANGE = ("change", 128)
    ASSET = ("asset", 64)

    @property
    def label(self) -> str:
        return self.value[0]

    @property
    def max_length(self) -> int:
        return self.value[1]


def validate_identifier(value: str, kind: IdentifierKind) -> str:
    """Return ``value`` unchanged if it is a safe identifier of ``kind``."""
    if not isinstance(value, str) or not value:
        raise InvalidInputError(
            f"{kind.label} identifier must be a non-empty string",
            code="identifier.invalid",
        )
    if len(value) > kind.max_length:
        raise InvalidInputError(
            f"{kind.label} identifier is longer than {kind.max_length} characters",
            code="identifier.invalid",
        )
    if _SLUG.fullmatch(value) is None:
        raise InvalidInputError(
            f"{kind.label} identifier {value!r} is invalid: use lowercase letters, "
            "digits and single hyphens between them",
            code="identifier.invalid",
        )
    return value


def validate_plan_id(value: str) -> str:
    return validate_identifier(value, IdentifierKind.PLAN)


def validate_item_id(value: str) -> str:
    return validate_identifier(value, IdentifierKind.ITEM)


def validate_change_id(value: str) -> str:
    return validate_identifier(value, IdentifierKind.CHANGE)

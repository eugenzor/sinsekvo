"""Constrained text fields shared by the persisted JSON documents."""

from collections.abc import Callable
from typing import Annotated

from pydantic import AfterValidator

from sinsekvo.core.clock import format_timestamp, parse_timestamp
from sinsekvo.core.hashing import DIGEST_PREFIX
from sinsekvo.core.identifiers import validate_change_id, validate_item_id, validate_plan_id
from sinsekvo.core.paths import validate_relative_path
from sinsekvo.errors import InvalidInputError

_HEX_DIGITS = frozenset("0123456789abcdef")
SHA256_HEX_LENGTH = 64


def _from_input_error(check: Callable[[str], object], value: str) -> str:
    try:
        check(value)
    except InvalidInputError as error:
        raise ValueError(error.message) from error
    return value


def canonical_timestamp(value: str) -> str:
    """Accept only UTC timestamps in the form ``YYYY-MM-DDTHH:MM:SSZ``."""
    try:
        parsed = parse_timestamp(value)
    except InvalidInputError as error:
        raise ValueError(error.message) from error
    if format_timestamp(parsed) != value:
        raise ValueError("timestamp must be UTC in the form YYYY-MM-DDTHH:MM:SSZ")
    return value


def is_sha256_hex(digits: str) -> bool:
    """Whether ``digits`` are 64 lowercase hexadecimal digits."""
    return len(digits) == SHA256_HEX_LENGTH and _HEX_DIGITS.issuperset(digits)


def sha256_value(value: str) -> str:
    """Accept only ``sha256:<64 lowercase hexadecimal digits>``."""
    if not value.startswith(DIGEST_PREFIX) or not is_sha256_hex(value.removeprefix(DIGEST_PREFIX)):
        raise ValueError("digest must have the form sha256:<64 lowercase hexadecimal digits>")
    return value


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain a character that is not whitespace")
    return value


Timestamp = Annotated[str, AfterValidator(canonical_timestamp)]
Sha256Value = Annotated[str, AfterValidator(sha256_value)]
PlanIdText = Annotated[
    str, AfterValidator(lambda value: _from_input_error(validate_plan_id, value))
]
ItemIdText = Annotated[
    str, AfterValidator(lambda value: _from_input_error(validate_item_id, value))
]
ChangeIdText = Annotated[
    str, AfterValidator(lambda value: _from_input_error(validate_change_id, value))
]
RelativePathText = Annotated[
    str, AfterValidator(lambda value: _from_input_error(validate_relative_path, value))
]
NonBlankText = Annotated[str, AfterValidator(_non_blank)]

"""Timezone-aware UTC timestamps in ISO 8601 form."""

from datetime import UTC, datetime

from sinsekvo.errors import InvalidInputError

_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> datetime:
    """The current time in UTC with second precision."""
    return datetime.now(UTC).replace(microsecond=0)


def format_timestamp(value: datetime) -> str:
    """Render an aware datetime as ``YYYY-MM-DDTHH:MM:SSZ``."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidInputError("timestamp has no timezone information", code="timestamp.naive")
    return value.astimezone(UTC).strftime(_FORMAT)


def parse_timestamp(text: str) -> datetime:
    """Parse an ISO 8601 timestamp, rejecting values without a timezone."""
    try:
        value = datetime.fromisoformat(text)
    except (TypeError, ValueError) as error:
        raise InvalidInputError(
            f"timestamp {text!r} is not valid ISO 8601", code="timestamp.invalid"
        ) from error
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidInputError(
            f"timestamp {text!r} has no timezone information", code="timestamp.naive"
        )
    return value.astimezone(UTC)

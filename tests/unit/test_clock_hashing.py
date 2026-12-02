"""UTC timestamps and SHA-256 helpers."""

import re
from datetime import UTC, datetime, timedelta, timezone

import pytest

from sinsekvo.core.clock import format_timestamp, parse_timestamp, utc_now
from sinsekvo.core.hashing import sha256_digest, sha256_hex
from sinsekvo.errors import InvalidInputError

TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def test_now_is_aware_utc_with_second_precision() -> None:
    now = utc_now()

    assert now.tzinfo is UTC
    assert now.microsecond == 0
    assert TIMESTAMP.fullmatch(format_timestamp(now))


def test_format_converts_other_timezones_to_utc() -> None:
    value = datetime(2026, 11, 30, 21, 30, 5, tzinfo=timezone(timedelta(hours=1)))

    assert format_timestamp(value) == "2026-11-30T20:30:05Z"


def test_format_rejects_naive_values() -> None:
    with pytest.raises(InvalidInputError) as raised:
        format_timestamp(datetime(2026, 11, 30, 20, 30, 5))

    assert raised.value.code == "timestamp.naive"


def test_parse_round_trips() -> None:
    parsed = parse_timestamp("2026-11-30T20:30:05Z")

    assert parsed == datetime(2026, 11, 30, 20, 30, 5, tzinfo=UTC)
    assert format_timestamp(parsed) == "2026-11-30T20:30:05Z"


def test_parse_normalizes_offsets_to_utc() -> None:
    assert parse_timestamp("2026-11-30T21:30:05+01:00") == datetime(
        2026, 11, 30, 20, 30, 5, tzinfo=UTC
    )


def test_parse_rejects_timestamps_without_timezone() -> None:
    with pytest.raises(InvalidInputError) as raised:
        parse_timestamp("2026-11-30T20:30:05")

    assert raised.value.code == "timestamp.naive"


@pytest.mark.parametrize("text", ["", "yesterday", "2026-13-40T00:00:00Z"])
def test_parse_rejects_invalid_text(text: str) -> None:
    with pytest.raises(InvalidInputError) as raised:
        parse_timestamp(text)

    assert raised.value.code == "timestamp.invalid"


def test_sha256_helpers() -> None:
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    assert sha256_hex(b"abc") == expected
    assert sha256_digest(b"abc") == "sha256:" + expected
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", sha256_digest(b""))

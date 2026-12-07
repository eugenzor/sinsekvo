"""The OpenSpec compatibility matrix."""

import pytest

from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.openspec.compat import (
    MINIMUM_VERSION,
    SUPPORTED_RANGE,
    TESTED_RELEASES,
    Compatibility,
    Version,
    classify,
    format_tested_releases,
)


def test_version_parsing_and_ordering() -> None:
    assert Version.parse("2.2.0\n") == Version(2, 2, 0)
    assert str(Version.parse(" 10.20.30 ")) == "10.20.30"
    assert Version(2, 10, 0) > Version(2, 9, 9)


@pytest.mark.parametrize("text", ["", "v2.2.0", "2.2", "2.2.0-beta.1", "OpenSpec 2.2.0", "a.b.c"])
def test_unparseable_version_quotes_the_output(text: str) -> None:
    with pytest.raises(IncompatibleEnvironmentError) as raised:
        Version.parse(text)

    assert raised.value.code == "openspec.version_unreadable"
    assert raised.value.detail == repr(text.strip())
    assert repr(text.strip()) not in raised.value.message


def test_matrix_values() -> None:
    assert Version(2, 2, 0) == MINIMUM_VERSION
    assert (Version(2, 2, 0), Version(2, 3, 0)) == TESTED_RELEASES
    assert SUPPORTED_RANGE == ">=2.2.0, <3.0.0"
    assert format_tested_releases() == "2.2.0, 2.3.0"


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("2.2.0", Compatibility.TESTED),
        ("2.3.0", Compatibility.TESTED),
        ("2.2.1", Compatibility.UNTESTED),
        ("2.3.1", Compatibility.UNTESTED),
        ("2.9.0", Compatibility.UNTESTED),
        ("2.1.9", Compatibility.UNSUPPORTED),
        ("2.0.0", Compatibility.UNSUPPORTED),
        ("1.9.0", Compatibility.UNSUPPORTED),
        ("3.0.0", Compatibility.UNSUPPORTED),
    ],
)
def test_classification(version: str, expected: Compatibility) -> None:
    assert classify(Version.parse(version)) is expected


def test_every_tested_release_is_inside_the_supported_range() -> None:
    assert all(classify(release) is Compatibility.TESTED for release in TESTED_RELEASES)
    assert all(release >= MINIMUM_VERSION for release in TESTED_RELEASES)

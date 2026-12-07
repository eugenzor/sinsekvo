"""The OpenSpec compatibility matrix.

Bump ``TESTED_RELEASES`` only after the contract tests pass against the new
release; the release pinned in CI must be one of them.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from sinsekvo.errors import IncompatibleEnvironmentError

_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True, order=True)
class Version:
    """A ``MAJOR.MINOR.PATCH`` release number."""

    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, text: str) -> "Version":
        match = _VERSION.fullmatch(text.strip())
        if match is None:
            raise IncompatibleEnvironmentError(
                "OpenSpec reported an unrecognized version",
                code="openspec.version_unreadable",
                detail=repr(text.strip()),
                remediation=f"install an OpenSpec release in the range {SUPPORTED_RANGE}",
            )
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


class Compatibility(StrEnum):
    """How a detected release relates to the matrix."""

    TESTED = "tested"
    UNTESTED = "untested"
    UNSUPPORTED = "unsupported"


MINIMUM_VERSION = Version(2, 2, 0)
UPPER_BOUND_EXCLUSIVE = Version(3, 0, 0)
TESTED_RELEASES: tuple[Version, ...] = (Version(2, 2, 0), Version(2, 3, 0))
SUPPORTED_RANGE = f">={MINIMUM_VERSION}, <{UPPER_BOUND_EXCLUSIVE}"


def format_tested_releases() -> str:
    return ", ".join(str(release) for release in TESTED_RELEASES)


def classify(version: Version) -> Compatibility:
    """Classify ``version`` as tested, untested within the range, or unsupported."""
    if version in TESTED_RELEASES:
        return Compatibility.TESTED
    if MINIMUM_VERSION <= version < UPPER_BOUND_EXCLUSIVE:
        return Compatibility.UNTESTED
    return Compatibility.UNSUPPORTED

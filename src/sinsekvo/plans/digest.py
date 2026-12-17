"""The approval digest of a plan, versions 1 and 2.

    u64(n)  = n as 8 bytes, unsigned, big-endian
    stream  = b"sinsekvo plan digest v<version>\\n"
            + u64(number of inputs)
            + for each input, in order:
                u64(len(name)) + name + u64(len(content)) + content
    value   = "sha256:" + lowercase hexadecimal SHA-256 of stream

The first input is ``plan.md`` with the byte of every validated completion
marker set to a space. In version 2 the recorded byte range of every
``Stages`` section is removed from it as well, since the command line writes
that section when an item completes; nothing else is normalized. Companion
inputs follow, sorted by the bytes of their plan-relative names. Adding an
input, or changing the framing, needs a new version number, because an
approval stores the version beside the value. Version 1 stays computable, so
an approval recorded under it can still be compared.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.plans.directory import PLAN_FILE
from sinsekvo.plans.models import PlanDocument

DIGEST_ALGORITHM = "sha256"
# The version a new approval is recorded under.
DIGEST_VERSION = 2
DIGEST_VERSIONS = (1, 2)

_HEADERS = {1: b"sinsekvo plan digest v1\n", 2: b"sinsekvo plan digest v2\n"}
_UNCHECKED = ord(" ")


@dataclass(frozen=True)
class ApprovalDigest:
    """A digest with what is needed to recompute and compare it."""

    algorithm: str
    version: int
    value: str
    inputs: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "version": self.version,
            "value": self.value,
            "inputs": list(self.inputs),
        }


def _u64(number: int) -> bytes:
    return number.to_bytes(8, "big")


def normalized_plan_bytes(document: PlanDocument, version: int = DIGEST_VERSION) -> bytes:
    """The plan input of ``version``: markers set to a space, in version 2 without sections."""
    data = bytearray(document.source)
    for item in document.plan.items:
        data[item.marker_offset] = _UNCHECKED
    if version == 1:
        return bytes(data)
    ranges = sorted(
        item.stages_range for item in document.plan.items if item.stages_range is not None
    )
    kept = bytearray()
    position = 0
    for start, end in ranges:
        kept += data[position:start]
        position = end
    kept += data[position:]
    return bytes(kept)


def approval_digest(
    document: PlanDocument, companions: Mapping[str, bytes], *, version: int = DIGEST_VERSION
) -> ApprovalDigest:
    """Compute the digest of ``version`` over the plan and its approved companion inputs.

    ``companions`` maps plan-relative POSIX paths to exact file bytes. In
    digest versions 1 and 2 the caller passes ``proposal.md`` when it exists
    and nothing else.
    """
    if version not in DIGEST_VERSIONS:
        raise ValueError(f"digest version {version} is not supported")
    if PLAN_FILE in companions:
        raise ValueError(f"{PLAN_FILE} is the first digest input and cannot be a companion")
    inputs = [
        (PLAN_FILE.encode(), normalized_plan_bytes(document, version)),
        *sorted((name.encode(), content) for name, content in companions.items()),
    ]
    stream = bytearray(_HEADERS[version] + _u64(len(inputs)))
    for name, content in inputs:
        stream += _u64(len(name)) + name + _u64(len(content)) + content
    return ApprovalDigest(
        algorithm=DIGEST_ALGORITHM,
        version=version,
        value=sha256_digest(bytes(stream)),
        inputs=tuple(name.decode() for name, _ in inputs),
    )

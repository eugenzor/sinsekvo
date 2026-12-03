"""The approval digest of a plan, version 1.

    u64(n)  = n as 8 bytes, unsigned, big-endian
    stream  = b"sinsekvo plan digest v1\\n"
            + u64(number of inputs)
            + for each input, in order:
                u64(len(name)) + name + u64(len(content)) + content
    value   = "sha256:" + lowercase hexadecimal SHA-256 of stream

The first input is ``plan.md`` with the byte of every validated completion
marker set to a space; nothing else is normalized. Companion inputs follow,
sorted by the bytes of their plan-relative names. Adding an input, or
changing the framing, needs a new version number, because an approval stores
the version beside the value.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.plans.directory import PLAN_FILE
from sinsekvo.plans.models import PlanDocument

DIGEST_ALGORITHM = "sha256"
DIGEST_VERSION = 1

_HEADER = b"sinsekvo plan digest v1\n"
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


def normalized_plan_bytes(document: PlanDocument) -> bytes:
    """The plan bytes with every item's completion marker set to a space."""
    data = bytearray(document.source)
    for item in document.plan.items:
        data[item.marker_offset] = _UNCHECKED
    return bytes(data)


def approval_digest(document: PlanDocument, companions: Mapping[str, bytes]) -> ApprovalDigest:
    """Compute the digest over the plan and its approved companion inputs.

    ``companions`` maps plan-relative POSIX paths to exact file bytes. In
    digest version 1 the caller passes ``proposal.md`` when it exists and
    nothing else.
    """
    if PLAN_FILE in companions:
        raise ValueError(f"{PLAN_FILE} is the first digest input and cannot be a companion")
    inputs = [
        (PLAN_FILE.encode(), normalized_plan_bytes(document)),
        *sorted((name.encode(), content) for name, content in companions.items()),
    ]
    stream = bytearray(_HEADER + _u64(len(inputs)))
    for name, content in inputs:
        stream += _u64(len(name)) + name + _u64(len(content)) + content
    return ApprovalDigest(
        algorithm=DIGEST_ALGORITHM,
        version=DIGEST_VERSION,
        value=sha256_digest(bytes(stream)),
        inputs=tuple(name.decode() for name, _ in inputs),
    )

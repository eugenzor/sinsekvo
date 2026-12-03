"""Observed versus requested execution settings of an attempt.

A value the caller does not report is recorded as the literal ``unknown``
and never counts as a mismatch. A reported model matches the requested
alias when it is the alias itself or a resolved identifier
``claude-<alias>-<suffix>``, because Claude Code resolves aliases to dated
identifiers.
"""

from sinsekvo.persistence.state import Provenance

UNKNOWN = "unknown"
PROVENANCE_MISMATCH = "provenance.mismatch"


def observed(value: str | None) -> str:
    """The value to record: the reported value, or ``unknown``."""
    return value if value else UNKNOWN


def model_matches(requested: str, reported: str) -> bool:
    if reported in (UNKNOWN, requested):
        return True
    return reported.startswith(f"claude-{requested}-")


def effort_matches(requested: str, reported: str) -> bool:
    return reported in (UNKNOWN, requested)


def mismatches(provenance: Provenance, model: str, effort: str) -> list[str]:
    """Descriptions of every reported value that differs from the requested one."""
    found = []
    if not model_matches(provenance.requested_model, model):
        found.append(f"model {model!r} was reported, {provenance.requested_model!r} requested")
    if not effort_matches(provenance.requested_effort, effort):
        found.append(f"effort {effort!r} was reported, {provenance.requested_effort!r} requested")
    return found

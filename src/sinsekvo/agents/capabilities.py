"""What the host documentation states about requesting a model and an effort.

Sources, read on 2026-12-05: code.claude.com/docs/en/sub-agents (a subagent
``model`` of ``inherit`` runs on the parent's model) and /model-config (Opus
4.6 and Sonnet 4.6 have no ``xhigh``; Claude Code silently runs the highest
supported level at or below the request). The table is a deny-list: a model
it does not name is never reported as supported or unsupported. Codex effort
levels depend on the model and the client and are not checked.
"""

from dataclasses import dataclass
from typing import Literal

from sinsekvo.agents.router import CODEX_PROVIDER, StageRoute

CLAUDE_ALIASES = frozenset({"fable", "opus", "sonnet", "haiku"})
UNREQUESTABLE_MODELS = frozenset({"inherit", "default"})
# Model identifiers (matched as substrings) and the efforts they lack.
UNSUPPORTED_EFFORTS: dict[str, frozenset[str]] = {
    "claude-opus-4-6": frozenset({"xhigh"}),
    "claude-sonnet-4-6": frozenset({"xhigh"}),
}


@dataclass(frozen=True)
class CapabilityFinding:
    severity: Literal["error", "warning"]
    message: str
    remediation: str


def effort_unsupported(model: str, effort: str) -> bool:
    """Whether the table states that ``model`` cannot run ``effort``."""
    return any(
        known in model and effort in efforts for known, efforts in UNSUPPORTED_EFFORTS.items()
    )


def stage_findings(provider: str, route: StageRoute) -> list[CapabilityFinding]:
    """What is known to be wrong, or unconfirmed, about one stage's requested settings."""
    if provider == CODEX_PROVIDER:
        return []
    stage = route.stage.value
    findings = []
    if route.model in UNREQUESTABLE_MODELS:
        findings.append(
            CapabilityFinding(
                "error",
                f"stage {stage} requests the model `{route.model}`, so it would run on the "
                "orchestrator's model instead of an explicitly configured one",
                f"configure an explicit model for the {stage} stage in sinsekvo/config.yaml",
            )
        )
    elif route.model not in CLAUDE_ALIASES and "claude" not in route.model:
        findings.append(
            CapabilityFinding(
                "warning",
                f"stage {stage} requests the model `{route.model}`, which is neither a Claude "
                "alias nor a Claude model identifier; whether Claude Code can run it is not "
                "confirmed",
                "use a Claude alias or a full Claude model identifier",
            )
        )
    if effort_unsupported(route.model, route.effort):
        findings.append(
            CapabilityFinding(
                "error",
                f"stage {stage} requests effort `{route.effort}` on `{route.model}`, which does "
                "not support it; the host would run a lower effort",
                f"choose an effort that `{route.model}` supports, or another model",
            )
        )
    return findings

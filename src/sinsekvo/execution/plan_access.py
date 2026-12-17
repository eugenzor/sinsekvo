"""The repository, its configuration and the validated plan, as execution commands see them."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sinsekvo.config import LoadedConfig, default_config, load_config
from sinsekvo.core.identifiers import validate_plan_id
from sinsekvo.core.paths import ProjectLayout, find_repository_root, resolve_within
from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.persistence.runtime import RuntimePaths
from sinsekvo.persistence.state import PlanState, load_state
from sinsekvo.plans.digest import ApprovalDigest
from sinsekvo.plans.models import PlanDocument
from sinsekvo.plans.service import PlanInvalidError, ValidationResult, validate_plan

ApprovalCheck = Literal["missing", "matches", "differs"]


@dataclass(frozen=True)
class Workspace:
    """The repository root, its resolved configuration and its OpenSpec directory."""

    layout: ProjectLayout
    loaded: LoadedConfig
    openspec_dir: Path

    @classmethod
    def discover(cls, start: Path) -> "Workspace":
        """The workspace of the repository containing ``start``; defaults without a config file."""
        layout = ProjectLayout(find_repository_root(start))
        if layout.config_path.is_file():
            loaded = load_config(layout.config_path, root=layout.root)
        else:
            loaded = default_config()
        return cls(layout, loaded, resolve_within(layout.root, loaded.config.openspec.root))

    def runtime(self, plan_id: str) -> RuntimePaths:
        return RuntimePaths.for_plan(self.layout, plan_id)

    def adapter(self) -> OpenSpecAdapter:
        return OpenSpecAdapter.from_config(self.layout.root, self.loaded.config)


@dataclass(frozen=True)
class ValidPlan:
    """A plan that validated with the ownership its state records, and its digest."""

    document: PlanDocument
    digest: ApprovalDigest
    result: ValidationResult


def recorded_state(workspace: Workspace, plan_id: str) -> PlanState | None:
    """The plan's runtime state, read without changing anything; ``None`` before approval."""
    validate_plan_id(plan_id)
    return load_state(workspace.runtime(plan_id))


def version_1_approval(state: PlanState | None) -> str | None:
    """The digest of the current approval when it was recorded under digest version 1."""
    approval = None if state is None else state.approval
    if approval is None or approval.digest_version != 1:
        return None
    return approval.digest


def validate_with_state(workspace: Workspace, plan_id: str, state: PlanState | None) -> ValidPlan:
    """Validate the plan with the ownership and approval of ``state``; an invalid plan raises.

    The digest is computed in the version of the current approval when that
    approval still matches in it, and in the current version otherwise.
    """
    owned = frozenset() if state is None else state.owned_change_ids()
    result = validate_plan(
        workspace.layout,
        plan_id,
        openspec_dir=workspace.openspec_dir,
        owned_change_ids=owned,
        version_1_approval=version_1_approval(state),
    )
    if result.document is None or result.digest is None:
        raise PlanInvalidError(result)
    return ValidPlan(result.document, result.digest, result)


def check_approval(state: PlanState, digest: ApprovalDigest) -> ApprovalCheck:
    """Whether the current digest equals the recorded approval."""
    if state.approval is None:
        return "missing"
    if (state.approval.digest, state.approval.digest_version) == (digest.value, digest.version):
        return "matches"
    return "differs"

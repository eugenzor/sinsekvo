"""The two plan use cases behind the command line: validate a plan and record activity."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sinsekvo.core.clock import utc_now
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import InvalidInputError
from sinsekvo.plans import diagnostics as codes
from sinsekvo.plans.collisions import CollisionCache, collision_diagnostics
from sinsekvo.plans.diagnostics import Diagnostic, has_errors, sort_diagnostics
from sinsekvo.plans.digest import DIGEST_VERSION, ApprovalDigest, approval_digest
from sinsekvo.plans.directory import (
    EXPLORATION_FILE,
    METADATA_FILE,
    PLAN_FILE,
    PROPOSAL_FILE,
    PlanDirectory,
    check_companions,
    companion_problem,
    has_json_plan,
    is_present,
    locate_plan_directory,
)
from sinsekvo.plans.metadata import (
    PlanMetadata,
    load_metadata,
    metadata_document,
    record_exploration,
    record_proposal,
    require_not_completed,
    save_metadata,
)
from sinsekvo.plans.models import PlanDocument, parse_plan

LegacyFormat = Literal["json-plan", "markdown-without-checkboxes"]
Activity = Literal["exploration", "proposal"]

PLAN_INVALID = "plan.invalid"
EXPLORATION_MISSING = "plan.exploration_missing"


@dataclass(frozen=True)
class ValidationResult:
    """The outcome of validating one plan directory.

    ``document`` and ``digest`` are present exactly when the plan is valid.
    """

    plan_id: str
    path: str
    diagnostics: tuple[Diagnostic, ...]
    legacy_format: LegacyFormat | None
    document: PlanDocument | None
    digest: ApprovalDigest | None

    @property
    def valid(self) -> bool:
        return not has_errors(self.diagnostics)

    @property
    def error_count(self) -> int:
        return sum(1 for diagnostic in self.diagnostics if diagnostic.severity == "error")

    @property
    def warning_count(self) -> int:
        return len(self.diagnostics) - self.error_count

    def to_json(self) -> dict[str, Any]:
        """The result object of ``plan validate --json``.

        An invalid plan reports no summary: a partial one would invite callers
        to act on guessed structure.
        """
        plan = self.document.plan if self.document is not None else None
        return {
            "planId": self.plan_id,
            "path": self.path,
            "valid": self.valid,
            "legacyFormat": self.legacy_format,
            "title": plan.title if plan is not None else None,
            "planSchemaVersion": plan.schema_version if plan is not None else None,
            "revision": plan.revision if plan is not None else None,
            "items": (
                [
                    {
                        "id": item.id,
                        "title": item.title,
                        "changeId": item.change_id,
                        "dependsOn": list(item.depends_on),
                        "checked": item.checked,
                        "line": item.line,
                    }
                    for item in plan.items
                ]
                if plan is not None
                else None
            ),
            "digest": self.digest.to_json() if self.digest is not None else None,
            "diagnostics": [diagnostic.to_json() for diagnostic in self.diagnostics],
        }

    def to_text(self) -> list[str]:
        """The lines of the human-readable report."""
        verdict = "valid" if self.valid else "invalid"
        legacy = f" (legacy format: {self.legacy_format})" if self.legacy_format else ""
        lines = [f"Plan {self.plan_id}: {verdict}{legacy}"]
        if self.document is not None and self.digest is not None:
            plan = self.document.plan
            checked = sum(1 for item in plan.items if item.checked)
            lines.append(f"  Title:    {plan.title}")
            lines.append(f"  Revision: {plan.revision}")
            lines.append(f"  Items:    {len(plan.items)} ({checked} checked)")
            for item in plan.items:
                mark = "x" if item.checked else " "
                depends_on = ", ".join(item.depends_on) or "none"
                lines.append(
                    f"    [{mark}] {item.id} \N{EM DASH} {item.title} "
                    f"({item.change_id}; depends on: {depends_on})"
                )
            lines.append(
                f"  Digest:   {self.digest.value} ({self.digest.algorithm}, "
                f"version {self.digest.version}; inputs: {', '.join(self.digest.inputs)})"
            )
        if self.diagnostics:
            lines.extend(diagnostic.to_text() for diagnostic in self.diagnostics)
            lines.append(f"Result: {self.error_count} error(s), {self.warning_count} warning(s)")
        return lines


class PlanInvalidError(InvalidInputError):
    """An operation needs a valid plan and the plan has errors."""

    default_code = PLAN_INVALID

    def __init__(self, result: ValidationResult) -> None:
        super().__init__(
            f"plan `{result.plan_id}` is invalid: {result.error_count} error(s)",
            remediation=f"run `sinsekvo plan validate {result.plan_id}` and repair the plan",
        )
        self.result = result


@dataclass(frozen=True)
class RecordResult:
    """The outcome of recording activity: the metadata and whether it was written."""

    plan_id: str
    activity: Activity
    changed: bool
    path: str
    metadata: PlanMetadata

    def to_json(self) -> dict[str, Any]:
        return {
            "planId": self.plan_id,
            "activity": self.activity,
            "changed": self.changed,
            "path": self.path,
            "metadata": metadata_document(self.metadata),
        }

    def to_text(self) -> str:
        if self.changed:
            return f"Recorded {self.activity} activity for plan {self.plan_id} in {self.path}"
        return (
            f"{self.activity.capitalize()} activity for plan {self.plan_id} "
            f"is already up to date in {self.path}"
        )


def current_digest(
    document: PlanDocument, companions: dict[str, bytes], version_1_approval: str | None
) -> ApprovalDigest:
    """The digest a plan is reported and compared with.

    Version 1 when ``version_1_approval``, the digest of an approval that may
    have been recorded under version 1, equals the version 1 digest of the plan;
    version 2 in every other case. A version 1 and a version 2 value never
    coincide, so a version 2 approval passed here never selects version 1.
    """
    if version_1_approval is not None:
        earlier = approval_digest(document, companions, version=1)
        if earlier.value == version_1_approval:
            return earlier
    return approval_digest(document, companions, version=DIGEST_VERSION)


def _validate_directory(
    layout: ProjectLayout,
    directory: PlanDirectory,
    *,
    openspec_dir: Path,
    owned_change_ids: frozenset[str],
    collisions: CollisionCache | None = None,
    version_1_approval: str | None = None,
) -> ValidationResult:
    usable, found = check_companions(directory)
    diagnostics = list(found)
    plan_path = directory.relative_file(PLAN_FILE)
    legacy_format: LegacyFormat | None = None
    legacy_json = has_json_plan(directory.path)
    if legacy_json:
        legacy_format = "json-plan"
        diagnostics.append(
            Diagnostic(
                codes.LEGACY_JSON_PLAN,
                "error",
                "plan.json is a legacy JSON plan. Explicit migration and review are required: "
                "write the plan as plan.md in the Markdown format, review it and approve it "
                "again. Sinsekvo does not convert it",
                directory.relative_file("plan.json"),
            )
        )

    data: bytes | None = None
    parsed = None
    if PLAN_FILE in usable:
        data = directory.read(PLAN_FILE)
        parsed = parse_plan(data, plan_id=directory.plan_id, path=plan_path)
        diagnostics.extend(parsed.diagnostics)
        if parsed.lacks_completion_markers and legacy_format is None:
            legacy_format = "markdown-without-checkboxes"
        if parsed.outline is not None:
            diagnostics.extend(
                collision_diagnostics(
                    layout,
                    directory,
                    parsed.outline,
                    openspec_dir=openspec_dir,
                    owned_change_ids=owned_change_ids,
                    cache=collisions,
                )
            )
    elif not is_present(directory.file(PLAN_FILE)) and not legacy_json:
        diagnostics.append(
            Diagnostic(
                codes.FILE_MISSING,
                "error",
                f"the plan directory holds no {PLAN_FILE}",
                plan_path,
            )
        )

    ordered = sort_diagnostics(diagnostics)
    document: PlanDocument | None = None
    digest: ApprovalDigest | None = None
    if not has_errors(ordered):
        if data is None or parsed is None or parsed.plan is None:
            raise RuntimeError("a plan without errors yielded no validated model")
        document = PlanDocument(directory.file(PLAN_FILE), data, parsed.plan)
        companions = (
            {PROPOSAL_FILE: directory.read(PROPOSAL_FILE)} if PROPOSAL_FILE in usable else {}
        )
        digest = current_digest(document, companions, version_1_approval)
    return ValidationResult(
        plan_id=directory.plan_id,
        path=plan_path,
        diagnostics=ordered,
        legacy_format=legacy_format,
        document=document,
        digest=digest,
    )


def validate_plan(
    layout: ProjectLayout,
    plan_id: str,
    *,
    openspec_dir: Path,
    owned_change_ids: frozenset[str] = frozenset(),
    collisions: CollisionCache | None = None,
    version_1_approval: str | None = None,
) -> ValidationResult:
    """Validate ``sinsekvo/plans/<plan_id>/``. Nothing is written and no program is started.

    ``owned_change_ids`` are the change IDs the caller knows this plan owns;
    an OpenSpec change with one of them is not a collision. A plan that has
    never been started owns none. ``collisions`` shares the readings of other
    plans across the validations of one invocation. ``version_1_approval``
    selects the digest version, as :func:`current_digest` describes.
    """
    directory = locate_plan_directory(layout, plan_id)
    return _validate_directory(
        layout,
        directory,
        openspec_dir=openspec_dir,
        owned_change_ids=owned_change_ids,
        collisions=collisions,
        version_1_approval=version_1_approval,
    )


def _require_companion(directory: PlanDirectory, name: str) -> None:
    """Fail unless ``name``, if present, is a regular file that stays inside the plan directory."""
    if not is_present(directory.file(name)):
        return
    problem = companion_problem(directory.path, name)
    if problem is not None:
        raise InvalidInputError(
            f"{directory.relative_file(name)}: {problem.message}", code=problem.code
        )


def record_activity(
    layout: ProjectLayout,
    plan_id: str,
    activity: Activity,
    *,
    openspec_dir: Path,
    owned_change_ids: frozenset[str] = frozenset(),
    at: datetime | None = None,
    version_1_approval: str | None = None,
) -> RecordResult:
    """Record exploration or proposal activity in ``metadata.json``.

    The file is written only when the recorded content changed, so a repeated
    call moves no timestamp. ``at`` defaults to the current time.
    ``owned_change_ids`` are the changes the plan owns, as for
    :func:`validate_plan`: a revised plan whose items already have their
    changes is as valid as it was before they existed.
    """
    directory = locate_plan_directory(layout, plan_id)
    _require_companion(directory, METADATA_FILE)
    metadata_path = directory.file(METADATA_FILE)
    current = load_metadata(metadata_path, plan_id=plan_id)
    if current is not None:
        require_not_completed(current)
    moment = at if at is not None else utc_now()
    if activity == "exploration":
        _require_companion(directory, EXPLORATION_FILE)
        exploration = directory.file(EXPLORATION_FILE)
        if not exploration.exists():
            raise InvalidInputError(
                f"{directory.relative_file(EXPLORATION_FILE)} does not exist; there is no "
                "exploration to record",
                code=EXPLORATION_MISSING,
            )
        updated = record_exploration(
            current, plan_id, sha256_digest(directory.read(EXPLORATION_FILE)), moment
        )
    else:
        result = _validate_directory(
            layout,
            directory,
            openspec_dir=openspec_dir,
            owned_change_ids=owned_change_ids,
            version_1_approval=version_1_approval,
        )
        if result.document is None or result.digest is None:
            raise PlanInvalidError(result)
        updated = record_proposal(
            current, plan_id, result.document.plan.revision, result.digest, moment
        )
    changed = updated is not current
    if changed:
        # Replacing the resolved file keeps a link inside the plan directory a link.
        save_metadata(metadata_path.resolve(), updated)
    return RecordResult(
        plan_id=plan_id,
        activity=activity,
        changed=changed,
        path=directory.relative_file(METADATA_FILE),
        metadata=updated,
    )

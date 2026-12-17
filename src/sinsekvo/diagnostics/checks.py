"""The diagnostic checks of the project foundation."""

from pathlib import Path
from typing import Any

from sinsekvo.agents.overrides import HostEnvironment
from sinsekvo.agents.router import resolve_routes
from sinsekvo.config import LoadedConfig, default_config, load_config
from sinsekvo.core.paths import ProjectLayout, find_repository_root
from sinsekvo.diagnostics.assets import (
    ASSETS_CONFLICTS,
    ASSETS_DEFINITIONS,
    ASSETS_FILES,
    ASSETS_MANIFEST,
    HOST_OVERRIDES,
    ROUTING_CAPABILITIES,
    ROUTING_CODEX,
    check_assets_conflicts,
    check_assets_definitions,
    check_assets_files,
    check_assets_manifest,
    check_host_overrides,
    check_routing_capabilities,
    check_routing_codex,
    initial_asset_facts,
)
from sinsekvo.diagnostics.registry import (
    Check,
    DoctorContext,
    Finding,
    Purpose,
    Report,
    run_checks,
)
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.execution.worktree import is_work_tree
from sinsekvo.installer.bundle import Bundle
from sinsekvo.openspec.adapter import INIT_REMEDIATION, OpenSpecAdapter
from sinsekvo.openspec.compat import (
    SUPPORTED_RANGE,
    TESTED_RELEASES,
    Compatibility,
    classify,
    format_tested_releases,
)
from sinsekvo.openspec.workflows import OPTIONAL_SKILL_FALLBACKS, discover_workflows

REPOSITORY_ROOT = "repository.root"
PROJECT_LAYOUT = "project.layout"
CONFIG_VALID = "config.valid"
CONFIG_LEGACY = "config.legacy"
ROUTING_STAGES = "routing.stages"
OPENSPEC_EXECUTABLE = "openspec.executable"
OPENSPEC_VERSION = "openspec.version"
OPENSPEC_ROOT = "openspec.root"
OPENSPEC_SCHEMA = "openspec.schema"
OPENSPEC_RESPONSES = "openspec.responses"
OPENSPEC_WORKFLOWS = "openspec.workflows"
REPOSITORY_GIT = "repository.git"
EXECUTION_POLICY = "execution.policy"

RESTORE_SKILLS_REMEDIATION = (
    "restore OpenSpec's workflow skills with `openspec update`, or install them with "
    "`openspec init --tools claude`"
)


def _initial_facts() -> dict[str, Any]:
    return {
        "root": None,
        "configuration": {"path": None, "source": None, "digest": None, "stages": None},
        "openspec": {
            "executable": None,
            "version": None,
            "compatibility": None,
            "supportedRange": SUPPORTED_RANGE,
            "testedReleases": [str(release) for release in TESTED_RELEASES],
            "root": None,
            "schema": None,
            "workflows": [],
        },
        **initial_asset_facts(),
    }


def _root(context: DoctorContext) -> Path:
    if context.root is None:
        raise RuntimeError("the repository root check has not established a root")
    return context.root


def _loaded(context: DoctorContext) -> LoadedConfig:
    if context.loaded is None:
        raise RuntimeError("the configuration check has not established a configuration")
    return context.loaded


def _adapter(context: DoctorContext) -> OpenSpecAdapter:
    if context.adapter is None:
        raise RuntimeError("the executable check has not established an adapter")
    return context.adapter


def check_repository_root(context: DoctorContext) -> list[Finding]:
    context.root = find_repository_root(context.start)
    context.facts["root"] = str(context.root)
    return []


def check_project_layout(context: DoctorContext) -> list[Finding]:
    layout = ProjectLayout(_root(context))
    missing = [
        layout.relative(directory) + "/"
        for directory in layout.directories()
        if not directory.is_dir()
    ]
    if not layout.config_path.is_file():
        missing.append(layout.relative(layout.config_path))
    if not missing:
        return []
    return [
        Finding(
            PROJECT_LAYOUT,
            "error",
            "Sinsekvo is not initialized here: missing " + ", ".join(missing),
            "run `sinsekvo init`",
        )
    ]


def check_config_valid(context: DoctorContext) -> list[Finding]:
    layout = ProjectLayout(_root(context))
    facts = context.facts["configuration"]
    if not layout.config_path.is_file():
        context.loaded = default_config()
        facts.update(source="defaults", digest=context.loaded.digest)
        return [
            Finding(
                CONFIG_VALID,
                "info",
                "no configuration file exists; the bundled defaults are in effect",
            )
        ]
    facts["path"] = layout.relative(layout.config_path)
    try:
        context.loaded = load_config(layout.config_path, root=layout.root)
    except InvalidInputError as error:
        # The remaining checks still inspect OpenSpec, using the defaults.
        context.loaded = default_config()
        facts["source"] = "invalid"
        return [
            Finding(
                CONFIG_VALID,
                "error",
                error.message,
                error.remediation or f"correct {facts['path']}",
            )
        ]
    facts.update(source="file", digest=context.loaded.digest)
    return []


def check_config_legacy(context: DoctorContext) -> list[Finding]:
    return [
        Finding(CONFIG_LEGACY, "error", finding.message, finding.remediation)
        for finding in _loaded(context).legacy_findings
    ]


def check_routing_stages(context: DoctorContext) -> list[Finding]:
    routes = resolve_routes(_loaded(context))
    context.facts["configuration"]["stages"] = {
        stage.value: {"worker": route.worker, "model": route.model, "effort": route.effort}
        for stage, route in routes.items()
    }
    return []


def check_openspec_executable(context: DoctorContext) -> list[Finding]:
    adapter = OpenSpecAdapter.from_config(_root(context), _loaded(context).config)
    context.facts["openspec"]["executable"] = str(adapter.resolve_executable())
    context.adapter = adapter
    return []


def check_openspec_version(context: DoctorContext) -> list[Finding]:
    version = _adapter(context).detect_version()
    compatibility = classify(version)
    context.facts["openspec"].update(version=str(version), compatibility=compatibility.value)
    if compatibility is Compatibility.UNSUPPORTED:
        return [
            Finding(
                OPENSPEC_VERSION,
                "error",
                f"OpenSpec {version} is not supported; supported range is {SUPPORTED_RANGE}",
                f"install a supported OpenSpec release (tested: {format_tested_releases()})",
            )
        ]
    if compatibility is Compatibility.UNTESTED:
        return [
            Finding(
                OPENSPEC_VERSION,
                "warning",
                f"OpenSpec {version} is inside the supported range {SUPPORTED_RANGE} "
                "but has not been tested with this Sinsekvo release",
                f"prefer a tested OpenSpec release: {format_tested_releases()}",
            )
        ]
    return []


def check_openspec_root(context: DoctorContext) -> list[Finding]:
    adapter = _adapter(context)
    relative = adapter.openspec_dir.relative_to(_root(context)).as_posix()
    if not adapter.openspec_dir.is_dir():
        return [
            Finding(
                OPENSPEC_ROOT,
                "error",
                f"OpenSpec is not initialized: {relative}/ does not exist",
                INIT_REMEDIATION,
            )
        ]
    context.facts["openspec"]["root"] = relative
    return []


def check_openspec_schema(context: DoctorContext) -> list[Finding]:
    context.facts["openspec"]["schema"] = _adapter(context).require_schema()
    return []


def check_openspec_responses(context: DoctorContext) -> list[Finding]:
    adapter = _adapter(context)
    adapter.require_local_root(adapter.list_changes())
    return []


def check_openspec_workflows(context: DoctorContext) -> list[Finding]:
    provider = _loaded(context).config.agent.provider
    discovery = discover_workflows(provider, _root(context), context.home)
    context.facts["openspec"]["workflows"] = [
        {
            "name": skill.name,
            "required": skill.required,
            "found": skill.found,
            "scope": skill.scope,
            "path": None if skill.path is None else str(skill.path),
        }
        for skill in discovery.skills
    ]
    searched = ", ".join(str(directory) for directory in discovery.searched)
    findings = []
    for skill in discovery.skills:
        if skill.found:
            continue
        if skill.required:
            findings.append(
                Finding(
                    OPENSPEC_WORKFLOWS,
                    "error",
                    f"required OpenSpec workflow skill `{skill.name}` is not installed "
                    f"(searched: {searched})",
                    RESTORE_SKILLS_REMEDIATION,
                )
            )
        else:
            findings.append(
                Finding(
                    OPENSPEC_WORKFLOWS,
                    "info",
                    f"optional OpenSpec skill `{skill.name}` is not installed; "
                    + OPTIONAL_SKILL_FALLBACKS[skill.name],
                )
            )
    return findings


def check_repository_git(context: DoctorContext) -> list[Finding]:
    root = _root(context)
    try:
        inside = is_work_tree(root)
        problem = None if inside else f"{root} is not inside a Git work tree"
    except IncompatibleEnvironmentError as error:
        problem = error.message
    if problem is None:
        return []
    return [
        Finding(
            REPOSITORY_GIT,
            "error" if context.purpose == "execution" else "warning",
            f"{problem}; `sinsekvo run start` requires Git",
            "run Sinsekvo inside a Git work tree (`git init`) with Git on the search path",
        )
    ]


def check_execution_policy(context: DoctorContext) -> list[Finding]:
    if _loaded(context).config.execution.stop_on_failure:
        return []
    return [
        Finding(
            EXECUTION_POLICY,
            "error",
            "`execution.stop_on_failure` is false, but execution is sequential and always stops "
            "at the first blocked item, so the setting cannot be honored",
            "set `execution.stop_on_failure: true` in sinsekvo/config.yaml",
        )
    ]


def default_checks() -> list[Check]:
    """The registered checks in execution order. Later components append to it."""
    return [
        Check(REPOSITORY_ROOT, check_repository_root),
        Check(PROJECT_LAYOUT, check_project_layout, (REPOSITORY_ROOT,)),
        Check(CONFIG_VALID, check_config_valid, (REPOSITORY_ROOT,)),
        Check(CONFIG_LEGACY, check_config_legacy, (CONFIG_VALID,)),
        Check(ROUTING_STAGES, check_routing_stages, (CONFIG_VALID,)),
        Check(OPENSPEC_EXECUTABLE, check_openspec_executable, (REPOSITORY_ROOT,)),
        Check(OPENSPEC_VERSION, check_openspec_version, (OPENSPEC_EXECUTABLE,)),
        Check(OPENSPEC_ROOT, check_openspec_root, (OPENSPEC_VERSION,)),
        Check(OPENSPEC_SCHEMA, check_openspec_schema, (OPENSPEC_ROOT,)),
        Check(OPENSPEC_RESPONSES, check_openspec_responses, (OPENSPEC_ROOT,)),
        Check(OPENSPEC_WORKFLOWS, check_openspec_workflows, (REPOSITORY_ROOT,)),
        Check(REPOSITORY_GIT, check_repository_git, (REPOSITORY_ROOT,)),
        Check(EXECUTION_POLICY, check_execution_policy, (CONFIG_VALID,)),
        Check(ROUTING_CAPABILITIES, check_routing_capabilities, (ROUTING_STAGES,)),
        Check(ROUTING_CODEX, check_routing_codex, (CONFIG_VALID,)),
        Check(ASSETS_MANIFEST, check_assets_manifest, (PROJECT_LAYOUT, CONFIG_VALID)),
        Check(ASSETS_FILES, check_assets_files, (ASSETS_MANIFEST,)),
        Check(ASSETS_DEFINITIONS, check_assets_definitions, (ASSETS_MANIFEST,)),
        Check(ASSETS_CONFLICTS, check_assets_conflicts, (ASSETS_MANIFEST,)),
        Check(HOST_OVERRIDES, check_host_overrides, (ROUTING_STAGES,)),
    ]


def run_doctor(
    start: Path,
    home: Path,
    purpose: Purpose = "doctor",
    *,
    bundle: Bundle | None = None,
    host: HostEnvironment | None = None,
) -> Report:
    """Run every registered check for the repository that contains ``start``.

    Execution preflight runs the same checks with the ``execution`` purpose,
    under which a check may treat a finding as blocking that is only a
    warning for ``doctor``. ``bundle`` and ``host`` default to the installed
    package's bundle and this machine's Claude Code environment.
    """
    context = DoctorContext(
        start=start,
        home=home,
        purpose=purpose,
        bundle=bundle,
        host=host,
        facts=_initial_facts(),
    )
    return run_checks(context, default_checks())

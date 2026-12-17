"""The assets of this release install into a fresh repository and diagnose as current."""

import json
from pathlib import Path

from sinsekvo.installer.bundle import packaged_bundle
from sinsekvo.resources import read_resource_bytes
from tests.fixtures.agent import prepare
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import events_of, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.release import AGENT_VERSIONS, SKILL_VERSIONS
from tests.fixtures.repos import install_required_skills, snapshot_tree

WORKERS = (
    "sinsekvo-openspec-apply",
    "sinsekvo-openspec-archive",
    "sinsekvo-openspec-explore",
    "sinsekvo-openspec-propose",
    "sinsekvo-verify",
)
RELEASED_SKILLS = SKILL_VERSIONS


def _names(directory: Path) -> list[str]:
    return sorted(entry.name for entry in directory.iterdir())


def test_init_installs_the_release_and_doctor_reports_it_current(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    upstream = home_dir / ".claude" / "skills"
    install_required_skills(upstream)
    before = snapshot_tree(upstream)

    init = run_cli("init", "--json", cwd=openspec_repo)
    doctor = run_cli("doctor", "--json", cwd=openspec_repo)
    check = run_cli("update", "--check", "--json", cwd=openspec_repo)

    assert init.returncode == 0, init.stderr
    claude = openspec_repo / ".claude"
    assert _names(claude / "skills") == sorted(SKILLS)
    for skill in SKILLS:
        assert _names(claude / "skills" / skill) == ["SKILL.md"]
        assert (claude / "skills" / skill / "SKILL.md").read_bytes() == read_resource_bytes(
            f"skills/{skill}/SKILL.md"
        )
    assert _names(claude / "commands" / "sinsekvo") == sorted(f"{name}.md" for name in WORKFLOWS)
    for workflow in WORKFLOWS:
        assert (
            claude / "commands" / "sinsekvo" / f"{workflow}.md"
        ).read_bytes() == read_resource_bytes(f"templates/commands/{workflow}.md")
    assert _names(claude / "agents") == [f"{worker}.md" for worker in WORKERS]

    installed = [
        (asset["kind"], asset["name"], asset["version"]) for asset in init.json()["assets"]
    ]
    assert sorted(installed) == sorted(
        [
            *(("skill", skill, SKILL_VERSIONS[skill]) for skill in SKILLS),
            *(("command", workflow, "1") for workflow in WORKFLOWS),
            *(("agent", worker, AGENT_VERSIONS[worker]) for worker in WORKERS),
        ]
    )
    restart = {advice["adapter"]: advice["restart"] for advice in init.json()["sessionRestart"]}
    assert restart == {"claude-code": "required"}

    assert doctor.returncode == 0, doctor.stdout
    report = doctor.json()
    assert report["ok"] is True
    assert [
        finding for finding in report["findings"] if finding["check"].startswith("assets")
    ] == []
    statuses = {check["id"]: check["status"] for check in report["checks"]}
    assert {
        statuses[name]
        for name in ("assets.manifest", "assets.files", "assets.definitions", "assets.conflicts")
    } == {"passed"}
    assert check.returncode == 0, check.stdout
    assert snapshot_tree(upstream) == before


def test_installed_definitions_carry_the_final_instructions(
    initialized_repo: Path,
) -> None:
    for template in packaged_bundle().agents:
        definition = (initialized_repo / ".claude" / "agents" / f"{template.name}.md").read_text(
            encoding="utf-8"
        )

        assert definition.endswith(template.instructions)
        assert f"name: {template.name}\n" in definition


def test_manifest_records_every_asset_of_the_release(initialized_repo: Path) -> None:
    manifest = json.loads((initialized_repo / "sinsekvo" / ".installation.json").read_bytes())

    recorded = {(entry["kind"], entry["name"]): entry["version"] for entry in manifest["assets"]}

    assert recorded == {
        **{("skill", skill): SKILL_VERSIONS[skill] for skill in SKILLS},
        **{("command", workflow): "1" for workflow in WORKFLOWS},
        **{("agent", worker): AGENT_VERSIONS[worker] for worker in WORKERS},
    }


def test_run_start_records_the_six_skills_with_their_versions(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, start=False)

    started = agent.start()

    assert started.returncode == 0, started.stderr
    assert started.json()["skillVersions"] == RELEASED_SKILLS
    assert state_of(initialized_repo)["run"]["skillVersions"] == RELEASED_SKILLS
    event = next(e for e in events_of(initialized_repo) if e["type"] == "run.started")
    assert event["data"]["skillVersions"] == RELEASED_SKILLS

"""The installer through the command line: init, doctor, a configuration edit, update."""

from pathlib import Path

from tests.fixtures.bundle_rules import SKILLS
from tests.fixtures.cli import run_cli
from tests.fixtures.engine import approve, commit_all, start, write_demo_plan
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.release import claude_code_paths
from tests.fixtures.repos import install_required_skills, snapshot_tree
from tests.fixtures.snapshots import tree_snapshot

DEFINITIONS = [
    "sinsekvo-openspec-apply.md",
    "sinsekvo-openspec-archive.md",
    "sinsekvo-openspec-explore.md",
    "sinsekvo-openspec-propose.md",
    "sinsekvo-verify.md",
]


def test_installer_lifecycle(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    install_required_skills(openspec_repo / ".claude" / "skills")
    openspec_skills = snapshot_tree(openspec_repo / ".claude" / "skills")
    openspec_root = snapshot_tree(openspec_repo / "openspec")
    home = snapshot_tree(home_dir)

    init = run_cli("init", "--json", cwd=openspec_repo)
    assert init.returncode == 0, init.stderr
    summary = init.json()
    assert summary["adapters"] == ["claude-code"]
    assert summary["manifestPath"] == "sinsekvo/.installation.json"
    assert sorted(asset["path"] for asset in summary["assets"]) == claude_code_paths()
    assert (
        sorted(
            asset["path"].split("/")[-1] for asset in summary["assets"] if asset["kind"] == "agent"
        )
        == DEFINITIONS
    )
    assert {asset["action"] for asset in summary["assets"]} == {"install"}
    assert summary["nextSteps"] == ["sinsekvo doctor"]
    assert [advice["adapter"] for advice in summary["sessionRestart"]] == ["claude-code"]
    assert sorted(p.name for p in (openspec_repo / ".claude" / "agents").iterdir()) == DEFINITIONS

    assert run_cli("doctor", cwd=openspec_repo).returncode == 0
    assert run_cli("update", "--check", cwd=openspec_repo).returncode == 0

    before = tree_snapshot(openspec_repo)
    again = run_cli("init", cwd=openspec_repo)
    assert again.returncode == 0, again.stderr
    assert tree_snapshot(openspec_repo) == before
    assert "  unchanged" in again.stdout
    assert "claude-code: not-needed" in again.stdout

    config = openspec_repo / "sinsekvo" / "config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8").replace(
            "    apply:\n      model: opus\n      effort: medium\n",
            "    apply:\n      model: opus\n      effort: high\n",
        ),
        encoding="utf-8",
    )
    doctor = run_cli("doctor", cwd=openspec_repo)
    assert doctor.returncode == 4
    assert ".claude/agents/sinsekvo-openspec-apply.md" in doctor.stdout
    assert "run `sinsekvo update`" in doctor.stdout
    write_demo_plan(openspec_repo)
    commit_all(openspec_repo)
    approve(openspec_repo)
    refused = start(openspec_repo)
    assert refused.returncode == 4
    assert "[assets.definitions]" in refused.stderr

    check = run_cli("update", "--check", cwd=openspec_repo)
    assert check.returncode == 3
    assert "render   .claude/agents/sinsekvo-openspec-apply.md" in check.stdout
    updated = run_cli("update", cwd=openspec_repo)
    assert updated.returncode == 0, updated.stderr
    assert "Synchronized: yes" in updated.stdout
    assert "effort: high" in (
        openspec_repo / ".claude" / "agents" / "sinsekvo-openspec-apply.md"
    ).read_text(encoding="utf-8")
    assert run_cli("update", "--check", cwd=openspec_repo).returncode == 0
    assert run_cli("doctor", cwd=openspec_repo).returncode == 0
    commit_all(openspec_repo)
    started = start(openspec_repo)
    assert started.returncode == 0, started.stderr
    assert started.json()["routing"]["apply"]["effort"] == "high"

    skills = snapshot_tree(openspec_repo / ".claude" / "skills")
    assert {key: value for key, value in skills.items() if not key.startswith("sinsekvo-")} == (
        openspec_skills
    )
    assert sorted(key for key in skills if key.startswith("sinsekvo-") and "/" not in key) == (
        sorted(SKILLS)
    )
    assert snapshot_tree(openspec_repo / "openspec") == openspec_root
    assert snapshot_tree(home_dir) == home
    assert fake_openspec.only_read_commands_were_used()


def test_help_lists_update(openspec_repo: Path) -> None:
    result = run_cli("update", "--help", cwd=openspec_repo)

    assert result.returncode == 0
    for option in ("--check", "--migrate-legacy-verify", "--take-over-lock", "--json"):
        assert option in result.stdout

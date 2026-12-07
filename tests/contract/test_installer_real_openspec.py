"""The installer in a repository whose OpenSpec skills the real ``openspec init`` installed."""

import subprocess
from pathlib import Path

import pytest

from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.cli import run_cli
from tests.fixtures.real import run_real
from tests.fixtures.repos import snapshot_tree

pytestmark = pytest.mark.contract


@pytest.fixture
def claude_repo(
    tmp_path: Path, home_dir: Path, real_openspec: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """A Git repository with OpenSpec and its Claude Code skills installed in project scope."""
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    repo = tmp_path / "claude-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    run_real(
        real_openspec,
        repo,
        "init",
        "--tools",
        "claude",
        "--scope",
        "project",
        "--no-animation",
        ".",
    )
    return repo


def test_init_doctor_and_update_keep_openspec_untouched(claude_repo: Path) -> None:
    # OpenSpec 2.2.0 keeps its skills in .agents/skills and links them from .claude/skills.
    skills = snapshot_tree(claude_repo / ".claude" / "skills")
    shared = snapshot_tree(claude_repo / ".agents")
    openspec = snapshot_tree(claude_repo / "openspec")
    assert (claude_repo / ".claude" / "skills" / "openspec-apply-change" / "SKILL.md").is_file()

    init = run_cli("init", "--json", cwd=claude_repo)
    doctor = run_cli("doctor", "--json", cwd=claude_repo)
    check = run_cli("update", "--check", cwd=claude_repo)
    update = run_cli("update", cwd=claude_repo)

    assert init.returncode == 0, init.stderr
    assert doctor.returncode == 0, doctor.stdout
    assert check.returncode == 0, check.stdout
    assert update.returncode == 0, update.stdout
    assert {
        item["found"] for item in doctor.json()["openspec"]["workflows"] if item["required"]
    } == {True}
    assert len(list((claude_repo / ".claude" / "agents").iterdir())) == 5
    installed = snapshot_tree(claude_repo / ".claude" / "skills")
    own = {key: value for key, value in installed.items() if key.startswith("sinsekvo-")}
    assert {key: value for key, value in installed.items() if key not in own} == skills
    assert sorted(key for key in own if "/" not in key) == sorted(SKILLS)
    assert sorted(
        path.name for path in (claude_repo / ".claude" / "commands" / "sinsekvo").iterdir()
    ) == (sorted(f"{workflow}.md" for workflow in WORKFLOWS))
    assert [f for f in doctor.json()["findings"] if f["check"].startswith("assets")] == []
    assert snapshot_tree(claude_repo / ".agents") == shared
    assert snapshot_tree(claude_repo / "openspec") == openspec

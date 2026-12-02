"""Temporary repositories and helpers that populate them."""

import subprocess
from pathlib import Path

import pytest

from sinsekvo.installer.initialize import initialize
from sinsekvo.openspec.workflows import REQUIRED_SKILLS
from tests.fixtures.fake import FakeOpenSpec

OPENSPEC_CONFIG = "schema: spec-driven\n"

PROPOSAL = """# Proposal

## Why

A demonstration change that exists only to exercise inspection of OpenSpec state.

## What Changes

- Add the demonstration behavior

## Capabilities

### New Capabilities
- `demo`: demonstration behavior

## Impact

None.
"""

SPEC_DELTA = """## Purpose

Demonstrates a capability so that inspection has a delta specification to read.

## ADDED Requirements

### Requirement: Demonstration behavior
The system SHALL perform the demonstration behavior.

#### Scenario: Behavior is available
- **WHEN** the behavior is invoked
- **THEN** it completes
"""


def snapshot_tree(directory: Path) -> dict[str, bytes | str]:
    """Map every entry under ``directory`` to its bytes, link target or a marker."""
    snapshot: dict[str, bytes | str] = {}
    if not directory.exists():
        return snapshot
    for path in sorted(directory.rglob("*")):
        key = path.relative_to(directory).as_posix()
        if path.is_symlink():
            snapshot[key] = f"<link:{path.readlink()}>"
        elif path.is_dir():
            snapshot[key] = "<dir>"
        else:
            snapshot[key] = path.read_bytes()
    return snapshot


def add_change(
    repo: Path,
    change_id: str,
    *,
    tasks_done: int = 1,
    tasks_total: int = 2,
    with_specs: bool = True,
) -> Path:
    """Create or fill an active OpenSpec change with a proposal, a delta spec and tasks.

    A directory scaffolded by the real ``openspec new change`` keeps its metadata.
    """
    change = repo / "openspec" / "changes" / change_id
    change.mkdir(parents=True, exist_ok=True)
    metadata = change / ".openspec.yaml"
    if not metadata.exists():
        metadata.write_text("schema: spec-driven\n", encoding="utf-8")
    (change / "proposal.md").write_text(PROPOSAL, encoding="utf-8")
    if with_specs:
        spec = change / "specs" / "demo" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text(SPEC_DELTA, encoding="utf-8")
    lines = ["## 1. Demo", ""]
    for index in range(tasks_total):
        mark = "x" if index < tasks_done else " "
        lines.append(f"- [{mark}] 1.{index + 1} Task {index + 1}")
    (change / "tasks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return change


def add_archive(repo: Path, directory_name: str) -> Path:
    """Create an archived change directory with the given full name."""
    archive = repo / "openspec" / "changes" / "archive" / directory_name
    archive.mkdir(parents=True)
    (archive / "proposal.md").write_text(PROPOSAL, encoding="utf-8")
    return archive


def add_skill(skills_dir: Path, name: str, *, declared_name: str | None = None) -> Path:
    """Create ``<skills_dir>/<name>/SKILL.md`` with front matter."""
    skill = skills_dir / name / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(
        f"---\nname: {declared_name or name}\ndescription: test skill\n---\n\nBody.\n",
        encoding="utf-8",
    )
    return skill


@pytest.fixture
def home_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home directory that replaces the real one for the test."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """An empty Git repository."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    return repo


@pytest.fixture
def openspec_repo(git_repo: Path) -> Path:
    """A Git repository with a minimal initialized OpenSpec root."""
    openspec = git_repo / "openspec"
    (openspec / "specs").mkdir(parents=True)
    (openspec / "changes" / "archive").mkdir(parents=True)
    (openspec / "config.yaml").write_text(OPENSPEC_CONFIG, encoding="utf-8")
    return git_repo


def install_required_skills(skills_dir: Path) -> None:
    """Install every required OpenSpec workflow skill into ``skills_dir``."""
    for name in REQUIRED_SKILLS:
        add_skill(skills_dir, name)


@pytest.fixture
def initialized_repo(openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec) -> Path:
    """An OpenSpec repository prepared by the real initialization code.

    The fake OpenSpec is on the search path and the required workflow skills
    are installed in the redirected home directory, so the repository is healthy.
    """
    install_required_skills(home_dir / ".claude" / "skills")
    initialize(openspec_repo, home_dir)
    return openspec_repo

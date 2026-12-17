"""Discovery of the OpenSpec workflow skills."""

from pathlib import Path

import pytest

from sinsekvo.openspec.workflows import (
    OPTIONAL_SKILLS,
    REQUIRED_SKILLS,
    discover_workflows,
    search_locations,
)
from tests.fixtures.repos import add_skill


def _install(directory: Path, names: tuple[str, ...] = REQUIRED_SKILLS) -> None:
    for name in names:
        add_skill(directory, name)


def test_required_and_optional_skill_names() -> None:
    assert REQUIRED_SKILLS == (
        "openspec-explore",
        "openspec-propose",
        "openspec-apply-change",
        "openspec-archive-change",
    )
    assert OPTIONAL_SKILLS == ("openspec-sync-specs", "openspec-update-change")


def test_search_order_is_project_scope_then_user_scope(tmp_path: Path, home_dir: Path) -> None:
    locations = search_locations("claude-code", tmp_path, home_dir)

    assert [(location.scope, location.directory) for location in locations] == [
        ("project", tmp_path / ".claude" / "skills"),
        ("project", tmp_path / ".agents" / "skills"),
        ("user", home_dir / ".claude" / "skills"),
        ("user", home_dir / ".agents" / "skills"),
    ]


def test_codex_searches_the_shared_agent_directories(tmp_path: Path, home_dir: Path) -> None:
    locations = search_locations("codex", tmp_path, home_dir)

    assert [(location.scope, location.directory) for location in locations] == [
        ("project", tmp_path / ".agents" / "skills"),
        ("user", home_dir / ".agents" / "skills"),
    ]


@pytest.mark.parametrize("directory", [".claude/skills", ".agents/skills"])
def test_skills_in_user_scope_only(tmp_path: Path, home_dir: Path, directory: str) -> None:
    _install(home_dir / directory)

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    required = [skill for skill in discovery.skills if skill.required]
    assert [skill.name for skill in required] == list(REQUIRED_SKILLS)
    assert all(skill.found and skill.scope == "user" for skill in required)
    assert [skill.path for skill in required] == [
        home_dir / directory / name / "SKILL.md" for name in REQUIRED_SKILLS
    ]
    assert discovery.missing_required == ()


@pytest.mark.parametrize("directory", [".claude/skills", ".agents/skills"])
def test_skills_in_project_scope(tmp_path: Path, home_dir: Path, directory: str) -> None:
    _install(tmp_path / directory)

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    required = [skill for skill in discovery.skills if skill.required]
    assert all(skill.found and skill.scope == "project" for skill in required)
    assert required[0].path == tmp_path / directory / "openspec-explore" / "SKILL.md"


def test_project_scope_takes_precedence_over_user_scope(tmp_path: Path, home_dir: Path) -> None:
    _install(home_dir / ".claude" / "skills")
    _install(tmp_path / ".agents" / "skills", ("openspec-explore",))

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    scopes = {skill.name: skill.scope for skill in discovery.skills if skill.required}
    assert scopes == {
        "openspec-explore": "project",
        "openspec-propose": "user",
        "openspec-apply-change": "user",
        "openspec-archive-change": "user",
    }


def test_missing_required_skill_is_reported_with_the_searched_locations(
    tmp_path: Path, home_dir: Path
) -> None:
    _install(home_dir / ".claude" / "skills", REQUIRED_SKILLS[:3])

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    assert discovery.missing_required == ("openspec-archive-change",)
    archive = next(s for s in discovery.skills if s.name == "openspec-archive-change")
    assert (archive.found, archive.scope, archive.path) == (False, None, None)
    assert discovery.searched == (
        tmp_path / ".claude" / "skills",
        tmp_path / ".agents" / "skills",
        home_dir / ".claude" / "skills",
        home_dir / ".agents" / "skills",
    )


def test_nothing_installed(tmp_path: Path, home_dir: Path) -> None:
    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    assert discovery.missing_required == REQUIRED_SKILLS


def test_front_matter_name_must_match_the_directory(tmp_path: Path, home_dir: Path) -> None:
    skills = home_dir / ".claude" / "skills"
    _install(skills, REQUIRED_SKILLS[1:])
    add_skill(skills, "openspec-explore", declared_name="something-else")

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    assert discovery.missing_required == ("openspec-explore",)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "no front matter\n",
        "---\nname: openspec-explore\n",
        "---\n: [broken\n---\n",
        "---\n- a\n---\n",
    ],
)
def test_malformed_skill_file_does_not_count(tmp_path: Path, home_dir: Path, content: str) -> None:
    skills = home_dir / ".claude" / "skills"
    _install(skills, REQUIRED_SKILLS[1:])
    (skills / "openspec-explore").mkdir(parents=True)
    (skills / "openspec-explore" / "SKILL.md").write_text(content, encoding="utf-8")

    assert discover_workflows("claude-code", tmp_path, home_dir).missing_required == (
        "openspec-explore",
    )


def test_skill_directory_without_a_skill_file_does_not_count(
    tmp_path: Path, home_dir: Path
) -> None:
    skills = home_dir / ".claude" / "skills"
    _install(skills, REQUIRED_SKILLS[1:])
    (skills / "openspec-explore").mkdir(parents=True)

    assert discover_workflows("claude-code", tmp_path, home_dir).missing_required == (
        "openspec-explore",
    )


def test_optional_sync_skill_is_reported_but_never_required(tmp_path: Path, home_dir: Path) -> None:
    _install(home_dir / ".claude" / "skills")

    without = discover_workflows("claude-code", tmp_path, home_dir)
    add_skill(home_dir / ".claude" / "skills", "openspec-sync-specs")
    with_sync = discover_workflows("claude-code", tmp_path, home_dir)

    sync_without = next(s for s in without.skills if s.name == "openspec-sync-specs")
    sync_with = next(s for s in with_sync.skills if s.name == "openspec-sync-specs")
    assert (sync_without.required, sync_without.found) == (False, False)
    assert (sync_with.required, sync_with.found) == (False, True)
    assert without.missing_required == ()


def test_no_verify_skill_is_looked_for(tmp_path: Path, home_dir: Path) -> None:
    _install(home_dir / ".claude" / "skills")

    discovery = discover_workflows("claude-code", tmp_path, home_dir)

    assert not any("verify" in skill.name for skill in discovery.skills)
    assert discovery.missing_required == ()


def test_optional_update_skill_is_reported_where_it_was_found(
    tmp_path: Path, home_dir: Path
) -> None:
    _install(home_dir / ".claude" / "skills")

    without = discover_workflows("claude-code", tmp_path, home_dir)
    add_skill(home_dir / ".claude" / "skills", "openspec-update-change")
    found = discover_workflows("claude-code", tmp_path, home_dir)

    absent = next(s for s in without.skills if s.name == "openspec-update-change")
    present = next(s for s in found.skills if s.name == "openspec-update-change")
    assert (absent.required, absent.found, absent.scope) == (False, False, None)
    assert (present.required, present.found, present.scope) == (False, True, "user")
    assert present.path == home_dir / ".claude/skills/openspec-update-change/SKILL.md"
    assert without.missing_required == ()

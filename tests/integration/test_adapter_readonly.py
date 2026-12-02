"""Inspection of OpenSpec never changes upstream state."""

from pathlib import Path

from sinsekvo.config import default_config
from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.openspec.inspect import active_changes, base_capabilities, find_archives
from sinsekvo.openspec.workflows import REQUIRED_SKILLS, discover_workflows
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_archive, add_change, add_skill, snapshot_tree


def test_every_inspection_operation_leaves_upstream_untouched(
    openspec_repo: Path, home_dir: Path, fake_openspec: FakeOpenSpec
) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    add_archive(openspec_repo, "2026-11-30-sv-demo-000-setup")
    spec = openspec_repo / "openspec" / "specs" / "demo" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text("# Demo Specification\n", encoding="utf-8")
    for name in REQUIRED_SKILLS:
        add_skill(home_dir / ".claude" / "skills", name)
        add_skill(openspec_repo / ".agents" / "skills", name)
    before = {
        "repository": snapshot_tree(openspec_repo),
        "home": snapshot_tree(home_dir),
    }
    adapter = OpenSpecAdapter.from_config(openspec_repo, default_config().config)

    adapter.resolve_executable()
    adapter.detect_version()
    adapter.require_supported_version()
    active = adapter.list_changes()
    adapter.require_local_root(active)
    adapter.require_schema()
    adapter.change_status("sv-demo-001-model")
    adapter.apply_progress("sv-demo-001-model")
    adapter.validate_change("sv-demo-001-model")
    active_changes(adapter.openspec_dir)
    find_archives(adapter.openspec_dir, "sv-demo-000-setup")
    base_capabilities(adapter.openspec_dir)
    discover_workflows("claude-code", openspec_repo, home_dir)

    assert {
        "repository": snapshot_tree(openspec_repo),
        "home": snapshot_tree(home_dir),
    } == before
    assert fake_openspec.invocations() != []
    assert fake_openspec.only_read_commands_were_used()

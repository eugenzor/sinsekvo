"""Legacy findings of ``update``: the verify override and plans in old formats."""

from pathlib import Path

import pytest
import yaml

from sinsekvo.config import load_config
from tests.fixtures.cli import CliResult, invoke_cli
from tests.fixtures.plans import chained_items, render_plan, write_plan
from tests.fixtures.snapshots import tree_snapshot

CONFIG = "sinsekvo/config.yaml"
VERIFY_DEFINITION = ".claude/agents/sinsekvo-verify.md"
LEGACY = (
    "schema_version: 1\n"
    "openspec:\n"
    "  models:\n"
    "    apply: {model: sonnet, effort: low}\n"
    "    verify: {model: opus, effort: max}\n"
    "verification:\n"
    "  item_checks: [[pytest, -q]]\n"
)


def _update(repo: Path, *options: str) -> CliResult:
    return invoke_cli("update", "--json", *options, cwd=repo)


def _config(repo: Path, text: str) -> None:
    (repo / CONFIG).write_text(text, encoding="utf-8")


def test_without_acknowledgement(initialized_repo: Path) -> None:
    _config(initialized_repo, LEGACY)
    before = tree_snapshot(initialized_repo)

    result = _update(initialized_repo)

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "config.legacy_verify"
    assert "--migrate-legacy-verify" in result.stderr
    assert tree_snapshot(initialized_repo) == before


def test_check_form_reports_the_override(initialized_repo: Path) -> None:
    _config(initialized_repo, LEGACY)
    before = tree_snapshot(initialized_repo)

    result = _update(initialized_repo, "--check")

    assert result.returncode == 3
    assert "openspec.models.verify" in result.json()["error"]["message"]
    assert tree_snapshot(initialized_repo) == before


def test_check_cannot_migrate(initialized_repo: Path) -> None:
    _config(initialized_repo, LEGACY)
    before = tree_snapshot(initialized_repo)

    result = _update(initialized_repo, "--check", "--migrate-legacy-verify")

    assert result.returncode == 2
    assert tree_snapshot(initialized_repo) == before


def test_acknowledged_migration(initialized_repo: Path) -> None:
    _config(initialized_repo, LEGACY)

    result = _update(initialized_repo, "--migrate-legacy-verify")

    assert result.returncode == 0, result.stderr
    report = result.json()
    assert report["migrated"] == {
        "from": "openspec.models.verify",
        "to": "verification",
        "values": {"model": "opus", "effort": "max"},
    }
    data = yaml.safe_load((initialized_repo / CONFIG).read_text(encoding="utf-8"))
    assert "verify" not in data["openspec"]["models"]
    assert data["openspec"]["models"]["apply"] == {"model": "sonnet", "effort": "low"}
    assert data["verification"] == {
        "item_checks": [["pytest", "-q"]],
        "model": "opus",
        "effort": "max",
    }
    loaded = load_config(initialized_repo / CONFIG, root=initialized_repo)
    assert loaded.legacy_findings == ()
    assert (loaded.config.verification.model, loaded.config.verification.effort) == (
        "opus",
        "max",
    )
    definition = (initialized_repo / VERIFY_DEFINITION).read_text(encoding="utf-8")
    assert "model: opus\neffort: max\n" in definition
    assert invoke_cli("update", "--check", cwd=initialized_repo).returncode == 0


def test_partial_entry(initialized_repo: Path) -> None:
    _config(
        initialized_repo,
        "schema_version: 1\nopenspec:\n  models:\n    verify: {effort: low}\n"
        "verification:\n  model: sonnet\n",
    )

    result = _update(initialized_repo, "--migrate-legacy-verify")

    assert result.returncode == 0, result.stderr
    data = yaml.safe_load((initialized_repo / CONFIG).read_text(encoding="utf-8"))
    assert data["verification"] == {"model": "sonnet", "effort": "low"}


def test_equal_explicit_value_is_not_a_conflict(initialized_repo: Path) -> None:
    _config(
        initialized_repo,
        "schema_version: 1\nopenspec:\n  models:\n    verify: {model: opus, effort: max}\n"
        "verification:\n  model: opus\n",
    )

    assert _update(initialized_repo, "--migrate-legacy-verify").returncode == 0


def test_conflicting_explicit_value(initialized_repo: Path) -> None:
    text = (
        "schema_version: 1\nopenspec:\n  models:\n    verify: {model: opus, effort: max}\n"
        "verification:\n  model: sonnet\n"
    )
    _config(initialized_repo, text)
    before = tree_snapshot(initialized_repo / ".claude")

    result = _update(initialized_repo, "--migrate-legacy-verify")

    assert result.returncode == 3
    error = result.json()["error"]
    assert error["code"] == "config.legacy_verify_conflict"
    assert "'opus'" in error["message"]
    assert "'sonnet'" in error["message"]
    assert (initialized_repo / CONFIG).read_text(encoding="utf-8") == text
    assert tree_snapshot(initialized_repo / ".claude") == before


def test_option_without_a_legacy_entry_changes_nothing(initialized_repo: Path) -> None:
    before = tree_snapshot(initialized_repo)

    result = _update(initialized_repo, "--migrate-legacy-verify")

    assert result.returncode == 0
    assert result.json()["migrated"] is None
    assert {k: v[0] for k, v in tree_snapshot(initialized_repo).items()} == {
        k: v[0] for k, v in before.items()
    }


@pytest.mark.parametrize(
    ("setup", "expected"),
    [("json", "json-plan"), ("markdown", "markdown-without-checkboxes")],
)
def test_legacy_plans_are_reported_and_never_rewritten(
    initialized_repo: Path, setup: str, expected: str
) -> None:
    directory = initialized_repo / "sinsekvo" / "plans" / "old"
    directory.mkdir()
    if setup == "json":
        (directory / "plan.json").write_text('{"items": []}\n', encoding="utf-8")
    else:
        text = render_plan("old", chained_items(2, "old")).decode("utf-8")
        legacy = "\n".join(
            line for line in text.splitlines() if not line.startswith("- [ ] Complete")
        )
        (directory / "plan.md").write_text(legacy + "\n", encoding="utf-8")
    write_plan(initialized_repo, "current", render_plan("current", chained_items(1, "current")))
    before = tree_snapshot(initialized_repo / "sinsekvo" / "plans")

    result = _update(initialized_repo)

    assert result.returncode == 0
    assert result.json()["legacyPlans"] == [{"planId": "old", "format": expected}]
    assert "warning: plan `old` uses the legacy format" in result.stderr
    assert tree_snapshot(initialized_repo / "sinsekvo" / "plans") == before

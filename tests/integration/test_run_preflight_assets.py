"""``run start`` refuses an installation that is not synchronized, through the command line."""

import shutil
from pathlib import Path

import pytest

from tests.fixtures.agent import configure_checks, prepare
from tests.fixtures.cli import run_cli
from tests.fixtures.config_edit import set_config
from tests.fixtures.engine import (
    approve,
    commit_all,
    lock_path,
    start,
    state_of,
    write_demo_plan,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.host import write_settings
from tests.fixtures.plans import chained_items
from tests.fixtures.snapshots import tree_snapshot

APPLY_DEFINITION = ".claude/agents/sinsekvo-openspec-apply.md"
VERIFY_SKILL = ".claude/skills/sinsekvo-verify"


@pytest.fixture
def approved_repo(initialized_repo: Path) -> Path:
    configure_checks(initialized_repo)
    write_demo_plan(initialized_repo)
    commit_all(initialized_repo)
    approve(initialized_repo)
    return initialized_repo


def _runtime(repo: Path) -> dict[str, tuple[bytes | str, int]]:
    return tree_snapshot(repo / "sinsekvo" / ".runtime")


def _refused(repo: Path, *flags: str) -> str:
    before = _runtime(repo)
    result = start(repo, "demo", *flags)
    assert result.returncode == 4, result.stdout + result.stderr
    assert result.json()["error"]["code"] == "preflight.failed"
    assert not lock_path(repo).exists()
    assert {k: v[0] for k, v in _runtime(repo).items()} == {k: v[0] for k, v in before.items()}
    return result.stderr


def test_stale_definitions_block_a_start_until_update(approved_repo: Path) -> None:
    set_config(approved_repo, ("openspec", "models", "apply", "model"), "sonnet", sync=False)
    commit_all(approved_repo)

    stderr = _refused(approved_repo)

    assert "[assets.definitions]" in stderr
    assert APPLY_DEFINITION in stderr
    assert "sinsekvo update" in stderr
    assert run_cli("update", cwd=approved_repo).returncode == 0
    commit_all(approved_repo)
    started = start(approved_repo)
    assert started.returncode == 0, started.stderr
    assert state_of(approved_repo)["run"]["routing"]["apply"]["model"] == "sonnet"


def test_stale_definitions_block_a_continuation(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2), in_process=False)
    assert agent.pause().returncode == 0
    set_config(initialized_repo, ("verification", "effort"), "max", sync=False)

    stderr = _refused(initialized_repo)

    assert ".claude/agents/sinsekvo-verify.md" in stderr
    assert run_cli("update", cwd=initialized_repo).returncode == 0
    refused = agent.start()
    assert refused.returncode == 3
    assert refused.json()["error"]["code"] == "provenance.changed"
    digest = refused.json()["error"]["remediation"].split("--acknowledge-provenance ")[1]
    continued = agent.start("--acknowledge-provenance", digest.split("`")[0])
    assert continued.returncode == 0, continued.stderr
    assert state_of(initialized_repo)["run"]["routing"]["verify"]["effort"] == "max"


def test_missing_definition(approved_repo: Path) -> None:
    (approved_repo / APPLY_DEFINITION).unlink()

    stderr = _refused(approved_repo)

    assert f"{APPLY_DEFINITION} is missing" in stderr


def test_conflicting_override(approved_repo: Path) -> None:
    before = _runtime(approved_repo)

    result = run_cli(
        "run",
        "start",
        "demo",
        "--json",
        cwd=approved_repo,
        env={"CLAUDE_CODE_EFFORT_LEVEL": "low"},
    )

    assert result.returncode == 4
    assert "[host.overrides]" in result.stderr
    assert "CLAUDE_CODE_EFFORT_LEVEL=low" in result.stderr
    assert not lock_path(approved_repo).exists()
    assert {k: v[0] for k, v in _runtime(approved_repo).items()} == {
        k: v[0] for k, v in before.items()
    }
    assert state_of(approved_repo)["runs"] == []


def test_completed_plan_is_still_reported(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1), in_process=False)
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    (initialized_repo / APPLY_DEFINITION).unlink()

    result = start(initialized_repo)

    assert result.returncode == 0, result.stderr
    assert result.json()["status"] == "completed"


def test_unsupported_effort_blocks_a_start(approved_repo: Path) -> None:
    set_config(
        approved_repo,
        ("openspec", "models", "apply"),
        {"model": "claude-opus-4-6", "effort": "xhigh"},
    )
    commit_all(approved_repo)

    stderr = _refused(approved_repo)

    assert "[routing.capabilities]" in stderr
    assert "claude-opus-4-6" in stderr


def test_codex_adapter_without_mappings_blocks_a_start(approved_repo: Path) -> None:
    init = run_cli("init", "--tools", "claude,codex", cwd=approved_repo)
    assert init.returncode == 0, init.stderr
    commit_all(approved_repo)

    stderr = _refused(approved_repo)

    assert "[routing.codex] missing Codex model mappings" in stderr


# Unavailable workflow, model or mapping (AC-13, AC-24, AC-28)


def test_deleted_verify_skill_blocks_doctor_and_start(approved_repo: Path) -> None:
    """AC-13: a bundled Sinsekvo skill is missing."""
    shutil.rmtree(approved_repo / VERIFY_SKILL)

    doctor = run_cli("doctor", cwd=approved_repo)

    assert doctor.returncode == 4, doctor.stdout + doctor.stderr
    assert f"{VERIFY_SKILL}/SKILL.md" in doctor.stdout + doctor.stderr
    stderr = _refused(approved_repo)
    assert f"{VERIFY_SKILL}/SKILL.md" in stderr
    assert state_of(approved_repo)["runs"] == []


def test_restricted_model_list_blocks_a_start(approved_repo: Path, home_dir: Path) -> None:
    """AC-24: the host's settings exclude a routed model; nothing falls back silently."""
    write_settings(home_dir / ".claude" / "settings.json", {"availableModels": ["haiku"]})

    stderr = _refused(approved_repo)

    assert "[host.overrides]" in stderr
    assert "availableModels=haiku" in stderr
    assert "the configured models fable, opus, sonnet are not permitted" in stderr
    assert "(stages: explore, propose, apply, verify, archive)" in stderr
    assert state_of(approved_repo)["runs"] == []


def test_codex_provider_without_mappings_blocks_a_start(approved_repo: Path) -> None:
    """AC-28: Codex is the provider and ``codex.models`` maps no stage."""
    set_config(approved_repo, ("agent", "provider"), "codex", sync=False)
    commit_all(approved_repo)
    missing = "missing Codex model mappings for stages: explore, propose, apply, verify, archive"

    doctor = run_cli("doctor", cwd=approved_repo)
    stderr = _refused(approved_repo)

    assert doctor.returncode == 4
    assert missing in doctor.stdout
    assert f"[routing.stages] {missing}" in stderr
    assert state_of(approved_repo)["runs"] == []
    # The views still show the plan; the routing problem is the environment's.
    status = run_cli("status", "demo", "--json", cwd=approved_repo)
    assert (status.returncode, status.json()["status"]) == (0, "approved"), status.stderr
    reconciled = run_cli("run", "reconcile", "demo", "--json", cwd=approved_repo)
    assert reconciled.returncode == 0, reconciled.stderr
    (entry,) = run_cli("list", "--json", cwd=approved_repo).json()["plans"]
    assert (entry["status"], entry["completedItems"], entry["totalItems"]) == ("approved", 0, 3)

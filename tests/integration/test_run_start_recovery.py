"""``run start`` reconciles before it selects work: terminal plans, locks, repairs, provenance."""

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.bundles import (
    RELEASE_V1,
    upgrade_to_v2,
    use_bundle,
    write_bundle,
    write_release,
)
from tests.fixtures.cli import run_cli
from tests.fixtures.config_edit import set_config, synchronize
from tests.fixtures.crash import CHECKBOX_WRITE, KILLED
from tests.fixtures.engine import events_of, lock_path, state_of
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plans import chained_items
from tests.fixtures.processes import dead_pid, living_process
from tests.fixtures.reconciling import archive_dirs, complete_through, plan_file, set_checkbox
from tests.fixtures.runtime import runtime_snapshot

CHANGE_1 = "sv-demo-001-step"


def _runtime(repo: Path) -> Path:
    return repo / "sinsekvo" / ".runtime" / "demo"


def _metadata(repo: Path) -> dict[str, object]:
    document = json.loads((plan_file(repo).parent / "metadata.json").read_text())
    assert isinstance(document, dict)
    return document


def _completed(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake, chained_items(1))
    assert agent.drive().next["disposition"] == "completed"
    assert agent.release().returncode == 0
    return agent


def _rewrite_lock(repo: Path, **members: object) -> dict[str, object]:
    document: dict[str, Any] = json.loads(lock_path(repo).read_text())
    for key, value in members.items():
        if key == "owner_pid":
            document["owner"]["pid"] = value
        else:
            document[key] = value
    lock_path(repo).write_text(json.dumps(document, indent=2) + "\n")
    return document


# Terminal plans


def test_completed_plan_answers_before_preflight(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    _completed(initialized_repo, fake_openspec)
    before = runtime_snapshot(initialized_repo)
    path = os.environ["PATH"].replace(str(fake_openspec.bin_dir), "")
    calls = len(fake_openspec.invocations())

    result = run_cli("run", "start", "demo", "--json", cwd=initialized_repo, env={"PATH": path})

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["status"], document["runId"]) == ("completed", None)
    assert document["completedAt"] == state_of(initialized_repo)["completedAt"]
    assert runtime_snapshot(initialized_repo) == before
    assert len(fake_openspec.invocations()) == calls


def test_repeated_start_of_a_completed_plan(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed(initialized_repo, fake_openspec)
    state = state_of(initialized_repo)
    metadata = _metadata(initialized_repo)

    first = agent.start()
    second = agent.start()

    assert (first.returncode, second.returncode) == (0, 0)
    assert first.json() == second.json()
    after = state_of(initialized_repo)
    assert (after["completedAt"], after["updatedAt"]) == (state["completedAt"], state["updatedAt"])
    assert _metadata(initialized_repo) == metadata
    assert len(fake_openspec.invocations_by("agent")) == 2


def test_completed_plan_with_a_removed_checkmark(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _completed(initialized_repo, fake_openspec)
    set_checkbox(initialized_repo, "001", checked=False)
    state_before = (_runtime(initialized_repo) / "state.json").read_bytes()

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["status"] == "completed"
    assert b"- [x] Complete" in plan_file(initialized_repo).read_bytes()
    assert (_runtime(initialized_repo) / "state.json").read_bytes() == state_before
    assert not lock_path(initialized_repo).exists()


def test_all_items_completed_final_pending(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(2))
    agent.advance_to(None, "verify")
    assert agent.pause().returncode == 0
    attempts = {
        item_id: len(item["attempts"])
        for item_id, item in state_of(initialized_repo)["items"].items()
    }

    assert agent.start().returncode == 0
    offered = agent.next()

    assert (offered["target"], offered["stage"]) == ("final", "verify")
    assert {
        item_id: len(item["attempts"])
        for item_id, item in state_of(initialized_repo)["items"].items()
    } == attempts


# Owner process


def test_owner_process_is_recorded(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    with living_process() as pid:
        result = run_cli(
            "run", "start", "demo", "--json", "--owner-pid", str(pid), cwd=initialized_repo
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(lock_path(initialized_repo).read_text())["owner"]["pid"] == pid


def test_owner_process_must_exist(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec, start=False)
    before = runtime_snapshot(initialized_repo)

    result = run_cli(
        "run", "start", "demo", "--json", "--owner-pid", str(dead_pid()), cwd=initialized_repo
    )

    assert (result.returncode, result.json()["error"]["code"]) == (2, "owner.pid_not_found")
    assert runtime_snapshot(initialized_repo) == before


# Abandoned and ambiguous locks


def test_apply_after_the_session_died(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    former = agent.run_id
    old_lock = json.loads(lock_path(initialized_repo).read_text())
    agent.end_session()
    successor = agent.new_session()

    result = successor.start()

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert document["lockTakenOver"] == {
        "lockId": old_lock["lockId"],
        "kind": "run",
        "planId": "demo",
        "runId": former,
    }
    assert document["interruptedRun"] == former
    assert json.loads(lock_path(initialized_repo).read_text())["runId"] == document["runId"]
    assert state_of(initialized_repo)["runs"][0]["endReason"] == "interrupted"


def test_live_owner_is_never_taken_over(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    _rewrite_lock(
        initialized_repo, acquiredAt="2026-11-28T10:00:00Z", heartbeatAt="2026-11-28T10:00:00Z"
    )
    before = runtime_snapshot(initialized_repo)
    successor = agent.new_session()

    started = successor.start()
    recovered = successor.cli("run", "recover", "demo", "--json")

    assert (started.returncode, started.json()["error"]["code"]) == (5, "lock.held")
    assert (recovered.returncode, recovered.json()["error"]["code"]) == (5, "lock.held")
    assert runtime_snapshot(initialized_repo) == before


def test_ambiguous_owner_needs_an_explicit_takeover(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    former = agent.run_id
    lock = _rewrite_lock(initialized_repo, owner_pid=None)
    before = runtime_snapshot(initialized_repo)
    successor = agent.new_session()

    refused = successor.start()
    wrong = successor.start("--take-over-lock", "another-lock")

    assert (refused.returncode, refused.json()["error"]["code"]) == (
        5,
        "lock.ownership_ambiguous",
    )
    assert str(lock["lockId"]) in refused.json()["error"]["message"]
    assert "--take-over-lock" in refused.json()["error"]["remediation"]
    assert wrong.returncode == 5
    assert runtime_snapshot(initialized_repo) == before

    confirmed = successor.start("--take-over-lock", str(lock["lockId"]))

    assert confirmed.returncode == 0, confirmed.stderr
    assert confirmed.json()["interruptedRun"] == former
    assert confirmed.json()["lockTakenOver"]["lockId"] == lock["lockId"]


def test_takeover_of_a_live_lock_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    lock_id = json.loads(lock_path(initialized_repo).read_text())["lockId"]

    result = agent.new_session().start("--take-over-lock", lock_id)

    assert (result.returncode, result.json()["error"]["code"]) == (5, "lock.held")


# Reconciliation before work is selected


def test_missing_checkmark_repaired_at_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "archive")
    agent.crash_on("transition", CHECKBOX_WRITE, "before")
    step = agent.step()
    assert step.closed is not None and step.closed.returncode == KILLED
    agent.end_session()
    successor = agent.new_session()

    result = successor.start()

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert document["resumed"] is True
    assert document["interruptedRun"] == agent.run_id
    assert [repair["code"] for repair in document["repairs"]] == [
        "run.interrupted",
        "plan.checkbox_missing",
    ]
    assert plan_file(initialized_repo).read_bytes().count(b"- [x] Complete") == 1
    assert successor.next()["itemId"] == "002"


def test_blocking_finding_at_start(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    set_checkbox(initialized_repo, "002", checked=True)
    revision = state_of(initialized_repo)["stateRevision"]

    result = agent.start()

    assert (result.returncode, result.json()["error"]["code"]) == (
        3,
        "plan.checkbox_without_completion",
    )
    assert "blocked: [plan.checkbox_without_completion]" in result.stderr
    assert state_of(initialized_repo)["stateRevision"] == revision
    assert not lock_path(initialized_repo).exists()


def test_contradicted_completion_at_start(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    shutil.rmtree(archive_dirs(initialized_repo, CHANGE_1)[0])

    result = agent.start()

    assert (result.returncode, result.json()["error"]["code"]) == (
        3,
        "item.completion_contradicted",
    )
    assert state_of(initialized_repo)["items"]["001"]["status"] == "completed"
    assert not lock_path(initialized_repo).exists()


def test_consistent_plan_writes_one_transition(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    count = len(events_of(initialized_repo))

    assert agent.start().returncode == 0

    assert [event["type"] for event in events_of(initialized_repo)[count:]] == ["run.started"]


# Interrupted run continued


def test_interrupted_mid_apply(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.open("002", "apply")
    agent.end_session()
    successor = agent.new_session()

    assert successor.start().returncode == 0
    offered = successor.next()

    assert (offered["itemId"], offered["stage"], offered["attempt"], offered["attemptOpen"]) == (
        "002",
        "apply",
        1,
        True,
    )
    assert state_of(initialized_repo)["items"]["001"]["status"] == "completed"


# Provenance


def test_model_changed_between_runs(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    set_config(initialized_repo, ("openspec", "models", "apply", "model"), "sonnet")
    revision = state_of(initialized_repo)["stateRevision"]

    refused = agent.start()

    assert (refused.returncode, refused.json()["error"]["code"]) == (3, "provenance.changed")
    message = refused.json()["error"]["message"]
    assert "apply: sinsekvo-openspec-apply (opus, medium) -> sinsekvo-openspec-apply " in message
    assert "(sonnet, medium)" in message
    assert state_of(initialized_repo)["stateRevision"] == revision
    assert not lock_path(initialized_repo).exists()


def _acknowledged_start(agent: SimulatedAgent) -> dict[str, object]:
    refused = agent.start()
    assert refused.returncode == 3
    digest = refused.json()["error"]["remediation"].split("--acknowledge-provenance ")[1]
    digest = digest.split("`")[0]
    started = agent.start("--acknowledge-provenance", digest)
    assert started.returncode == 0, started.stderr
    document = started.json()
    assert document["provenanceDigest"] == digest
    return document


def test_acknowledged_change(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    earlier = state_of(initialized_repo)
    set_config(initialized_repo, ("openspec", "models", "apply", "model"), "sonnet")

    document = _acknowledged_start(agent)

    state = state_of(initialized_repo)
    assert state["runs"][0] == earlier["runs"][0]
    assert state["items"]["001"]["attempts"] == earlier["items"]["001"]["attempts"]
    assert state["run"]["routing"]["apply"]["model"] == "sonnet"
    assert state["run"]["acknowledgedProvenance"] == document["acknowledgedProvenance"]
    assert document["acknowledgedProvenance"] is not None


def test_acknowledgement_of_another_digest(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0
    set_config(initialized_repo, ("verification", "model"), "opus")

    result = agent.start("--acknowledge-provenance", "sha256:" + "0" * 64)

    assert (result.returncode, result.json()["error"]["code"]) == (3, "provenance.changed")


def test_unchanged_configuration_needs_no_acknowledgement(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    assert agent.pause().returncode == 0

    result = agent.start()

    assert result.returncode == 0, result.stderr
    assert result.json()["acknowledgedProvenance"] is None


def test_open_attempt_under_old_routing(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    agent.open("002", "apply")
    assert agent.pause().returncode == 0
    set_config(initialized_repo, ("openspec", "models", "apply", "model"), "sonnet")

    _acknowledged_start(agent)

    attempt = state_of(initialized_repo)["items"]["002"]["attempts"][-1]
    assert (attempt["number"], attempt["result"], attempt["provenance"]["requestedModel"]) == (
        1,
        "interrupted",
        "opus",
    )
    offered = agent.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"], offered["model"]) == (
        "apply",
        2,
        False,
        "sonnet",
    )


def _manifest_digest(repo: Path) -> str:
    manifest = repo / "sinsekvo" / ".installation.json"
    return "sha256:" + hashlib.sha256(manifest.read_bytes()).hexdigest()


def test_asset_manifest_digest(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    installed = _manifest_digest(initialized_repo)
    assert state_of(initialized_repo)["run"]["assetsDigest"] == installed
    assert agent.pause().returncode == 0
    upgrade_to_v2(tmp_path, monkeypatch)
    synchronize(initialized_repo)

    document = _acknowledged_start(agent)

    assert _manifest_digest(initialized_repo) != installed
    assert state_of(initialized_repo)["run"]["assetsDigest"] == _manifest_digest(initialized_repo)
    assert state_of(initialized_repo)["runs"][0]["assetsDigest"] == installed
    assert document["acknowledgedProvenance"] is not None


def test_skill_versions_recorded(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upgrade_to_v2(tmp_path, monkeypatch)
    synchronize(initialized_repo)

    agent = prepare(initialized_repo, fake_openspec, start=False)
    started = agent.start()

    assert started.returncode == 0, started.stderr
    expected = {"sinsekvo-apply": "2", "sinsekvo-status": "1", "sinsekvo-verify": "1"}
    assert state_of(initialized_repo)["run"]["skillVersions"] == expected
    assert started.json()["skillVersions"] == expected
    started_event = next(e for e in events_of(initialized_repo) if e["type"] == "run.started")
    assert started_event["data"]["skillVersions"] == expected


def test_bundle_without_skills(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_bundle(monkeypatch, write_bundle(tmp_path / "no-skills", package_version="1.0.0"))
    synchronize(initialized_repo)

    prepare(initialized_repo, fake_openspec)

    assert state_of(initialized_repo)["run"]["skillVersions"] == {}


def test_packaged_skills_are_recorded(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    prepare(initialized_repo, fake_openspec)

    assert state_of(initialized_repo)["run"]["skillVersions"] == {
        "sinsekvo-apply": "1",
        "sinsekvo-archive": "1",
        "sinsekvo-explore": "1",
        "sinsekvo-propose": "1",
        "sinsekvo-status": "1",
        "sinsekvo-verify": "1",
    }


def test_skill_version_changed_between_runs(
    initialized_repo: Path,
    fake_openspec: FakeOpenSpec,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_bundle(monkeypatch, write_release(tmp_path / "v1", RELEASE_V1))
    synchronize(initialized_repo)
    agent = prepare(initialized_repo, fake_openspec)
    assert state_of(initialized_repo)["run"]["skillVersions"]["sinsekvo-apply"] == "1"
    assert agent.pause().returncode == 0
    earlier = state_of(initialized_repo)["runs"][0]
    upgrade_to_v2(tmp_path, monkeypatch)
    synchronize(initialized_repo)

    refused = agent.start()

    assert (refused.returncode, refused.json()["error"]["code"]) == (3, "provenance.changed")
    message = refused.json()["error"]["message"]
    assert "skill sinsekvo-apply: 1 -> 2" in message
    assert "skill sinsekvo-resume: 1 -> none" in message
    assert "skill sinsekvo-status: none -> 1" in message
    _acknowledged_start(agent)
    state = state_of(initialized_repo)
    assert state["run"]["skillVersions"]["sinsekvo-apply"] == "2"
    assert state["runs"][0] == earlier
    assert state["runs"][0]["skillVersions"]["sinsekvo-apply"] == "1"


def test_interrupted_attempt_uses_no_budget(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec, chained_items(1))
    agent.open("001", "apply")
    assert agent.pause().returncode == 0
    set_config(initialized_repo, ("openspec", "models", "apply", "model"), "sonnet")
    _acknowledged_start(agent)
    agent.script[("001", "apply", 2)] = "fail"
    failed = agent.step()
    assert failed.closed is not None and failed.closed.returncode == 0

    offered = agent.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"]) == ("apply", 3, False)
    assert agent.pause().returncode == 0
    assert agent.start().returncode == 0
    results = [a["result"] for a in state_of(initialized_repo)["items"]["001"]["attempts"]]
    assert results[-2:] == ["interrupted", "failed"]

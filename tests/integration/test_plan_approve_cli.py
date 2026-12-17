"""The ``sinsekvo plan approve`` command."""

from pathlib import Path

import pytest

from sinsekvo.core.clock import utc_now
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.persistence.lock import acquire, new_run_credentials
from sinsekvo.persistence.state import Attempt, PlanState, Provenance
from tests.fixtures.agent import SimulatedAgent, prepare
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.engine import (
    approve,
    digest_of,
    events_of,
    lock_path,
    state_of,
    write_demo_plan,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import invalid_plan
from tests.fixtures.plans import ItemSpec, chained_items, write_plan
from tests.fixtures.reconciling import complete_through
from tests.fixtures.repos import add_change, snapshot_tree
from tests.fixtures.runtime import DIGEST, edit_state, mark_completed, runtime_snapshot
from tests.fixtures.snapshots import content_snapshot

RUNTIME = "sinsekvo/.runtime/demo"


def _approve(repo: Path, digest: str, *extra: str) -> CliResult:
    return run_cli("plan", "approve", "demo", "--digest", digest, "--json", *extra, cwd=repo)


def test_first_approval_creates_the_runtime_store(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    digest = digest_of(initialized_repo)

    result = _approve(initialized_repo, digest)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert set(document) == {
        "schemaVersion",
        "planId",
        "changed",
        "approval",
        "status",
        "stateRevision",
    }
    assert (document["planId"], document["changed"], document["status"]) == (
        "demo",
        True,
        "approved",
    )
    assert document["stateRevision"] == 1
    approval = document["approval"]
    assert set(approval) == {
        "planRevision",
        "digest",
        "algorithm",
        "digestVersion",
        "approvedAt",
        "note",
        "amendedItems",
    }
    assert (approval["planRevision"], approval["digest"]) == (1, digest)
    assert (approval["note"], approval["amendedItems"]) == (None, [])
    assert (approval["algorithm"], approval["digestVersion"]) == ("sha256", 2)
    runtime = initialized_repo / RUNTIME
    assert sorted(path.name for path in runtime.iterdir()) == [
        "events.jsonl",
        "evidence",
        "intents",
        "state.json",
        "state.mutex",
    ]
    assert list((runtime / "evidence").iterdir()) == []
    assert list((runtime / "intents").iterdir()) == []
    assert (runtime / "state.mutex").read_bytes() == b""
    state = state_of(initialized_repo)
    assert state["approval"] == approval
    assert state["approvals"] == [approval]
    assert state["status"] == "approved"
    assert state["completedAt"] is None
    assert {item: record["status"] for item, record in state["items"].items()} == {
        "001": "pending",
        "002": "pending",
        "003": "pending",
    }
    (event,) = events_of(initialized_repo)
    assert event["type"] == "plan.approved"
    assert event["stateRevision"] == 1
    assert event["transitionId"] == state["lastTransition"]["id"]
    assert not lock_path(initialized_repo).exists()


def test_text_output_and_digest_without_prefix(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    digest = digest_of(initialized_repo)

    result = run_cli(
        "plan", "approve", "demo", "--digest", digest.removeprefix("sha256:"), cwd=initialized_repo
    )

    assert result.returncode == 0
    assert result.stdout == f"Approved plan demo revision 1 ({digest}); status approved\n"


def test_validation_creates_nothing(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    digest_of(initialized_repo)

    assert list((initialized_repo / "sinsekvo" / ".runtime").iterdir()) == []


def test_wrong_digest_exits_with_six_and_creates_nothing(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    before = snapshot_tree(initialized_repo)

    result = _approve(initialized_repo, DIGEST)

    assert result.returncode == 6
    assert result.json()["error"]["code"] == "approval.digest_mismatch"
    assert snapshot_tree(initialized_repo) == before


def test_wrong_digest_after_approval_changes_nothing(initialized_repo: Path) -> None:
    plan = write_demo_plan(initialized_repo)
    approve(initialized_repo)
    plan.write_bytes(plan.read_bytes().replace(b"Implement step 2.", b"Implement step two."))
    before = runtime_snapshot(initialized_repo)

    result = _approve(initialized_repo, DIGEST)

    assert result.returncode == 6
    assert runtime_snapshot(initialized_repo) == before


def test_invalid_plan_exits_with_two(initialized_repo: Path) -> None:
    write_plan(initialized_repo, "demo", invalid_plan("completion-after-paragraph.md"))
    before = snapshot_tree(initialized_repo)

    result = _approve(initialized_repo, DIGEST)

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "plan.invalid"
    assert "error: [plan.content.unexpected]" in result.stderr
    assert snapshot_tree(initialized_repo) == before


@pytest.mark.parametrize(
    "arguments",
    [
        (),
        ("--digest", "abc"),
        ("--digest", "SHA256:" + "a" * 64),
        ("--digest", "sha256:" + "A" * 64),
        ("--digest", "sha512:" + "a" * 64),
        ("--digest", "a" * 63),
    ],
)
def test_malformed_digest_argument(initialized_repo: Path, arguments: tuple[str, ...]) -> None:
    write_demo_plan(initialized_repo)
    before = snapshot_tree(initialized_repo)

    result = run_cli("plan", "approve", "demo", *arguments, cwd=initialized_repo)

    assert result.returncode == 2
    assert snapshot_tree(initialized_repo) == before


def test_second_approval_keeps_the_history(initialized_repo: Path) -> None:
    plan = write_demo_plan(initialized_repo)
    first = approve(initialized_repo)["approval"]
    write_demo_plan(initialized_repo, revision=2, goal="A revised goal.")
    assert plan.is_file()

    second = approve(initialized_repo)["approval"]

    state = state_of(initialized_repo)
    assert state["approval"] == second
    assert state["approvals"] == [first, second]
    assert second["planRevision"] == 2
    assert [event["type"] for event in events_of(initialized_repo)] == ["plan.approved"] * 2
    assert events_of(initialized_repo)[1]["data"]["previousDigest"] == first["digest"]


def test_repeated_approval_changes_nothing(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    before = runtime_snapshot(initialized_repo)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 0
    assert result.json()["changed"] is False
    assert runtime_snapshot(initialized_repo) == before
    assert not lock_path(initialized_repo).exists()


def test_checkbox_change_keeps_the_digest(initialized_repo: Path) -> None:
    plan = write_demo_plan(initialized_repo)
    first = approve(initialized_repo)["approval"]["digest"]
    plan.write_bytes(plan.read_bytes().replace(b"- [ ] Complete", b"- [x] Complete", 1))

    assert digest_of(initialized_repo) == first
    assert _approve(initialized_repo, first).json()["changed"] is False


def test_checkbox_like_line_inside_a_prompt_changes_the_digest(initialized_repo: Path) -> None:
    items = chained_items(2)
    items[1] = ItemSpec("002", "sv-demo-002-step", ("001",), prompt="- [ ] Complete\n")
    plan = write_demo_plan(initialized_repo, items)
    first = approve(initialized_repo)["approval"]["digest"]
    data = plan.read_bytes()
    position = data.rindex(b"- [ ] Complete")
    plan.write_bytes(data[:position] + b"- [x] Complete" + data[position + 14 :])

    assert digest_of(initialized_repo) != first


def test_edited_prompt_of_a_completed_item_is_refused(initialized_repo: Path) -> None:
    plan = write_demo_plan(initialized_repo)
    approve(initialized_repo)
    mark_completed(initialized_repo, "demo", "001")
    plan.write_bytes(plan.read_bytes().replace(b"Implement step 1.", b"Implement step one."))
    before = runtime_snapshot(initialized_repo)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.completed_item_changed"
    assert "`001`" in result.stderr
    assert runtime_snapshot(initialized_repo) == before


@pytest.mark.parametrize("edit", ["title", "criteria", "removed"])
def test_other_edits_of_a_completed_item_are_refused(initialized_repo: Path, edit: str) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    mark_completed(initialized_repo, "demo", "001")
    items = chained_items(3)
    if edit == "title":
        items[0] = ItemSpec("001", "sv-demo-001-step", title="Renamed step")
    elif edit == "criteria":
        items[0] = ItemSpec("001", "sv-demo-001-step", criteria=("Another criterion.",))
    else:
        items = [ItemSpec("002", "sv-demo-002-step"), ItemSpec("003", "sv-demo-003-step", ("002",))]
    write_demo_plan(initialized_repo, items)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.completed_item_changed"


def test_corrective_item_after_completed_items(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo, chained_items(2))
    approve(initialized_repo)
    mark_completed(initialized_repo, "demo", "001")
    mark_completed(initialized_repo, "demo", "002")
    items = [*chained_items(2), ItemSpec("003", "sv-demo-003-fix", ("002",), title="Fix")]
    plan = write_demo_plan(initialized_repo, items, revision=2)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 0, result.stderr
    state = state_of(initialized_repo)
    assert state["items"]["003"]["status"] == "pending"
    assert state["items"]["001"]["status"] == "completed"
    assert plan.read_bytes().count(b"- [ ] Complete") == 3


def _start_attempt(state: PlanState) -> None:
    state.items["002"].attempts.append(
        Attempt(
            stage="propose",
            number=1,
            run_id="run-1",
            approval_digest=DIGEST,
            started_at="2026-12-03T10:00:00Z",
            finished_at=None,
            result="open",
            reason=None,
            evidence=None,
            intent=None,
            provenance=Provenance(
                worker="sinsekvo-openspec-propose",
                requested_model="fable",
                requested_effort="high",
                observed_model=None,
                observed_effort=None,
                config_digest=DIGEST,
            ),
        )
    )


def test_change_id_of_a_started_item_cannot_change(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    edit_state(initialized_repo, "demo", _start_attempt)
    items = chained_items(3)
    items[1] = ItemSpec(
        "002", "sv-demo-002-renamed", ("001",), title="Step 2", prompt="Implement step 2.\n"
    )
    write_demo_plan(initialized_repo, items)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.started_item_changed"


def test_lowered_revision_is_refused(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo, revision=2)
    approve(initialized_repo)
    write_demo_plan(initialized_repo, revision=1, goal="Changed.")

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.revision_regressed"


def test_items_added_and_removed(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    items = [*chained_items(2), ItemSpec("004", "sv-demo-004-new", ("002",))]
    write_demo_plan(initialized_repo, items, revision=2)

    approve(initialized_repo)

    state = state_of(initialized_repo)
    assert list(state["items"]) == ["001", "002", "004"]
    assert state["items"]["004"]["status"] == "pending"
    assert state["items"]["004"]["stage"] == "explore"
    data = events_of(initialized_repo)[-1]["data"]
    assert (data["itemsAdded"], data["itemsRemoved"]) == (["004"], ["003"])


def test_completed_plan_is_final(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)

    def complete(state: PlanState) -> None:
        state.status = "completed"
        state.completed_at = "2026-12-03T10:00:00Z"

    edit_state(initialized_repo, "demo", complete)
    write_demo_plan(initialized_repo, revision=2, goal="Changed.")
    before = runtime_snapshot(initialized_repo)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 3
    assert result.json()["error"]["code"] == "plan.completed"
    assert runtime_snapshot(initialized_repo) == before


@pytest.mark.parametrize("plan_id", ["demo", "other"])
def test_approval_during_a_run_exits_with_five(initialized_repo: Path, plan_id: str) -> None:
    write_demo_plan(initialized_repo)
    credentials = new_run_credentials()
    acquire(
        ProjectLayout(initialized_repo),
        kind="run",
        plan_id=plan_id,
        command="run start",
        at=utc_now(),
        run_id=credentials.run_id,
        token=credentials.token,
    )
    before = snapshot_tree(initialized_repo)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 5
    assert result.json()["error"]["code"] == "lock.held"
    assert snapshot_tree(initialized_repo) == before


def test_lock_is_released_after_a_failure(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)

    assert _approve(initialized_repo, DIGEST).returncode == 6
    assert not lock_path(initialized_repo).exists()


def test_repository_without_runtime_directory(openspec_repo: Path) -> None:
    write_demo_plan(openspec_repo)
    digest = digest_of(openspec_repo)
    before = snapshot_tree(openspec_repo)

    result = _approve(openspec_repo, digest)

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "project.not_initialized"
    assert snapshot_tree(openspec_repo) == before


def test_plan_validate_reports_recorded_ownership(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    add_change(initialized_repo, "sv-demo-001-step")
    add_change(initialized_repo, "sv-demo-002-step")

    def own(state: PlanState) -> None:
        state.items["001"].change_owned = True

    edit_state(initialized_repo, "demo", own)

    result = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo)

    codes = [(entry["code"], entry["message"]) for entry in result.json()["diagnostics"]]
    assert result.returncode == 2
    assert [code for code, _ in codes] == ["plan.change_id.openspec_collision"]
    assert "sv-demo-002-step" in codes[0][1]


def test_owned_archived_change_does_not_collide(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    archive = initialized_repo / "openspec" / "changes" / "archive" / "2026-12-03-sv-demo-001-step"
    archive.mkdir(parents=True)

    def own(state: PlanState) -> None:
        state.items["001"].change_owned = True

    edit_state(initialized_repo, "demo", own)

    result = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 0, result.stdout
    assert result.json()["valid"] is True


def test_plan_validate_with_malformed_state(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    state = initialized_repo / RUNTIME / "state.json"
    state.write_text("{broken")
    before = snapshot_tree(initialized_repo)

    result = run_cli("plan", "validate", "demo", "--json", cwd=initialized_repo)

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "state.invalid"
    assert snapshot_tree(initialized_repo) == before


def test_new_item_before_a_started_item_is_refused(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    edit_state(initialized_repo, "demo", _start_attempt)
    items = chained_items(3)
    items.insert(1, ItemSpec("009", "sv-demo-009-new", ("001",)))
    items[2] = ItemSpec(
        "002", "sv-demo-002-step", ("001",), title="Step 2", prompt="Implement step 2.\n"
    )
    write_demo_plan(initialized_repo, items, revision=2)
    before = runtime_snapshot(initialized_repo)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.item_before_started"
    assert "`002`" in result.stderr
    assert runtime_snapshot(initialized_repo) == before


# A missing state over existing runtime records


def _lose_state_after_work(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0
    (repo / RUNTIME / "state.json").unlink()
    return agent


def test_approval_over_runtime_records_is_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _lose_state_after_work(initialized_repo, fake_openspec)
    runtime = initialized_repo / RUNTIME
    before = content_snapshot(runtime)
    digest = events_of(initialized_repo)[0]["data"]["digest"]

    result = _approve(initialized_repo, digest)

    assert result.returncode == 3, result.stderr
    error = result.json()["error"]
    assert error["code"] == "state.missing"
    assert "sinsekvo run recover demo" in error["remediation"]
    assert not (runtime / "state.json").exists()
    assert content_snapshot(runtime) == before
    assert not lock_path(initialized_repo).exists()


@pytest.mark.parametrize(
    "record", ["events.jsonl", "evidence/item-001-explore-1.json", "intents/x"]
)
def test_any_single_runtime_record_refuses_approval(initialized_repo: Path, record: str) -> None:
    write_demo_plan(initialized_repo)
    runtime = initialized_repo / RUNTIME
    (runtime / record).parent.mkdir(parents=True, exist_ok=True)
    (runtime / record).write_bytes(b"{}\n")
    before = content_snapshot(runtime)

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert (result.returncode, result.json()["error"]["code"]) == (3, "state.missing")
    assert content_snapshot(runtime) == before


def test_approval_after_recovery_continues_the_revision(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _lose_state_after_work(initialized_repo, fake_openspec)
    approved = events_of(initialized_repo)[0]["data"]["digest"]
    recovered = agent.cli("run", "recover", "demo", "--json")
    assert recovered.returncode == 0, recovered.stderr
    rebuilt = state_of(initialized_repo)["stateRevision"]

    result = _approve(initialized_repo, approved)

    assert result.returncode == 0, result.stderr
    document = result.json()
    assert (document["changed"], document["stateRevision"]) == (False, rebuilt)
    assert document["approval"]["digest"] == approved
    assert state_of(initialized_repo)["stateRevision"] == rebuilt


def test_empty_runtime_directory_allows_the_first_approval(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    runtime = initialized_repo / RUNTIME
    for directory in (runtime / "evidence", runtime / "intents"):
        directory.mkdir(parents=True)
    (runtime / "events.jsonl").write_bytes(b"")

    result = _approve(initialized_repo, digest_of(initialized_repo))

    assert result.returncode == 0, result.stderr
    assert (result.json()["changed"], result.json()["stateRevision"]) == (True, 1)


# Amendments of started items


def _blocked_at_verify(repo: Path, fake: FakeOpenSpec) -> SimulatedAgent:
    agent = prepare(repo, fake)
    agent.script[("001", "verify", 1)] = "fail"
    agent.script[("001", "verify", 2)] = "fail"
    assert agent.drive().next["code"] == "attempts.exhausted"
    assert agent.release().returncode == 0
    return agent


def test_amended_item_blocked_at_verify_returns_to_propose(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_at_verify(initialized_repo, fake_openspec)
    before = state_of(initialized_repo)["items"]["001"]["attempts"]
    note = "Fix the flaky stub of item 031 inside item 033"

    result = agent.amend("001", "Also repair the flaky stub.", note)

    assert result.returncode == 0, result.stderr
    approval = result.json()["approval"]
    assert (approval["note"], approval["amendedItems"], approval["planRevision"]) == (
        note,
        ["001"],
        2,
    )
    state = state_of(initialized_repo)
    item = state["items"]["001"]
    assert (item["status"], item["stage"], item["blocker"], item["verification"]) == (
        "running",
        "propose",
        None,
        None,
    )
    assert item["attempts"] == before
    assert state["approvals"][-1] == approval
    event = events_of(initialized_repo)[-1]
    assert (event["type"], event["data"]["note"], event["data"]["amendedItems"]) == (
        "plan.approved",
        note,
        ["001"],
    )


def test_amended_item_with_an_open_apply_attempt(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    assert agent.pause().returncode == 0

    assert agent.amend("001", "Also log it.", "Widen item 001").returncode == 0

    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "propose")
    last = item["attempts"][-1]
    assert (last["stage"], last["result"], last["reason"]) == (
        "apply",
        "interrupted",
        "plan.amended",
    )


def test_amended_item_at_explore_keeps_its_stage(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "explore")
    assert agent.pause().returncode == 0
    recorded = state_of(initialized_repo)["items"]["001"]["definitionDigest"]

    result = agent.amend("001", "Also explore the logs.", "Widen item 001")

    assert result.json()["approval"]["amendedItems"] == ["001"]
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["stage"], item["attempts"][-1]["result"]) == ("explore", "open")
    assert item["definitionDigest"] not in (None, recorded)
    # Its change was never proposed, so there is nothing to bring in line: the context does not
    # name it as amended, now or at its first Propose.
    assert agent.context("001")["amended"] is False
    assert agent.start().returncode == 0
    agent.advance_to("001", "propose")
    assert agent.context("001")["amended"] is False


def test_appended_item_amends_no_started_item(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_at_verify(initialized_repo, fake_openspec)
    items = [*chained_items(3), ItemSpec("004", "sv-demo-004-step", depends_on=("003",))]
    write_demo_plan(initialized_repo, items, revision=2)

    result = approve(initialized_repo)

    assert result["approval"]["amendedItems"] == []
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"], item["blocker"]["code"]) == (
        "blocked",
        "verify",
        "attempts.exhausted",
    )
    assert agent.start().json()["returnedToApply"] == ["001"]


def test_item_started_under_an_earlier_release_is_not_amended(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.open("001", "apply")
    assert agent.pause().returncode == 0

    def forget(state: PlanState) -> None:
        state.items["001"].definition_digest = None

    edit_state(initialized_repo, "demo", forget)
    plan = initialized_repo / "sinsekvo/plans/demo/plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"Implement step 1.", b"Implement step 1 well."))
    plan.write_bytes(plan.read_bytes().replace(b"- Revision: 1", b"- Revision: 2"))

    result = approve(initialized_repo)

    assert result["approval"]["amendedItems"] == []
    item = state_of(initialized_repo)["items"]["001"]
    assert item["definitionDigest"] is not None
    assert (item["stage"], item["attempts"][-1]["result"]) == ("apply", "open")


def test_changed_completed_item_is_still_refused(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    complete_through(agent, "001")
    assert agent.pause().returncode == 0

    result = agent.amend("001", "Also something else.", "Change a completed item")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.completed_item_changed"


# Notes


def test_note_is_recorded_with_the_approval(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    note = "Widen item 033 to repair the stub of item 031"

    result = run_cli(
        "plan",
        "approve",
        "demo",
        "--digest",
        digest_of(initialized_repo),
        "--note",
        note,
        "--json",
        cwd=initialized_repo,
    )

    assert result.returncode == 0, result.stderr
    assert result.json()["approval"]["note"] == note
    assert state_of(initialized_repo)["approval"]["note"] == note
    assert events_of(initialized_repo)[-1]["data"]["note"] == note


@pytest.mark.parametrize("note", ["", "   ", "two\nlines", "x" * 501])
def test_unusable_note_writes_nothing(initialized_repo: Path, note: str) -> None:
    write_demo_plan(initialized_repo)
    before = snapshot_tree(initialized_repo)

    result = run_cli(
        "plan",
        "approve",
        "demo",
        "--digest",
        digest_of(initialized_repo),
        "--note",
        note,
        "--json",
        cwd=initialized_repo,
    )

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "approval.note_invalid"
    assert snapshot_tree(initialized_repo) == before


def test_note_with_an_unchanged_approval_changes_nothing(initialized_repo: Path) -> None:
    write_demo_plan(initialized_repo)
    approve(initialized_repo)
    before = content_snapshot(initialized_repo / RUNTIME)

    result = run_cli(
        "plan",
        "approve",
        "demo",
        "--digest",
        digest_of(initialized_repo),
        "--note",
        "Approve again",
        "--json",
        cwd=initialized_repo,
    )

    assert result.returncode == 0, result.stderr
    assert result.json()["changed"] is False
    assert content_snapshot(initialized_repo / RUNTIME) == before


# Propose after an amendment


def test_amended_item_proposes_again_and_returns_to_apply(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_at_verify(initialized_repo, fake_openspec)
    assert agent.amend("001", "Also repair the stub.", "Widen item 001").returncode == 0
    assert agent.start().returncode == 0
    offered = agent.next()
    assert (offered["stage"], offered["attempt"], offered["attemptOpen"]) == ("propose", 2, False)

    started = agent.transition("001", "propose", "started", revision=offered["stateRevision"])

    assert started.returncode == 0, started.stderr
    assert "collision" not in started.stderr
    assert agent.context("001")["amended"] is True
    agent.step()
    item = state_of(initialized_repo)["items"]["001"]
    assert (item["status"], item["stage"]) == ("running", "apply")
    applies = [a["number"] for a in item["attempts"] if a["stage"] == "apply"]
    assert item["applyRoundStart"] == max(applies) + 1
    assert agent.context("001")["amended"] is False
    tasks = initialized_repo / "openspec/changes/sv-demo-001-step/tasks.md"
    assert "- [ ] 9.1 Amended work 1" in tasks.read_text()


def test_further_approval_keeps_the_amendment_until_propose_passed(
    initialized_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    agent = _blocked_at_verify(initialized_repo, fake_openspec)
    assert agent.amend("001", "Also repair the stub.", "Widen item 001").returncode == 0

    # Revision 3 changes only the pending item 003.
    further = agent.amend("003", "Also document step 3.", "Clarify item 003")

    assert further.returncode == 0, further.stderr
    assert further.json()["approval"]["amendedItems"] == []
    assert agent.context("001")["amended"] is True
    assert agent.start().returncode == 0
    offered = agent.next()
    assert (offered["itemId"], offered["stage"]) == ("001", "propose")
    started = agent.transition("001", "propose", "started", revision=offered["stateRevision"])
    assert started.returncode == 0, started.stderr
    assert agent.context("001")["amended"] is True
    agent.step()
    item = state_of(initialized_repo)["items"]["001"]
    assert item["stage"] == "apply"
    assert agent.context("001")["amended"] is False


def test_item_amended_a_second_time(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = _blocked_at_verify(initialized_repo, fake_openspec)
    assert agent.amend("001", "Also repair the stub.", "Widen item 001").returncode == 0
    assert agent.start().returncode == 0
    agent.advance_to("001", "apply")
    assert agent.context("001")["amended"] is False
    assert agent.pause().returncode == 0

    result = agent.amend("001", "Also log the repair.", "Widen item 001 again")

    assert result.json()["approval"]["amendedItems"] == ["001"]
    assert state_of(initialized_repo)["items"]["001"]["stage"] == "propose"
    assert agent.context("001")["amended"] is True


@pytest.mark.parametrize("named", [True, False])
def test_amendment_without_the_approval_of_the_passed_propose(
    initialized_repo: Path, fake_openspec: FakeOpenSpec, named: bool
) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "apply")
    assert agent.pause().returncode == 0

    def unanchor(state: PlanState) -> None:
        for attempt in state.items["001"].attempts:
            if attempt.stage == "propose":
                attempt.approval_digest = DIGEST
        if named:
            state.approvals[0].amended_items = ["001"]

    edit_state(initialized_repo, "demo", unanchor)

    # No recorded approval is the anchor, so every recorded approval counts.
    assert agent.context("001")["amended"] is named


def test_item_that_was_never_amended(initialized_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    agent = prepare(initialized_repo, fake_openspec)
    agent.advance_to("001", "propose")

    assert agent.context("001")["amended"] is False

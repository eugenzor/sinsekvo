"""Attempt budgets: Apply counted per round, Verify across rounds."""

from sinsekvo.execution.policy import (
    enter_apply,
    exhausted_message,
    has_budget,
    is_resumable,
    used_budget,
)
from sinsekvo.persistence.state import Attempt, AttemptResult, Blocker, ItemState, Provenance
from tests.fixtures.runtime import DIGEST, pending_item

OTHER = "sha256:" + "c" * 64


def _attempt(stage: str, number: int, result: AttemptResult, digest: str = DIGEST) -> Attempt:
    return Attempt(
        stage=stage,  # type: ignore[arg-type]
        number=number,
        run_id="run",
        approval_digest=digest,
        started_at="2026-12-03T10:00:00Z",
        finished_at=None if result == "open" else "2026-12-03T10:05:00Z",
        result=result,
        reason=None,
        evidence=None,
        intent=None,
        provenance=Provenance(
            worker="w",
            requested_model="m",
            requested_effort="e",
            observed_model=None,
            observed_effort=None,
            config_digest=DIGEST,
        ),
    )


def _item(*attempts: Attempt) -> ItemState:
    item = pending_item("sv-demo-001-step")
    item.attempts = list(attempts)
    item.stage = "apply"
    return item


def test_retry_within_one_round() -> None:
    item = _item(_attempt("apply", 1, "failed"))

    assert used_budget(item, "apply", DIGEST) == 1
    assert has_budget(item, "apply", DIGEST, 2)
    item.attempts.append(_attempt("apply", 2, "failed"))
    assert not has_budget(item, "apply", DIGEST, 2)


def test_interrupted_attempt_is_not_counted() -> None:
    item = _item(_attempt("apply", 1, "interrupted"), _attempt("apply", 2, "failed"))

    assert used_budget(item, "apply", DIGEST) == 1
    assert has_budget(item, "apply", DIGEST, 2)


def test_entering_apply_begins_a_new_round() -> None:
    item = _item(
        _attempt("apply", 1, "failed"),
        _attempt("apply", 2, "passed"),
        _attempt("verify", 1, "failed"),
    )
    item.stage = "verify"

    enter_apply(item)

    assert (item.stage, item.verification, item.apply_round_start) == ("apply", None, 3)
    assert used_budget(item, "apply", DIGEST) == 0
    item.attempts.append(_attempt("apply", 3, "failed"))
    assert has_budget(item, "apply", DIGEST, 2)
    assert used_budget(item, "verify", DIGEST) == 1


def test_verify_counts_across_rounds_and_only_the_current_approval() -> None:
    item = _item(_attempt("verify", 1, "failed", OTHER), _attempt("verify", 2, "failed"))
    item.apply_round_start = 5

    assert used_budget(item, "verify", DIGEST) == 1


def test_exhausted_message_names_the_counts() -> None:
    item = _item(_attempt("verify", 1, "failed"), _attempt("verify", 2, "failed"))

    assert exhausted_message(item, "verify", DIGEST, 2, "[stage.failed] off") == (
        "`verify` used 2 of 2 attempts under the current approval; last: [stage.failed] off"
    )


def _blocked(item: ItemState, stage: str, code: str, digest: str = DIGEST) -> ItemState:
    item.status = "blocked"
    item.blocker = Blocker(
        stage=stage,  # type: ignore[arg-type]
        code=code,
        message="m",
        at="2026-12-03T10:05:00Z",
        approval_digest=digest,
    )
    return item


def test_exhausted_verify_needs_only_verify_budget() -> None:
    item = _blocked(
        _item(
            _attempt("apply", 1, "failed"),
            _attempt("apply", 2, "passed"),
            _attempt("verify", 1, "failed"),
        ),
        "verify",
        "attempts.exhausted",
    )

    assert is_resumable(item, DIGEST, 2)
    item.attempts.append(_attempt("verify", 2, "failed"))
    assert not is_resumable(item, DIGEST, 2)
    assert is_resumable(item, DIGEST, 3)
    assert is_resumable(item, OTHER, 2)


def test_repair_blocker_needs_a_decision() -> None:
    item = _blocked(_item(_attempt("verify", 1, "failed")), "verify", "repair.outside_policy")

    assert not is_resumable(item, DIGEST, 5)
    assert is_resumable(item, OTHER, 5)

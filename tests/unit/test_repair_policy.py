"""The adaptive repair policy: the pattern matcher, the protected roots, the count and admission."""

import pytest

from sinsekvo.config import AdaptiveRepairSettings, default_config
from sinsekvo.execution.repair_policy import (
    REPAIR_LIMIT_REACHED,
    REPAIR_OUTSIDE_POLICY,
    admit,
    is_repairable,
    matches,
    recorded_repairs,
    repair_count,
    repairs_left,
)
from sinsekvo.persistence.state import Attempt, PlanState, Provenance
from tests.fixtures.runtime import DIGEST, approved_state

DEFAULTS = default_config().config.execution.adaptive_repair


def _settings(*patterns: str, limit: int = 5) -> AdaptiveRepairSettings:
    return AdaptiveRepairSettings(paths=list(patterns), max_per_plan=limit)


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("tests/**", "tests/unit/test_export.py", True),
        ("tests/**", "tests/conftest.py", True),
        ("tests/**", "src/tests_helper.py", False),
        ("tests/**", "tests", True),
        ("tests/**", "Tests/conftest.py", False),
        ("**/*.test.*", "app.test.ts", True),
        ("**/*.test.*", "web/src/app.test.ts", True),
        ("**/*.test.*", "web/src/app.ts", False),
        ("**/__tests__/**", "web/__tests__/a/b.js", True),
        ("**/__tests__/**", "__tests__/b.js", True),
        ("src/**/fixtures/*.json", "src/fixtures/a.json", True),
        ("src/**/fixtures/*.json", "src/a/b/fixtures/a.json", True),
        ("src/**/fixtures/*.json", "src/a/b/fixtures/deeper/a.json", False),
        ("src/**/fixtures/*.json", "lib/a/fixtures/a.json", False),
        ("test_*.py", "test_x.py", True),
        ("test_*.py", "a/test_x.py", False),
        ("*", "a.py", True),
        ("*", "a/b.py", False),
        ("a*b*c", "abc", True),
        ("a*b*c", "aXbYc", True),
        ("a*b*c", "acb", False),
        ("a*a", "a", False),
        ("[ab].py", "a.py", False),
        ("[ab].py", "[ab].py", True),
        ("x?.py", "xy.py", False),
        ("**", "a/b/c", True),
    ],
)
def test_pattern_matching(pattern: str, path: str, expected: bool) -> None:
    assert matches(pattern, path) is expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/unit/test_export.py", True),
        ("test/helpers.rb", True),
        ("web/src/__tests__/app.js", True),
        ("web/src/app.test.ts", True),
        ("web/src/app.spec.js", True),
        ("src/app/signals.py", False),
        ("tests_helper.py", False),
    ],
)
def test_default_patterns(path: str, expected: bool) -> None:
    assert is_repairable(path, DEFAULTS, "openspec") is expected


@pytest.mark.parametrize(
    "path",
    [
        "openspec/specs/demo/spec.md",
        "openspec",
        "sinsekvo/plans/demo/plan.md",
        "sinsekvo",
        "sinsekvo/config.yaml",
    ],
)
def test_protected_roots_are_never_repairable(path: str) -> None:
    assert not is_repairable(path, _settings("**"), "openspec")


def test_configured_openspec_root_is_protected() -> None:
    settings = _settings("**")

    assert not is_repairable("docs/openspec/specs/a/spec.md", settings, "docs/openspec")
    assert is_repairable("openspec/specs/a/spec.md", settings, "docs/openspec")


def test_openspec_root_at_the_repository_root_protects_its_content() -> None:
    settings = _settings("**")

    assert not is_repairable("specs/a/spec.md", settings, ".")
    assert not is_repairable("changes/x/tasks.md", settings, ".")
    assert is_repairable("tests/a.py", settings, ".")


@pytest.mark.parametrize(
    "path", ["/tests/a.py", "tests/../src/a.py", "./tests/a.py", "tests\\a.py"]
)
def test_paths_that_are_not_plain_relative_paths_are_not_repairable(path: str) -> None:
    assert not is_repairable(path, _settings("**"), "openspec")


def test_empty_pattern_list_repairs_nothing() -> None:
    assert not is_repairable("tests/a.py", _settings(), "openspec")


def _attempt(stage: str, number: int, files: list[str]) -> Attempt:
    return Attempt(
        stage=stage,  # type: ignore[arg-type]
        number=number,
        run_id="run",
        approval_digest=DIGEST,
        started_at="2026-12-03T10:00:00Z",
        finished_at="2026-12-03T10:05:00Z",
        result="passed",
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
        adaptive_repair=files,
    )


def _state(repairs: dict[str, list[list[str]]]) -> PlanState:
    state = approved_state(item_ids=("003", "005", "007"))
    for item_id, attempts in repairs.items():
        state.items[item_id].attempts = [
            _attempt("apply", number, files) for number, files in enumerate(attempts, start=1)
        ]
    return state


def test_count_across_items() -> None:
    state = _state({"003": [["tests/a.py"]], "007": [[], ["tests/b.py"]]})

    assert repair_count(state) == 2
    assert repairs_left(state, _settings("tests/**", limit=5)) == 3
    assert [repair.to_json() for repair in recorded_repairs(state)] == [
        {"itemId": "003", "attempt": 1, "files": ["tests/a.py"]},
        {"itemId": "007", "attempt": 2, "files": ["tests/b.py"]},
    ]
    assert [repair.item_id for repair in recorded_repairs(state, "007")] == ["007"]


def test_several_files_in_one_attempt_count_once() -> None:
    state = _state({"003": [["tests/a.py", "tests/b.py", "tests/fixtures/c.json"]]})

    assert repair_count(state) == 1


def test_only_apply_attempts_count() -> None:
    state = _state({})
    state.items["003"].attempts = [_attempt("verify", 1, ["tests/a.py"])]

    assert repair_count(state) == 0


def test_repairs_left_never_drop_below_zero() -> None:
    state = _state({"003": [["a"], ["b"], ["c"]]})

    assert repairs_left(state, _settings(limit=2)) == 0
    assert repair_count(None) == 0


def test_admitted_repair() -> None:
    assert admit(_state({}), ["tests/a.py"], _settings("tests/**"), "openspec") is None


def test_nothing_to_admit() -> None:
    state = _state({"003": [["tests/a.py"]]})

    assert admit(state, [], _settings("tests/**", limit=1), "openspec") is None


def test_file_outside_the_patterns_is_named() -> None:
    refusal = admit(
        _state({}), ["tests/a.py", "src/app/signals.py"], _settings("tests/**"), "openspec"
    )

    assert refusal is not None
    assert refusal.code == REPAIR_OUTSIDE_POLICY
    assert refusal.files == ("src/app/signals.py",)
    assert "src/app/signals.py" in refusal.message
    assert "`tests/**`" in refusal.message


def test_exhausted_limit_is_named() -> None:
    state = _state({"003": [["tests/a.py"]], "005": [["tests/b.py"]]})

    refusal = admit(state, ["tests/c.py", "tests/d.py"], _settings("tests/**", limit=2), "openspec")

    assert refusal is not None
    assert refusal.code == REPAIR_LIMIT_REACHED
    assert refusal.files == ("tests/c.py", "tests/d.py")
    assert "limit of 2" in refusal.message


def test_empty_pattern_list_refuses_every_repair() -> None:
    refusal = admit(_state({}), ["tests/a.py"], _settings(), "openspec")

    assert refusal is not None
    assert refusal.code == REPAIR_OUTSIDE_POLICY
    assert "none" in refusal.message


def test_outside_the_patterns_wins_over_the_limit() -> None:
    state = _state({"003": [["tests/a.py"]]})

    refusal = admit(state, ["src/a.py"], _settings("tests/**", limit=1), "openspec")

    assert refusal is not None
    assert refusal.code == REPAIR_OUTSIDE_POLICY


def test_the_policy_uses_no_regular_expression() -> None:
    import ast
    from pathlib import Path

    import sinsekvo.execution.repair_policy as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert not imported & {"re", "regex", "fnmatch", "glob"}

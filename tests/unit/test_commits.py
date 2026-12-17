"""The commit messages and the rule that decides whether a plan is committed."""

from pathlib import Path

import pytest

from sinsekvo.config import LoadedConfig, default_config, load_config
from sinsekvo.execution.commits import (
    TITLE_LIMIT,
    announcement,
    archive_message,
    final_message,
    item_message,
    own_files_message,
    plan_is_committed,
    safe_title,
)
from sinsekvo.execution.plan_archive import ArchiveResult
from sinsekvo.execution.session import StartResult
from sinsekvo.execution.transitions import TransitionResult
from sinsekvo.execution.worktree import StatusEntry
from sinsekvo.persistence.state import Baseline, BaselineEntry, PlanState
from tests.fixtures.runtime import approved_state

CHANGE = "sv-csv-export-001-csv-writer"
STAMP = "2026-12-09T10:00:00Z"
# What a shell interprets inside a double-quoted or a single-quoted argument.
SHELL_CHARACTERS = "\"'`$\\!&;|<>\n\r\t*?[]{}~#%^="


def _state(*, clean: bool | None) -> PlanState:
    state = approved_state()
    if clean is None:
        return state
    entries = [] if clean else [BaselineEntry(status=" M", path="src/app.py")]
    state.baseline = Baseline(
        recorded_at=STAMP, clean=clean, approved_by=None if clean else "flag", entries=entries
    )
    return state


def _without_commits(tmp_path: Path) -> LoadedConfig:
    path = tmp_path / "config.yaml"
    path.write_text("schema_version: 1\nexecution:\n  auto_commit: false\n", encoding="utf-8")
    return load_config(path, root=tmp_path)


# Messages


def test_plain_title() -> None:
    assert item_message("CSV writer", CHANGE) == f"CSV writer ({CHANGE})"


def test_title_with_shell_characters() -> None:
    assert item_message('Add `--json` to "list" & $HOME', CHANGE) == (
        f"Add --json to list HOME ({CHANGE})"
    )


def test_title_in_another_script_is_kept() -> None:
    title = "Экспорт в CSV 2 и 日本語"

    assert item_message(title, CHANGE) == f"{title} ({CHANGE})"


def test_allowed_punctuation_is_kept() -> None:
    title = "api/v2: add_user (admin), re-try + 1.5x"

    assert safe_title(title) == title


def test_long_title_is_cut_and_the_change_id_is_not() -> None:
    title = "word " * 30
    change = "sv-" + "x" * 90

    message = item_message(title, change)
    reduced = message.removesuffix(f" ({change})")

    assert message.endswith(f" ({change})")
    assert len(reduced) < TITLE_LIMIT and not reduced.endswith(" ")
    assert reduced == ("word " * 12).strip()
    assert safe_title("a" * 100) == "a" * TITLE_LIMIT


def test_cut_never_leaves_a_trailing_space() -> None:
    title = "a" * (TITLE_LIMIT - 1) + " tail"

    assert safe_title(title) == "a" * (TITLE_LIMIT - 1)


@pytest.mark.parametrize("title", ["", "   ", '"$`!"', "\n\t", "'''"])
def test_nothing_left_of_the_title(title: str) -> None:
    assert item_message(title, CHANGE) == CHANGE


def test_final_and_archive_messages() -> None:
    assert final_message("csv-export") == "Final report (csv-export)"
    assert archive_message("csv-export") == "Archive plan csv-export"


@pytest.mark.parametrize("character", SHELL_CHARACTERS)
def test_no_shell_character_survives(character: str) -> None:
    message = item_message(f"before{character}after {character}", CHANGE)

    assert character not in message
    assert message == f"before after ({CHANGE})"


@pytest.mark.parametrize(
    "title",
    [
        "line one\nCo-Authored-By: x <x@example.com>",
        "a\r\nb",
        f"a{chr(0x2028)}b",
        "a\x00b",
        "a\x1b[0mb",
    ],
)
def test_message_is_one_line_of_printable_characters(title: str) -> None:
    message = item_message(title, CHANGE)

    assert message.splitlines() == [message]
    assert message.isprintable()
    assert "  " not in message and message == message.strip()


def test_announcement() -> None:
    assert announcement(None) is None
    assert announcement("Archive plan demo") == {"message": "Archive plan demo"}


# The answers that carry an announcement


def test_transition_answer_names_the_commit_in_json_and_text() -> None:
    message = f"CSV writer ({CHANGE})"
    completing = TransitionResult(
        "csv-export", "001", "archive", "passed", 1, "completed", "done", "running", 9, message
    )
    other = TransitionResult(
        "csv-export", "001", "apply", "passed", 1, "running", "verify", "running", 5
    )

    assert completing.to_json()["commit"] == {"message": message}
    assert completing.to_text().endswith(f"(state revision 9); commit: {message}")
    assert other.to_json()["commit"] is None
    assert "commit" not in other.to_text()


def test_archive_answer_names_the_commit_only_when_the_plan_was_moved() -> None:
    path = "sinsekvo/archive/2026-12-09-csv-export"
    moved = ArchiveResult("csv-export", path, STAMP, True, archive_message("csv-export"))
    uncommitted = ArchiveResult("csv-export", path, STAMP, True)
    repeated = ArchiveResult("csv-export", path, STAMP, False)

    assert moved.to_json()["commit"] == {"message": "Archive plan csv-export"}
    assert moved.to_text() == (
        f"Archived plan csv-export to {path}; commit: Archive plan csv-export"
    )
    assert uncommitted.to_json()["commit"] is None
    assert uncommitted.to_text() == f"Archived plan csv-export to {path}"
    assert repeated.to_json()["commit"] is None
    assert "commit" not in repeated.to_text()


def test_start_answer_reports_null_without_a_run() -> None:
    completed = StartResult("csv-export", "completed", 12, False, completed_at=STAMP)
    running = StartResult("csv-export", "running", 2, False, run_id="r", auto_commit=False)

    assert completed.to_json()["autoCommit"] is None
    assert not [line for line in completed.to_text() if "commit" in line.lower()]
    assert running.to_json()["autoCommit"] is False
    assert running.to_text()[-1] == "Automatic commits: off"


# Whether a plan is committed


def test_clean_baseline_with_the_default_configuration() -> None:
    assert default_config().config.execution.auto_commit is True
    assert plan_is_committed(default_config().config, _state(clean=True)) is True


def test_dirty_baseline_is_never_committed() -> None:
    assert plan_is_committed(default_config().config, _state(clean=False)) is False


def test_setting_turned_off(tmp_path: Path) -> None:
    assert plan_is_committed(_without_commits(tmp_path).config, _state(clean=True)) is False


def test_unknown_baseline_is_not_committed() -> None:
    assert plan_is_committed(default_config().config, _state(clean=None)) is False
    assert plan_is_committed(default_config().config, None) is False


# The commit of Sinsekvo's own files


MANAGED = [".claude/agents/sinsekvo-openspec-apply.md", ".claude/skills/sinsekvo-apply/SKILL.md"]


def _entries(*paths: str) -> list[StatusEntry]:
    return [StatusEntry(" M", path) for path in paths]


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (("sinsekvo/config.yaml",), "Update Sinsekvo configuration"),
        (("sinsekvo/plans/scholar-radar/plan.md",), "Plan scholar-radar revision 6"),
        (
            ("sinsekvo/plans/scholar-radar/plan.md", "sinsekvo/plans/scholar-radar/proposal.md"),
            "Plan scholar-radar revision 6",
        ),
        (
            ("sinsekvo/config.yaml", "sinsekvo/plans/scholar-radar/plan.md"),
            "Update Sinsekvo configuration",
        ),
        (
            (".claude/agents/sinsekvo-openspec-apply.md", "sinsekvo/.installation.json"),
            "Update Sinsekvo configuration",
        ),
        (("src/app.py", "sinsekvo/config.yaml"), None),
        (("sinsekvo/plans/other/plan.md",), None),
        (("sinsekvo/plans/scholar-radar-2/plan.md",), None),
        ((), None),
    ],
)
def test_own_files_message(paths: tuple[str, ...], expected: str | None) -> None:
    assert own_files_message(_entries(*paths), "scholar-radar", 6, MANAGED) == expected


def test_rename_source_must_be_own_too() -> None:
    renamed = [StatusEntry("R ", "sinsekvo/plans/scholar-radar/plan.md", "src/plan.md")]

    assert own_files_message(renamed, "scholar-radar", 2, []) is None


@pytest.mark.parametrize(
    "message", ["Plan scholar-radar revision 6", "Update Sinsekvo configuration"]
)
def test_own_files_messages_are_safe(message: str) -> None:
    assert not set(message) & set(SHELL_CHARACTERS)


def test_start_answer_names_the_commit_in_json_and_text() -> None:
    running = StartResult(
        "demo",
        "running",
        3,
        True,
        run_id="r",
        auto_commit=True,
        commit_message="Update Sinsekvo configuration",
    )

    assert running.to_json()["commit"] == {"message": "Update Sinsekvo configuration"}
    assert "Commit Sinsekvo's own files first: Update Sinsekvo configuration" in running.to_text()

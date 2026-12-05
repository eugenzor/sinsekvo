"""Relative times, local dates, ordering and the aligned text of ``list``."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sinsekvo.core.clock import format_timestamp
from sinsekvo.reporting import listing
from sinsekvo.reporting.listing import Row, text_lines
from sinsekvo.reporting.timefmt import local_date, relative

NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "just now"),
        (59, "just now"),
        (60, "1m ago"),
        (12 * 60 + 59, "12m ago"),
        (3599, "59m ago"),
        (3600, "1h ago"),
        (3 * 3600 + 59 * 60, "3h ago"),
        (86399, "23h ago"),
        (86400, "1d ago"),
        (2 * 86400 + 86399, "2d ago"),
        (-120, "just now"),
    ],
)
def test_relative_steps(seconds: int, expected: str) -> None:
    assert relative(NOW, NOW - timedelta(seconds=seconds)) == expected


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("Pacific/Kiritimati", "10/12/2026"),
        ("UTC", "9/12/2026"),
        ("Pacific/Pago_Pago", "9/12/2026"),
    ],
)
def test_local_date_on_both_sides_of_the_date_line(zone: str, expected: str) -> None:
    then = datetime(2026, 12, 9, 22, 30, tzinfo=UTC)
    assert local_date(then, ZoneInfo(zone)) == expected
    assert local_date(datetime(2026, 1, 2, 3, 0, tzinfo=UTC), ZoneInfo("UTC")) == "2/1/2026"


def _ago(**delta: float) -> str:
    return format_timestamp(NOW - timedelta(**delta))


def _row(plan_id: str, done: int | None, total: int | None, **times: str | None) -> Row:
    return Row(
        plan_id,
        times.pop("status", None) or "paused",
        done,
        total,
        times.get("created"),
        times.get("updated"),
        times.get("completed"),
    )


def test_stable_order() -> None:
    rows = [
        _row("b", 0, 1, updated=_ago(hours=3)),
        _row("y", 1, 1, status="completed", updated=_ago(days=1), completed=_ago(days=1)),
        _row("a", 0, 1, updated=_ago(hours=3)),
        _row("none", 0, 1),
        _row("x", 1, 1, status="completed", updated=_ago(hours=1), completed=_ago(hours=1)),
        _row("c", 0, 1, updated=_ago(hours=1)),
    ]

    ordered = listing._order(rows)

    assert [row.plan_id for row in ordered] == ["c", "a", "b", "none", "x", "y"]


def test_columns_follow_the_content(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "UTC")
    rows = [
        _row("direct-api-host", 10, 43, updated=_ago(hours=3)),
        _row("add-blog", 0, 39, updated=_ago(hours=3)),
        _row(
            "seo-optimization",
            12,
            12,
            status="completed",
            updated="2026-12-09T09:00:00Z",
            completed="2026-12-09T09:00:00Z",
        ),
    ]

    lines = text_lines(rows, NOW)

    assert lines[0] == "Plans:"
    assert lines[1] == "  direct-api-host       10/43 items    3h ago"
    assert lines[2] == "  add-blog               0/39 items    3h ago"
    assert lines[3].index("\N{CHECK MARK} Complete") == lines[1].index("10/43 items")
    assert lines[3].endswith("9/12/2026")


def test_long_plan_id_is_never_shortened() -> None:
    long_id = "a" * 64
    rows = [_row(long_id, 1, 2, updated=_ago(hours=1)), _row("b", 0, 2, updated=_ago(hours=1))]

    lines = text_lines(rows, NOW)

    assert lines[1].startswith(f"  {long_id}      1/2 items")
    assert lines[2].index("0/2") == lines[1].index("1/2")


def test_words_and_unknown_counts_and_notes() -> None:
    rows = [
        _row("draft", None, None, status="exploring", updated=_ago(minutes=5)),
        _row("broken", None, None, status="invalid"),
        _row("clone", None, 5, status="unknown"),
        Row("late", "paused", 2, 4, None, _ago(days=2), None, None, "discrepancy"),
    ]

    lines = text_lines(rows, NOW)

    assert lines[1].split() == ["draft", "Exploring", "5m", "ago"]
    assert lines[2].split() == ["broken", "invalid", "-"]
    assert lines[3].split() == ["clone", "?/5", "items", "-"]
    assert lines[4].split() == ["late", "2/4", "items", "2d", "ago", "discrepancy"]


def test_empty_result() -> None:
    assert text_lines([], NOW) == ["No plans found."]

"""The stage rows of a target and the bytes of its ``Stages`` section."""

import locale
import time
from collections.abc import Iterator

import pytest

from sinsekvo.persistence.state import Attempt, StageName, Usage
from sinsekvo.reporting.stage_table import (
    StageTableError,
    format_duration,
    format_price,
    format_tokens,
    stage_rows,
    stages_section,
)
from tests.fixtures.runtime import attempt, usage_of


def _timed(
    stage: StageName,
    start: str,
    seconds: int,
    *,
    number: int = 1,
    model: str = "opus",
    effort: str = "medium",
    usage: Usage | None = None,
) -> Attempt:
    """An attempt of ``stage`` that started at ``start`` (HH:MM:SS on 2026-12-17)."""
    hours, minutes, secs = (int(part) for part in start.split(":"))
    began = hours * 3600 + minutes * 60 + secs
    end = began + seconds
    return attempt(
        stage,
        number,
        started_at=f"2026-12-17T{start}Z",
        finished_at=f"2026-12-{17 + end // 86400}T{end % 86400 // 3600:02d}:"
        f"{end % 3600 // 60:02d}:{end % 60:02d}Z",
        model=model,
        effort=effort,
        usage=usage,
    )


def _tokens(total: int, cost: int | None = None, model: str = "claude-opus-5-5") -> Usage:
    return usage_of((model, total, 0, 0, 0), cost=cost)


def _lines(attempts: list[Attempt], newline: bytes = b"\n") -> list[str]:
    return stages_section(attempts, newline).decode().split(newline.decode())


def _cells(attempts: list[Attempt]) -> list[list[str]]:
    rows = _lines(attempts)[5:-1]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows]


ONE_EACH = [
    _timed(
        "explore", "09:02:41", 290, model="fable", effort="high", usage=_tokens(209_553, 400_000)
    ),
    _timed("propose", "09:07:40", 125, model="fable", effort="high"),
    _timed("apply", "09:10:00", 3910, usage=_tokens(3_104_000, 28_000_000)),
    _timed("verify", "10:16:00", 45, model="fable", effort="high", usage=_tokens(812, 3_000)),
    _timed("archive", "10:17:00", 60, model="sonnet"),
]


def test_rendered_section_reads_as_specified() -> None:
    assert _lines(ONE_EACH) == [
        "",
        "#### Stages",
        "",
        "| Action  | Model           | Effort | Tokens | Price   | Started at        | Duration |",
        "| ------- | --------------- | ------ | ------ | ------- | ----------------- | -------- |",
        "| explore | claude-opus-5-5 | high   | 210k   | ~$0.40  | 2026-12-17 09:02Z | 4m       |",
        "| propose | fable           | high   |        |         | 2026-12-17 09:07Z | 2m       |",
        "| apply   | claude-opus-5-5 | medium | 3.1M   | ~$28.00 | 2026-12-17 09:10Z | 1h 05m   |",
        "| verify  | claude-opus-5-5 | high   | 812    | <$0.01  | 2026-12-17 10:16Z | <1m      |",
        "| archive | sonnet          | medium |        |         | 2026-12-17 10:17Z | 1m       |",
        "",
    ]


def test_example_of_the_specification() -> None:
    attempts = [
        _timed("explore", "09:02:41", 290, model="fable", effort="high"),
        _timed("archive", "09:30:00", 60, model="sonnet"),
    ]
    attempts[0].usage = None

    lines = _lines(attempts)

    assert lines[3] == (
        "| Action  | Model  | Effort | Tokens | Price | Started at        | Duration |"
    )
    assert lines[5] == (
        "| explore | fable  | high   |        |       | 2026-12-17 09:02Z | 4m       |"
    )


@pytest.mark.parametrize("newline", [b"\r\n", b"\r"])
def test_every_line_ends_with_the_items_line_ending(newline: bytes) -> None:
    section = stages_section(ONE_EACH, newline)

    assert section.startswith(newline + b"#### Stages" + newline + newline)
    assert section.endswith(b"|" + newline)
    assert section.count(newline) == 10
    assert section.replace(newline, b"\n") == stages_section(ONE_EACH, b"\n")


def test_several_attempts_make_one_row_each_stage_in_order() -> None:
    attempts = [
        _timed("explore", "09:00:00", 60),
        _timed("propose", "09:01:00", 60),
        _timed("apply", "09:02:00", 60, number=1),
        _timed("verify", "09:03:00", 60, number=1),
        _timed("apply", "09:04:00", 60, number=2),
        _timed("apply", "09:05:00", 60, number=3),
        _timed("verify", "09:06:00", 60, number=2),
        _timed("archive", "09:07:00", 60),
    ]

    actions = [cells[0] for cells in _cells(attempts)]

    assert actions == ["explore", "propose", "apply x3", "verify x2", "archive"]


def test_stage_order_does_not_follow_the_order_of_the_records() -> None:
    attempts = [_timed("archive", "09:00:00", 60), _timed("explore", "08:00:00", 60)]

    assert [row.stage for row in stage_rows(attempts)] == ["explore", "archive"]


def test_model_cell_names_the_models_of_the_usage_in_order_of_first_use() -> None:
    usage = usage_of(("claude-sonnet-5-5", 1, 0, 0, 0), ("claude-opus-5-5", 1, 0, 0, 0))
    attempts = [
        _timed("apply", "09:00:00", 60, number=1, usage=_tokens(5)),
        _timed("apply", "09:01:00", 60, number=2, usage=usage),
    ]

    (row,) = stage_rows(attempts)

    assert row.models == ("claude-opus-5-5", "claude-sonnet-5-5")
    assert row.cells()[1] == "claude-opus-5-5, claude-sonnet-5-5"


def test_without_usage_the_requested_model_and_effort_of_the_last_attempt() -> None:
    attempts = [
        _timed("apply", "09:00:00", 60, number=1, model="sonnet", effort="low"),
        _timed("apply", "09:01:00", 60, number=2, model="opus", effort="medium"),
    ]

    (cells,) = _cells(attempts)

    assert cells[1:5] == ["opus", "medium", "", ""]


@pytest.mark.parametrize(
    ("tokens", "text"),
    [
        (0, "0"),
        (812, "812"),
        (999, "999"),
        (1_000, "1k"),
        (1_499, "1k"),
        (1_500, "2k"),
        (209_553, "210k"),
        (999_499, "999k"),
        (999_500, "1.0M"),
        (3_104_000, "3.1M"),
        (3_150_000, "3.2M"),
        (12_345_678, "12.3M"),
    ],
)
def test_token_formats(tokens: int, text: str) -> None:
    assert format_tokens(tokens) == text


@pytest.mark.parametrize(
    ("micro", "text"),
    [
        (0, "~$0.00"),
        (1, "<$0.01"),
        (3_000, "<$0.01"),
        (4_999, "<$0.01"),
        (5_000, "~$0.01"),
        (400_000, "~$0.40"),
        (1_234_567, "~$1.23"),
        (28_000_000, "~$28.00"),
    ],
)
def test_price_formats(micro: int, text: str) -> None:
    assert format_price(micro) == text


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0, "<1m"),
        (45, "<1m"),
        (59, "<1m"),
        (60, "1m"),
        (290, "4m"),
        (3599, "59m"),
        (3600, "1h 00m"),
        (3910, "1h 05m"),
        (36_000 + 1_260, "10h 21m"),
    ],
)
def test_duration_formats(seconds: int, text: str) -> None:
    assert format_duration(seconds) == text


def test_a_sum_that_misses_an_attempt_is_marked() -> None:
    attempts = [
        _timed("apply", "09:00:00", 60, number=1, usage=_tokens(100_000, 500_000)),
        _timed("apply", "09:01:00", 60, number=2, usage=_tokens(100_000, 500_000)),
        _timed("apply", "09:02:00", 60, number=3),
    ]

    (row,) = stage_rows(attempts)

    assert row.cells()[3:5] == ("200k+", "~$1.00+")
    assert (row.tokens, row.tokens_complete, row.cost_micro_usd, row.cost_complete) == (
        200_000,
        False,
        1_000_000,
        False,
    )


def test_tokens_known_and_price_unknown() -> None:
    (row,) = stage_rows([_timed("apply", "09:00:00", 60, usage=_tokens(1_234))])

    assert row.cells()[3:5] == ("1k", "")
    assert (row.tokens_complete, row.cost_micro_usd, row.cost_complete) == (True, None, False)


def test_a_cost_missing_on_one_of_two_priced_attempts_is_marked() -> None:
    attempts = [
        _timed("apply", "09:00:00", 60, number=1, usage=_tokens(1_000, 10_000)),
        _timed("apply", "09:01:00", 60, number=2, usage=_tokens(1_000)),
    ]

    (row,) = stage_rows(attempts)

    assert row.cells()[3:5] == ("2k", "~$0.01+")


def test_nothing_known_leaves_the_cells_empty() -> None:
    (cells,) = _cells([_timed("verify", "09:02:41", 45, model="fable", effort="high")])

    assert cells == ["verify", "fable", "high", "", "", "2026-12-17 09:02Z", "<1m"]


def test_several_attempts_sum_their_durations_from_the_first_start() -> None:
    attempts = [
        _timed("apply", "09:00:30", 600, number=1),
        _timed("apply", "10:10:30", 900, number=2),
    ]

    (row,) = stage_rows(attempts)

    assert (row.duration_seconds, row.started_at) == (1_500, "2026-12-17T09:00:30Z")
    assert row.cells()[5:] == ("2026-12-17 09:00Z", "25m")


def test_an_open_attempt_counts_and_adds_no_duration() -> None:
    attempts = [
        _timed("apply", "09:00:00", 120, number=1),
        attempt("apply", 2, result="open", started_at="2026-12-17T09:30:00Z"),
    ]

    (row,) = stage_rows(attempts)

    assert (row.attempts, row.duration_seconds, row.tokens) == (2, 120, None)


def test_status_members_of_a_row() -> None:
    (row,) = stage_rows([_timed("apply", "09:00:00", 75, usage=_tokens(10, 7))])

    assert row.to_json() == {
        "stage": "apply",
        "attempts": 1,
        "models": ["claude-opus-5-5"],
        "effort": "medium",
        "tokens": 10,
        "tokensComplete": True,
        "costMicroUsd": 7,
        "costComplete": True,
        "startedAt": "2026-12-17T09:00:00Z",
        "durationSeconds": 75,
    }


def test_a_target_without_attempts_cannot_be_rendered() -> None:
    with pytest.raises(StageTableError):
        stages_section([], b"\n")


@pytest.fixture
def foreign_machine(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Another time zone and, where installed, another locale."""
    monkeypatch.setenv("TZ", "Pacific/Chatham")
    time.tzset()
    previous = locale.setlocale(locale.LC_ALL)
    for name in ("de_DE.UTF-8", "fr_FR.UTF-8", "C.UTF-8"):
        try:
            locale.setlocale(locale.LC_ALL, name)
            break
        except locale.Error:
            continue
    yield
    locale.setlocale(locale.LC_ALL, previous)
    monkeypatch.undo()
    time.tzset()


def test_the_bytes_do_not_depend_on_the_machine(foreign_machine: None) -> None:
    expected = (
        b"\n#### Stages\n\n"
        b"| Action  | Model           | Effort | Tokens | Price   "
        b"| Started at        | Duration |\n"
    )

    assert stages_section(ONE_EACH, b"\n").startswith(expected)
    assert b"2026-12-17 09:02Z" in stages_section(ONE_EACH, b"\n")

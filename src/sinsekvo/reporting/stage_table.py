"""The stage rows of an item or of the final stage, and the ``Stages`` section of ``plan.md``.

This is the one rendering of what a target's attempts took. The plan writer,
the reconciliation comparison and ``status`` all use it, so the bytes that are
written, the bytes that are expected and the rows that are reported cannot
drift apart. Everything comes from the recorded attempts: not from a
transcript, the configuration, the clock, the time zone or the locale.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from sinsekvo.persistence.state import Attempt, StageName

STAGE_ORDER: Final[tuple[StageName, ...]] = ("explore", "propose", "apply", "verify", "archive")
SECTION_HEADING: Final = "#### Stages"
HEADER: Final = ("Action", "Model", "Effort", "Tokens", "Price", "Started at", "Duration")
_TIMESTAMP: Final = "%Y-%m-%dT%H:%M:%SZ"
_THOUSAND: Final = 1_000
_ROUNDS_TO_MILLION: Final = 999_500
_HALF_CENT: Final = 5_000
_MICRO_PER_CENT: Final = 10_000


class StageTableError(ValueError):
    """The records cannot be rendered; the section is then left out."""


def _moment(stamp: str) -> datetime:
    try:
        return datetime.strptime(stamp, _TIMESTAMP).replace(tzinfo=UTC)
    except ValueError as error:
        raise StageTableError(f"timestamp {stamp!r} is not of the recorded form") from error


@dataclass(frozen=True)
class StageRow:
    """The figures of one stage over all of its attempts.

    ``tokens`` and ``cost_micro_usd`` are ``None`` when no attempt has that
    value; the ``*_complete`` flags are false when at least one attempt lacks it.
    An open attempt counts among ``attempts`` and adds no duration.
    """

    stage: StageName
    attempts: int
    models: tuple[str, ...]
    effort: str
    tokens: int | None
    tokens_complete: bool
    cost_micro_usd: int | None
    cost_complete: bool
    started_at: str
    duration_seconds: int

    def to_json(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "attempts": self.attempts,
            "models": list(self.models),
            "effort": self.effort,
            "tokens": self.tokens,
            "tokensComplete": self.tokens_complete,
            "costMicroUsd": self.cost_micro_usd,
            "costComplete": self.cost_complete,
            "startedAt": self.started_at,
            "durationSeconds": self.duration_seconds,
        }

    def cells(self) -> tuple[str, str, str, str, str, str, str]:
        """The cells of the row in the order of :data:`HEADER`."""
        action = self.stage if self.attempts == 1 else f"{self.stage} x{self.attempts}"
        return (
            action,
            ", ".join(self.models),
            self.effort,
            _marked(format_tokens(self.tokens), self.tokens, self.tokens_complete),
            _marked(format_price(self.cost_micro_usd), self.cost_micro_usd, self.cost_complete),
            format_start(self.started_at),
            format_duration(self.duration_seconds),
        )


def _marked(text: str, value: int | None, complete: bool) -> str:
    """``text`` with ``+`` when the sum misses an attempt; empty when nothing is known."""
    if value is None:
        return ""
    return text if complete else f"{text}+"


def _half_up(value: Decimal, exponent: str) -> Decimal:
    return value.quantize(Decimal(exponent), rounding=ROUND_HALF_UP)


def format_tokens(tokens: int | None) -> str:
    """``812``, ``210k`` or ``3.1M``; empty for ``None``."""
    if tokens is None:
        return ""
    if tokens < _THOUSAND:
        return str(tokens)
    if tokens < _ROUNDS_TO_MILLION:
        return f"{_half_up(Decimal(tokens) / _THOUSAND, '1')}k"
    return f"{_half_up(Decimal(tokens) / 1_000_000, '0.1')}M"


def format_price(cost_micro_usd: int | None) -> str:
    """``~$28.00``, or ``<$0.01`` above zero and below half a cent; empty for ``None``."""
    if cost_micro_usd is None:
        return ""
    if 0 < cost_micro_usd < _HALF_CENT:
        return "<$0.01"
    dollars = _half_up(Decimal(cost_micro_usd) / 1_000_000, "0.01")
    return f"~${dollars}"


def format_start(stamp: str) -> str:
    """``2026-12-17T09:02:41Z`` as ``2026-12-17 09:02Z``."""
    return _moment(stamp).strftime("%Y-%m-%d %H:%MZ")


def format_duration(seconds: int) -> str:
    """``<1m``, ``4m`` or ``1h 05m``; minutes rounded down."""
    minutes = seconds // 60
    if minutes < 1:
        return "<1m"
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _seconds(attempt: Attempt) -> int:
    if attempt.finished_at is None:
        return 0
    elapsed = _moment(attempt.finished_at) - _moment(attempt.started_at)
    return max(0, int(elapsed.total_seconds()))


def _row(stage: StageName, attempts: Sequence[Attempt]) -> StageRow:
    usages = [attempt.usage for attempt in attempts if attempt.usage is not None]
    models: list[str] = []
    for usage in usages:
        models.extend(model.model for model in usage.models if model.model not in models)
    last = attempts[-1].provenance
    costs = [usage.cost_micro_usd for usage in usages if usage.cost_micro_usd is not None]
    return StageRow(
        stage=stage,
        attempts=len(attempts),
        models=tuple(models) if models else (last.requested_model,),
        effort=last.requested_effort,
        tokens=sum(usage.total_tokens for usage in usages) if usages else None,
        tokens_complete=len(usages) == len(attempts),
        cost_micro_usd=sum(costs) if costs else None,
        cost_complete=len(costs) == len(attempts),
        started_at=attempts[0].started_at,
        duration_seconds=sum(_seconds(attempt) for attempt in attempts),
    )


def stage_rows(attempts: Sequence[Attempt]) -> tuple[StageRow, ...]:
    """One row per stage that has an attempt, in stage order."""
    return tuple(
        _row(stage, of_stage)
        for stage in STAGE_ORDER
        if (of_stage := [attempt for attempt in attempts if attempt.stage == stage])
    )


def _line(cells: Sequence[str], widths: Sequence[int]) -> str:
    return (
        "| "
        + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True))
        + " |"
    )


def table_lines(rows: Sequence[StageRow]) -> list[str]:
    """The header, the separator and one line per row, padded to the column widths."""
    body = [row.cells() for row in rows]
    widths = [max(len(cells[column]) for cells in (HEADER, *body)) for column in range(len(HEADER))]
    return [
        _line(HEADER, widths),
        _line(["-" * width for width in widths], widths),
        *(_line(cells, widths) for cells in body),
    ]


def stages_section(attempts: Sequence[Attempt], newline: bytes) -> bytes:
    """The bytes inserted after an item: an empty line, the heading, an empty line, the table.

    Every line ends with ``newline``. Raises :class:`StageTableError` when the
    target has no attempt or its records cannot be rendered.
    """
    rows = stage_rows(attempts)
    if not rows:
        raise StageTableError("the target has no attempt to report")
    lines = ["", SECTION_HEADING, "", *table_lines(rows)]
    return b"".join(line.encode("utf-8") + newline for line in lines)

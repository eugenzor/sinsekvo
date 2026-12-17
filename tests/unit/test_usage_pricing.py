"""Pricing a usage and collecting it for a closing attempt."""

from pathlib import Path

import pytest

from sinsekvo.agents.usage import ModelTokens, WorkerUsage
from sinsekvo.config import PriceRates, SinsekvoConfig, resolve_config
from sinsekvo.execution.usage import collect_usage, cost_micro_usd, recorded_usage
from tests.fixtures.transcripts import Call, write_calls

OPUS = "claude-opus-5-5"
SONNET = "claude-sonnet-5-5"
RATES = PriceRates(input=10, output=50, cache_write=12.5, cache_read=1)


def test_known_answer_of_the_specification() -> None:
    tokens = ModelTokens(OPUS, 1_000_000, 200_000, 400_000, 3_000_000)

    assert cost_micro_usd([tokens], {OPUS: RATES}) == 28_000_000


def test_a_model_without_rates_leaves_the_cost_unknown() -> None:
    models = [ModelTokens(OPUS, 1, 1, 1, 1), ModelTokens(SONNET, 1, 1, 1, 1)]

    assert cost_micro_usd(models, {OPUS: RATES}) is None


def test_empty_pricing_leaves_every_cost_unknown() -> None:
    assert cost_micro_usd([ModelTokens(OPUS, 1, 1, 1, 1)], {}) is None


def test_the_model_is_matched_exactly() -> None:
    assert cost_micro_usd([ModelTokens(f"{OPUS}-20260101", 1, 1, 1, 1)], {OPUS: RATES}) is None


@pytest.mark.parametrize(
    ("tokens", "rate", "expected"),
    [
        (1, 0.5, 1),  # 0.5 rounds half up
        (1, 0.49, 0),
        (3, 0.1, 0),  # 0.3, decimal, not 0.30000000000000004
        (5, 0.1, 1),  # 0.5
        (7, 0.3, 2),  # 2.1
    ],
)
def test_rounding_is_decimal_and_half_up(tokens: int, rate: float, expected: int) -> None:
    rates = PriceRates(input=rate, output=0, cache_write=0, cache_read=0)

    assert cost_micro_usd([ModelTokens(OPUS, tokens, 0, 0, 0)], {OPUS: rates}) == expected


def test_two_models_are_summed() -> None:
    sonnet = PriceRates(input=3, output=15, cache_write=3.75, cache_read=0.3)
    models = [ModelTokens(OPUS, 1000, 0, 0, 0), ModelTokens(SONNET, 0, 1000, 0, 1000)]

    assert cost_micro_usd(models, {OPUS: RATES, SONNET: sonnet}) == 10_000 + 15_000 + 300


def test_recorded_usage_keeps_counts_and_order() -> None:
    usage = WorkerUsage(
        "claude-code-transcript",
        ("a", "b"),
        3,
        (ModelTokens(SONNET, 1, 2, 3, 4), ModelTokens(OPUS, 5, 6, 7, 8)),
    )

    record = recorded_usage(usage, {})

    assert record.worker_ids == ["a", "b"]
    assert record.calls == 3
    assert [model.model for model in record.models] == [SONNET, OPUS]
    assert record.models[1].cache_read_tokens == 8
    assert record.total_tokens == 36
    assert record.cost_micro_usd is None


def _config(provider: str = "claude-code", pricing: bool = True) -> SinsekvoConfig:
    data: dict[str, object] = {"agent": {"provider": provider}}
    if pricing:
        data["pricing"] = {OPUS: {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1}}
    return resolve_config(data, source="test").config


def test_collect_prices_a_readable_transcript(tmp_path: Path) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1_000_000, 200_000, 400_000, 3_000_000)])
    notices: list[str] = []

    usage = collect_usage(_config(), tmp_path, ["a1b2c3"], notices.append)

    assert usage is not None
    assert usage.cost_micro_usd == 28_000_000
    assert notices == []


def test_collect_without_a_worker_reads_and_reports_nothing() -> None:
    notices: list[str] = []

    assert collect_usage(_config(), None, [], notices.append) is None
    assert notices == []


@pytest.mark.parametrize(
    ("provider", "worker", "written"),
    [
        ("claude-code", "../../etc", False),
        ("claude-code", "missing", False),
        ("codex", "a1b2c3", True),
    ],
)
def test_collect_reports_an_unknown_usage_once(
    tmp_path: Path, provider: str, worker: str, written: bool
) -> None:
    if written:
        write_calls(tmp_path, worker, [Call("m1", OPUS, 1, 1, 1, 1)])
    config = _config(provider) if provider == "claude-code" else _codex_config()
    notices: list[str] = []

    assert collect_usage(config, tmp_path, [worker], notices.append) is None
    assert len(notices) == 1
    assert notices[0].startswith("usage unknown: ")


def _codex_config() -> SinsekvoConfig:
    stages = ("explore", "propose", "apply", "verify", "archive")
    return resolve_config(
        {
            "agent": {"provider": "codex"},
            "codex": {"models": {stage: {"model": "gpt", "effort": "high"} for stage in stages}},
        },
        source="test",
    ).config

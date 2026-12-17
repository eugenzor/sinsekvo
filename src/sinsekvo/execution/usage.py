"""The usage of a closing attempt: asked of the provider's adapter, priced, never blocking.

Usage collection is a containment boundary: whatever goes wrong inside it
(a rejected identifier, a missing or unreadable transcript, unexpected
content, a host without usage) yields no usage and one diagnostic, and the
transition proceeds exactly as it would have without a worker identifier.
The price is computed once, here, and stored with the attempt; nothing
recomputes it later.
"""

from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sinsekvo.agents.adapters import ADAPTERS
from sinsekvo.agents.usage import ModelTokens, WorkerUsage
from sinsekvo.config import PriceRates, SinsekvoConfig
from sinsekvo.persistence.state import ModelUsage, Usage

Notify = Callable[[str], None]


def _rate(value: float) -> Decimal:
    # The decimal text of the configured number, so 12.5 is exactly 12.5.
    return Decimal(repr(value))


def cost_micro_usd(models: Sequence[ModelTokens], pricing: Mapping[str, PriceRates]) -> int | None:
    """The price of ``models`` in millionths of a US dollar; ``None`` if a model has no rates.

    A rate is in US dollars per million tokens, so tokens times rate is the
    price in millionths of a dollar. The sum is rounded half up once.
    """
    total = Decimal(0)
    for tokens in models:
        rates = pricing.get(tokens.model)
        if rates is None:
            return None
        total += (
            tokens.input_tokens * _rate(rates.input)
            + tokens.output_tokens * _rate(rates.output)
            + tokens.cache_write_tokens * _rate(rates.cache_write)
            + tokens.cache_read_tokens * _rate(rates.cache_read)
        )
    return int(total.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def recorded_usage(usage: WorkerUsage, pricing: Mapping[str, PriceRates]) -> Usage:
    """The ``usage`` record of an attempt, priced with ``pricing``."""
    return Usage(
        source="claude-code-transcript",
        worker_ids=list(usage.worker_ids),
        calls=usage.calls,
        models=[
            ModelUsage(
                model=tokens.model,
                input_tokens=tokens.input_tokens,
                output_tokens=tokens.output_tokens,
                cache_write_tokens=tokens.cache_write_tokens,
                cache_read_tokens=tokens.cache_read_tokens,
            )
            for tokens in usage.models
        ],
        cost_micro_usd=cost_micro_usd(usage.models, pricing),
    )


def collect_usage(
    config: SinsekvoConfig,
    home: Path | None,
    worker_ids: Sequence[str],
    notify: Notify,
) -> Usage | None:
    """The usage of the named workers, or ``None`` with one diagnostic through ``notify``.

    Without a worker identifier nothing is read and nothing is reported.
    """
    if not worker_ids:
        return None
    if home is None:
        notify("usage unknown: the home directory is not known; the attempt is recorded without it")
        return None
    reading = ADAPTERS[config.agent.provider].worker_usage(home, worker_ids)
    if reading.usage is None:
        notify(f"usage unknown: {reading.problem}; the attempt is recorded without it")
        return None
    if reading.usage.source != "claude-code-transcript":
        notify(f"usage unknown: unsupported usage source `{reading.usage.source}`")
        return None
    return recorded_usage(reading.usage, config.pricing)

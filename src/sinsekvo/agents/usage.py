"""The token use of the workers of one attempt, as an adapter reports it.

An adapter answers "the usage of these workers" with a :class:`UsageReading`:
either the summed usage or the reason it is unknown. The reading carries only
counts, model names and the worker identifiers it was asked about; nothing
else a host records ever leaves the adapter.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelTokens:
    """The four token counts of the calls of one model."""

    model: str
    input_tokens: int
    output_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int

    def plus(self, other: "ModelTokens") -> "ModelTokens":
        return ModelTokens(
            self.model,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
        )


@dataclass(frozen=True)
class WorkerUsage:
    """The summed usage of one or more workers; models in the order of their first call."""

    source: str
    worker_ids: tuple[str, ...]
    calls: int
    models: tuple[ModelTokens, ...]


@dataclass(frozen=True)
class UsageReading:
    """A usage, or the reason it is unknown. Exactly one of the two is set."""

    usage: WorkerUsage | None
    problem: str | None

    @classmethod
    def unknown(cls, problem: str) -> "UsageReading":
        return cls(None, problem)


def combine(source: str, readings: list[tuple[str, int, list[ModelTokens]]]) -> WorkerUsage:
    """Sum the calls and per-model counts of several workers: (worker, calls, models)."""
    calls = 0
    models: dict[str, ModelTokens] = {}
    for _, worker_calls, worker_models in readings:
        calls += worker_calls
        for tokens in worker_models:
            known = models.get(tokens.model)
            models[tokens.model] = tokens if known is None else known.plus(tokens)
    return WorkerUsage(
        source=source,
        worker_ids=tuple(worker for worker, _, _ in readings),
        calls=calls,
        models=tuple(models.values()),
    )

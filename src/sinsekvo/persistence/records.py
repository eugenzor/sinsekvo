"""The common base of the runtime JSON records and how their errors are described."""

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic.alias_generators import to_camel


class RuntimeRecord(BaseModel):
    """A strict, camelCase JSON record whose members are written in declaration order."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
    )


def describe_validation_error(error: ValidationError) -> str:
    """Each problem as ``<member path>: <message>``, unknown members named as such."""
    problems = []
    for detail in error.errors():
        member = ".".join(str(part) for part in detail["loc"])
        message = "unknown member" if detail["type"] == "extra_forbidden" else detail["msg"]
        problems.append(f"{member}: {message}" if member else str(message))
    return "; ".join(problems)

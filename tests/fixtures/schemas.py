"""The JSON Schema documents of the files Sinsekvo persists, derived from their models.

Each document under ``src/sinsekvo/resources/schemas/`` is the validation-mode
schema of the model that the command line reads that kind of file with.
``python -m tests.fixtures.schemas`` rewrites the documents; the tests compare
the bundled bytes with :func:`render`.
"""

import json
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from pydantic import TypeAdapter

from sinsekvo.config import SinsekvoConfig
from sinsekvo.installer.manifest import Manifest
from sinsekvo.persistence.events import Event
from sinsekvo.persistence.intents import IntentRecord
from sinsekvo.persistence.lock import LockRecord
from sinsekvo.persistence.state import PlanState
from sinsekvo.plans.metadata import PlanMetadata
from sinsekvo.verification.evidence import Evidence

SCHEMAS_DIR: Final = Path(__file__).parents[2] / "src" / "sinsekvo" / "resources" / "schemas"
DIALECT: Final = "https://json-schema.org/draft/2020-12/schema"

# The kind of persisted file, the model that validates it, and the title of its schema.
KINDS: Final[Mapping[str, tuple[Any, str]]] = {
    "config": (SinsekvoConfig, "sinsekvo/config.yaml after defaults are applied"),
    "installation": (Manifest, "sinsekvo/.installation.json"),
    "metadata": (PlanMetadata, "sinsekvo/plans/<plan-id>/metadata.json"),
    "state": (PlanState, "sinsekvo/.runtime/<plan-id>/state.json"),
    "event": (Event, "One line of sinsekvo/.runtime/<plan-id>/events.jsonl"),
    "intent": (IntentRecord, "sinsekvo/.runtime/<plan-id>/intents/<name>.json"),
    "lock": (LockRecord, "sinsekvo/.runtime/repository.lock"),
    "evidence": (Evidence, "sinsekvo/.runtime/<plan-id>/evidence/<name>.json"),
}


def file_name(kind: str) -> str:
    return f"{kind}.schema.json"


def schema_of(model: Any, title: str) -> dict[str, Any]:
    """The model's validation schema with aliases, naming its dialect and title."""
    schema = TypeAdapter(model).json_schema(mode="validation", by_alias=True)
    schema.pop("title", None)
    return {"$schema": DIALECT, "title": title, **schema}


def render(model: Any, title: str) -> bytes:
    """Sorted keys, two-space indentation and a final newline."""
    text = json.dumps(schema_of(model, title), indent=2, sort_keys=True, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def rendered() -> dict[str, bytes]:
    """Every schema document by file name."""
    return {file_name(kind): render(model, title) for kind, (model, title) in KINDS.items()}


def members(schema: Mapping[str, Any]) -> dict[str, tuple[list[str], list[str]]]:
    """The members and required members of the document and of each definition.

    Pydantic releases render the same model with different keywords (``enum``
    beside ``const``, ``propertyNames``); the members do not depend on that.
    """
    objects = {"": schema, **{f"$defs/{n}": d for n, d in schema.get("$defs", {}).items()}}
    return {
        name: (sorted(node.get("properties", {})), sorted(node.get("required", [])))
        for name, node in objects.items()
    }


def locked_version(package: str, lock: Path = SCHEMAS_DIR.parents[3] / "uv.lock") -> str:
    """The version of ``package`` that ``uv.lock`` pins."""
    packages = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    (version,) = [entry["version"] for entry in packages if entry["name"] == package]
    return str(version)


def write(directory: Path = SCHEMAS_DIR) -> None:
    """Replace the documents in ``directory`` with the current renderings."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in rendered().items():
        (directory / name).write_bytes(content)


if __name__ == "__main__":
    write()
    sys.stdout.write(f"wrote {len(KINDS)} schemas to {SCHEMAS_DIR}\n")

"""The bundled JSON Schemas of persisted files follow the models that validate those files."""

import json
from typing import Any

import pydantic
import pytest
from pydantic import BaseModel, create_model

from sinsekvo.persistence.lock import LockRecord
from sinsekvo.resources import read_resource_bytes
from tests.fixtures.schemas import (
    DIALECT,
    KINDS,
    SCHEMAS_DIR,
    file_name,
    locked_version,
    members,
    render,
    rendered,
)


def _document(kind: str) -> dict[str, Any]:
    document = json.loads(read_resource_bytes(f"schemas/{file_name(kind)}"))
    assert isinstance(document, dict)
    return document


def test_bundled_schemas_have_the_members_of_their_models() -> None:
    for kind, (model, title) in KINDS.items():
        rendered_members = members(json.loads(render(model, title)))
        assert members(_document(kind)) == rendered_members, kind


@pytest.mark.skipif(
    locked_version("pydantic") != pydantic.VERSION,
    reason="the documents are rendered with the locked Pydantic; other releases differ in keywords",
)
def test_every_bundled_schema_equals_its_rendering() -> None:
    for name, content in rendered().items():
        assert read_resource_bytes(f"schemas/{name}") == content, name


def test_directory_holds_exactly_the_listed_kinds() -> None:
    assert sorted(path.name for path in SCHEMAS_DIR.iterdir()) == sorted(
        file_name(kind) for kind in KINDS
    )
    assert set(KINDS) == {
        "config",
        "installation",
        "metadata",
        "state",
        "event",
        "intent",
        "lock",
        "evidence",
    }


def test_each_schema_names_its_dialect_and_title() -> None:
    for kind in KINDS:
        document = _document(kind)
        assert document["$schema"] == DIALECT, kind
        assert document["title"] == KINDS[kind][1], kind


def _required_version_member(schema: dict[str, Any]) -> str:
    return "schema_version" if "schema_version" in schema["properties"] else "schemaVersion"


# The documents whose current release reads more than one schema version.
READ_VERSIONS = {"state": [1, 2, 3], "evidence": [1, 2]}


def _versions(member: dict[str, Any]) -> list[int]:
    return [member["const"]] if "const" in member else sorted(member["enum"])


def test_each_schema_requires_its_version_member() -> None:
    for kind in KINDS:
        document = _document(kind)
        if kind == "evidence":
            definitions = document["$defs"]
            members = [definitions[ref["$ref"].rsplit("/", 1)[1]] for ref in document["anyOf"]]
            assert len(members) == 5
        else:
            members = [document]
        for schema in members:
            version = _required_version_member(schema)
            assert version in schema["required"], kind
            assert _versions(schema["properties"][version]) == READ_VERSIONS.get(kind, [1]), kind


def test_comparison_fails_for_a_model_with_an_added_member() -> None:
    model, title = KINDS["lock"]
    assert model is LockRecord
    extended: type[BaseModel] = create_model(
        "LockRecord", __base__=LockRecord, extra_member=(str, ...)
    )

    assert render(extended, title) != render(model, title)
    changed = members(json.loads(render(extended, title)))
    assert changed != members(_document("lock"))
    assert "extraMember" in changed[""][0]

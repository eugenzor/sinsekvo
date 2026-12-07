"""The digests of the released assets, by kind, name and version.

``released_assets.json`` records what was released under each version. An
asset whose bytes differ from the record of its version needs a new version
and a new entry; a recorded entry is never changed.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.resources import read_resource_bytes

RECORD = Path(__file__).with_name("released_assets.json")

Assets = dict[tuple[str, str, str], str]


def asset_digest(files: Mapping[str, bytes]) -> str:
    """One digest over the files of an asset: each path, its length and its bytes, by path."""
    stream = bytearray()
    for path in sorted(files):
        content = files[path]
        stream += path.encode("utf-8") + b"\0" + str(len(content)).encode("ascii") + b"\0" + content
    return sha256_digest(bytes(stream))


def current_assets(index: Mapping[str, Any] | None = None) -> Assets:
    """Kind, name and version of every bundled asset, mapped to the digest of its files."""
    listed = json.loads(read_resource_bytes("index.json")) if index is None else index
    assets: Assets = {}
    for skill in listed["skills"]:
        files = {
            file: read_resource_bytes(f"skills/{skill['name']}/{file}") for file in skill["files"]
        }
        assets["skill", skill["name"], skill["version"]] = asset_digest(files)
    for command in listed["commands"]:
        content = {"template": read_resource_bytes(command["template"])}
        assets["command", command["workflow"], command["version"]] = asset_digest(content)
    for agent in listed["agents"]:
        content = {"template": read_resource_bytes(agent["template"])}
        assets["agent", agent["name"], agent["version"]] = asset_digest(content)
    return assets


def recorded_assets(path: Path = RECORD) -> Assets:
    document = json.loads(path.read_text(encoding="utf-8"))
    return {
        (kind, name, version): digest
        for kind, names in document.items()
        for name, versions in names.items()
        for version, digest in versions.items()
    }


def release_problems(current: Assets, recorded: Assets) -> list[str]:
    """Every bundled asset is recorded under its version with exactly its digest."""
    problems = []
    for (kind, name, version), digest in sorted(current.items()):
        released = recorded.get((kind, name, version))
        if released is None:
            problems.append(
                f"{kind} `{name}` version {version} is not recorded; add its digest {digest}"
            )
        elif released != digest:
            problems.append(
                f"the content of {kind} `{name}` differs from what was released as version "
                f"{version}; raise its version in index.json and record the digest {digest}"
            )
    return problems


def as_document(assets: Assets) -> dict[str, dict[str, dict[str, str]]]:
    """The nested form of the record file: kind, name, version, digest."""
    document: dict[str, dict[str, dict[str, str]]] = {}
    for (kind, name, version), digest in sorted(assets.items()):
        document.setdefault(kind, {}).setdefault(name, {})[version] = digest
    return document

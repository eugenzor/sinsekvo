"""The installation manifest: canonical form, round trip and validation."""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.core.hashing import sha256_digest
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import IncompatibleEnvironmentError
from sinsekvo.installer.manifest import (
    Manifest,
    ManifestEntry,
    build_manifest,
    load_manifest,
    require_manifest,
    serialize_manifest,
)

DIGEST = sha256_digest(b"content")


def _entry(path: str, *, adapter: str = "claude-code", kind: Any = "agent") -> ManifestEntry:
    return ManifestEntry(
        adapter=adapter, kind=kind, name="sinsekvo-verify", version="1", path=path, digest=DIGEST
    )


def _manifest(*entries: ManifestEntry, adapters: tuple[str, ...] = ("claude-code",)) -> Manifest:
    return build_manifest(
        package_version="0.1.0", config_digest=DIGEST, adapters=adapters, assets=entries
    )


def _layout(tmp_path: Path) -> ProjectLayout:
    layout = ProjectLayout(tmp_path)
    layout.sinsekvo_dir.mkdir()
    return layout


def _store(layout: ProjectLayout, document: Any) -> None:
    layout.installation_manifest_path.write_text(json.dumps(document), encoding="utf-8")


def _document(**change: Any) -> dict[str, Any]:
    entry = _entry(".claude/agents/sinsekvo-verify.md")
    document = json.loads(serialize_manifest(_manifest(entry)))
    document.update(change)
    assert isinstance(document, dict)
    return document


def _rejected(layout: ProjectLayout) -> IncompatibleEnvironmentError:
    with pytest.raises(IncompatibleEnvironmentError) as caught:
        load_manifest(layout)
    assert caught.value.code == "assets.manifest_invalid"
    assert caught.value.exit_code == 4
    assert caught.value.remediation is not None
    assert "sinsekvo init" in caught.value.remediation
    return caught.value


def test_round_trip(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    manifest = _manifest(
        _entry(".claude/agents/sinsekvo-verify.md"),
        _entry(".agents/skills/sinsekvo-apply/SKILL.md", adapter="codex", kind="skill"),
        adapters=("codex", "claude-code"),
    )
    data = serialize_manifest(manifest)
    layout.installation_manifest_path.write_bytes(data)

    stored = load_manifest(layout)

    assert stored is not None
    assert stored.data == data
    assert stored.manifest == manifest


def test_members_and_entries_have_a_fixed_order() -> None:
    first = _entry(".claude/agents/b.md")
    second = _entry(".claude/agents/a.md")
    manifest = Manifest(
        schema_version=1,
        package_version="0.1.0",
        config_digest=DIGEST,
        adapters=["codex", "claude-code"],
        assets=[first, second],
    )

    document = json.loads(serialize_manifest(manifest))

    assert list(document) == [
        "schemaVersion",
        "packageVersion",
        "configDigest",
        "adapters",
        "assets",
    ]
    assert document["adapters"] == ["claude-code", "codex"]
    assert [entry["path"] for entry in document["assets"]] == [
        ".claude/agents/a.md",
        ".claude/agents/b.md",
    ]
    assert list(document["assets"][0]) == [
        "adapter",
        "kind",
        "name",
        "version",
        "path",
        "digest",
    ]


def test_equal_input_gives_identical_bytes() -> None:
    entries = [_entry(".claude/agents/a.md"), _entry(".claude/agents/b.md")]

    first = serialize_manifest(_manifest(*entries))
    second = serialize_manifest(_manifest(*reversed(entries)))

    assert first == second
    assert first.endswith(b"}\n")
    assert b"At" not in first  # no timestamp member


def test_absent_manifest(tmp_path: Path) -> None:
    layout = _layout(tmp_path)

    assert load_manifest(layout) is None
    with pytest.raises(IncompatibleEnvironmentError) as caught:
        require_manifest(layout)
    assert caught.value.code == "assets.manifest_missing"
    assert caught.value.remediation is not None
    assert "sinsekvo init" in caught.value.remediation


def test_not_json(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.installation_manifest_path.write_text("{not json", encoding="utf-8")

    _rejected(layout)


@pytest.mark.parametrize("document", [[], 3, "text"])
def test_not_an_object(tmp_path: Path, document: Any) -> None:
    layout = _layout(tmp_path)
    _store(layout, document)

    _rejected(layout)


def test_unsupported_schema_version(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _store(layout, _document(schemaVersion=2))

    assert "schemaVersion 2" in _rejected(layout).message


@pytest.mark.parametrize(
    "change",
    [
        {"assets": [{"adapter": "claude-code"}]},
        {"configDigest": "md5:abc"},
        {"extra": 1},
        {"adapters": "claude-code"},
    ],
)
def test_schema_violations(tmp_path: Path, change: dict[str, Any]) -> None:
    layout = _layout(tmp_path)
    _store(layout, _document(**change))

    _rejected(layout)


def test_unknown_adapter(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _store(layout, _document(adapters=["cursor"]))

    assert "cursor" in _rejected(layout).message


def test_unknown_adapter_of_an_entry(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    document = _document()
    document["assets"][0]["adapter"] = "cursor"
    _store(layout, document)

    assert "cursor" in _rejected(layout).message


def test_adapter_listed_twice(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _store(layout, _document(adapters=["claude-code", "claude-code"]))

    _rejected(layout)


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("src/app.py", "agent"),
        ("../outside", "agent"),
        ("/etc/passwd", "agent"),
        (".claude/agents", "agent"),
        (".claude/agents/../../src/app.py", "agent"),
        (".claude/skills/x/SKILL.md", "agent"),
        (".claude/agents/x.md", "skill"),
        (".codex/agents/x.toml", "agent"),
        (".claude/commands/other/x.md", "command"),
        (".claude/agents/./sinsekvo-verify.md", "agent"),
        (".claude/agents//sinsekvo-verify.md", "agent"),
        (".claude/agents/sinsekvo-verify.md/", "agent"),
    ],
)
def test_path_outside_the_managed_directories(tmp_path: Path, path: str, kind: str) -> None:
    layout = _layout(tmp_path)
    document = _document()
    document["assets"][0].update(path=path, kind=kind)
    _store(layout, document)

    _rejected(layout)


def test_path_recorded_twice(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    document = _document()
    document["assets"].append(dict(document["assets"][0]))
    _store(layout, document)

    assert "twice" in _rejected(layout).message


def test_symbolic_link_is_not_a_manifest(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    target = tmp_path / "elsewhere.json"
    target.write_bytes(serialize_manifest(_manifest()))
    layout.installation_manifest_path.symlink_to(target)

    _rejected(layout)

"""The installation manifest ``sinsekvo/.installation.json``.

It records which files in the repository Sinsekvo owns: per file its
adapter, kind, name, version, path and SHA-256 digest, together with the
package version, the configuration digest the definitions were rendered from
and the selected adapters. It holds no timestamp, and members and entries are
written in one fixed order, so its bytes change only when something it
records changes. A manifest is validated before anything is done on its
account: every path must lie below a directory its adapter manages.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from sinsekvo.agents.adapters import ADAPTERS
from sinsekvo.core.fields import Sha256Value
from sinsekvo.core.paths import ProjectLayout
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.installer.bundle import (
    AssetKind,
    AssetName,
    AssetVersion,
    canonical_relative_path,
)
from sinsekvo.persistence.records import RuntimeRecord, describe_validation_error

MANIFEST_SCHEMA_VERSION: Literal[1] = 1
MANIFEST_INVALID = "assets.manifest_invalid"
MANIFEST_MISSING = "assets.manifest_missing"
MANIFEST_REMEDIATION = (
    "restore sinsekvo/.installation.json from version control, or remove it and run "
    "`sinsekvo init`, which installs the assets again"
)


class ManifestEntry(RuntimeRecord):
    """One managed file."""

    adapter: str
    kind: AssetKind
    name: AssetName
    version: AssetVersion
    path: str
    digest: Sha256Value


class Manifest(RuntimeRecord):
    """The content of ``sinsekvo/.installation.json``."""

    schema_version: Literal[1]
    package_version: str
    config_digest: Sha256Value
    adapters: list[str]
    assets: list[ManifestEntry]


@dataclass(frozen=True)
class StoredManifest:
    """A validated manifest and the exact bytes it was read from."""

    manifest: Manifest
    data: bytes


def build_manifest(
    *,
    package_version: str,
    config_digest: str,
    adapters: Iterable[str],
    assets: Iterable[ManifestEntry],
) -> Manifest:
    """A manifest in canonical order: adapters by name, entries by path."""
    return Manifest(
        schema_version=MANIFEST_SCHEMA_VERSION,
        package_version=package_version,
        config_digest=config_digest,
        adapters=sorted(adapters),
        assets=sorted(assets, key=lambda entry: entry.path),
    )


def serialize_manifest(manifest: Manifest) -> bytes:
    """The canonical bytes of ``manifest``; equal manifests give equal bytes."""
    canonical = build_manifest(
        package_version=manifest.package_version,
        config_digest=manifest.config_digest,
        adapters=manifest.adapters,
        assets=manifest.assets,
    )
    document = canonical.model_dump(mode="json", by_alias=True)
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def _invalid(layout: ProjectLayout, problem: str) -> IncompatibleEnvironmentError:
    path = layout.relative(layout.installation_manifest_path)
    return IncompatibleEnvironmentError(
        f"the installation manifest {path} is invalid: {problem}",
        code=MANIFEST_INVALID,
        remediation=MANIFEST_REMEDIATION,
    )


def _check_adapter(layout: ProjectLayout, adapter: str) -> None:
    if adapter not in ADAPTERS:
        raise _invalid(layout, f"it names the unknown adapter {adapter!r}")


def _check_entries(layout: ProjectLayout, manifest: Manifest) -> None:
    if len(set(manifest.adapters)) != len(manifest.adapters):
        raise _invalid(layout, "it lists an adapter twice")
    for adapter in manifest.adapters:
        _check_adapter(layout, adapter)
    seen: set[str] = set()
    for entry in manifest.assets:
        _check_adapter(layout, entry.adapter)
        try:
            canonical_relative_path(entry.path)
        except InvalidInputError as error:
            raise _invalid(layout, error.message) from error
        if not ADAPTERS[entry.adapter].manages(entry.kind, entry.path):
            raise _invalid(
                layout,
                f"the {entry.kind} path {entry.path!r} is not inside a directory the "
                f"{entry.adapter} adapter manages",
            )
        if entry.path in seen:
            raise _invalid(layout, f"it records the path {entry.path!r} twice")
        seen.add(entry.path)


def load_manifest(layout: ProjectLayout) -> StoredManifest | None:
    """The validated manifest, ``None`` if there is none, or ``assets.manifest_invalid``."""
    path = layout.installation_manifest_path
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        raise _invalid(layout, "it is not a regular file")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise _invalid(layout, f"it cannot be read: {error}") from error
    try:
        version = json.loads(data).get("schemaVersion")
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError) as error:
        raise _invalid(layout, "it is not a JSON object") from error
    if version != MANIFEST_SCHEMA_VERSION:
        raise _invalid(
            layout,
            f"schemaVersion {version!r} is not supported; this release reads "
            f"{MANIFEST_SCHEMA_VERSION}",
        )
    try:
        manifest = Manifest.model_validate_json(data)
    except ValidationError as error:
        raise _invalid(layout, describe_validation_error(error)) from error
    _check_entries(layout, manifest)
    return StoredManifest(manifest, data)


def require_manifest(layout: ProjectLayout) -> StoredManifest:
    """The validated manifest; ``assets.manifest_missing`` if the repository has none."""
    stored = load_manifest(layout)
    if stored is None:
        raise IncompatibleEnvironmentError(
            f"{layout.relative(layout.installation_manifest_path)} does not exist, so no "
            "managed asset is installed",
            code=MANIFEST_MISSING,
            remediation="run `sinsekvo init`, which installs the assets and writes the manifest",
        )
    return stored

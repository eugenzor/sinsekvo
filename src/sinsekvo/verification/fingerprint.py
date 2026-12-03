"""The fingerprint of the inputs a verification judged, version 1.

    u64(n)    = n as 8 bytes, unsigned, big-endian
    entry     = u64(len(path)) + path + kind + u64(len(content)) + content
    part(tag) = sha256(b"sinsekvo fingerprint v1 " + tag + b"\\n" + u64(count)
                       + entries sorted by path bytes)
    kind      = b"f" regular file, b"x" executable file, b"l" symbolic link
                (content: its target), b"m" listed but missing, b"s" anything
                else, such as a submodule directory (no content)

``source`` covers the files Git tracks or would add, outside ``sinsekvo/``
and the OpenSpec root. ``change`` covers every file of a change directory,
keyed by its path inside it, so moving the directory unchanged into the
archive keeps the part. ``specs`` maps each file under the base
specification directory to its own digest, so a comparison can tell which
capability changed. Changing any of this needs a new version number.
"""

import os
import stat
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Final, Literal

from sinsekvo.core.fields import Sha256Value
from sinsekvo.core.hashing import sha256_digest
from sinsekvo.execution.worktree import listed_files
from sinsekvo.persistence.records import RuntimeRecord

FINGERPRINT_VERSION: Final = 1
SINSEKVO_PREFIX = "sinsekvo/"
SOURCE_PART = "source"
CHANGE_PART = "change"
SPECS_PART = "specs"

_HEADER = b"sinsekvo fingerprint v1 "
_LINK_PREFIX = b"link:"

Entry = tuple[bytes, bytes, bytes]


class Fingerprint(RuntimeRecord):
    """The three parts of a fingerprint, as stored in state and evidence."""

    version: Literal[1]
    source: Sha256Value
    change: Sha256Value | None
    specs: dict[str, Sha256Value]


def _u64(number: int) -> bytes:
    return number.to_bytes(8, "big")


def _describe(path: Path) -> tuple[bytes, bytes]:
    """The kind and content of the entry at ``path``, without following a final link."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return b"m", b""
    if stat.S_ISLNK(info.st_mode):
        return b"l", os.fsencode(path.readlink())
    if stat.S_ISREG(info.st_mode):
        kind = b"x" if info.st_mode & stat.S_IXUSR else b"f"
        return kind, path.read_bytes()
    return b"s", b""


def _part(tag: bytes, entries: Iterable[Entry]) -> str:
    ordered = sorted(entries)
    stream = bytearray(_HEADER + tag + b"\n" + _u64(len(ordered)))
    for path, kind, content in ordered:
        stream += _u64(len(path)) + path + kind + _u64(len(content)) + content
    return sha256_digest(bytes(stream))


def _files_below(directory: Path) -> Iterator[tuple[str, Path]]:
    """Every file and link below ``directory`` with its POSIX path relative to it."""
    for current, directories, files in os.walk(directory):
        base = Path(current)
        linked = [name for name in directories if (base / name).is_symlink()]
        for name in sorted(files + linked):
            path = base / name
            yield path.relative_to(directory).as_posix(), path


def source_part(root: Path, openspec_dir: Path) -> str:
    """The digest of the source files: Git's listing outside ``sinsekvo/`` and the OpenSpec root."""
    openspec_prefix = openspec_dir.relative_to(root).as_posix() + "/"
    entries = []
    for relative in listed_files(root):
        if relative.startswith((SINSEKVO_PREFIX, openspec_prefix)):
            continue
        kind, content = _describe(root / relative)
        entries.append((os.fsencode(relative), kind, content))
    return _part(SOURCE_PART.encode(), entries)


def change_part(change_dir: Path) -> str:
    """The digest of every file of a change directory, keyed by its path inside it."""
    entries = []
    for relative, path in _files_below(change_dir):
        kind, content = _describe(path)
        entries.append((os.fsencode(relative), kind, content))
    return _part(CHANGE_PART.encode(), entries)


def specs_part(specs_dir: Path) -> dict[str, str]:
    """Each file under the base specification directory mapped to the digest of its content."""
    digests: dict[str, str] = {}
    if not specs_dir.is_dir():
        return digests
    for relative, path in _files_below(specs_dir):
        kind, content = _describe(path)
        digests[relative] = sha256_digest(_LINK_PREFIX + content if kind == b"l" else content)
    return digests


def compute_fingerprint(root: Path, openspec_dir: Path, change_dir: Path | None) -> Fingerprint:
    """The fingerprint of the repository now; ``change_dir`` is ``None`` for the final stage."""
    return Fingerprint(
        version=FINGERPRINT_VERSION,
        source=source_part(root, openspec_dir),
        change=None if change_dir is None else change_part(change_dir),
        specs=specs_part(openspec_dir / "specs"),
    )


def changed_specs(verified: Mapping[str, str], current: Mapping[str, str]) -> list[str]:
    """Paths under the specification directory whose entry was added, removed or changed."""
    return sorted(
        path for path in verified.keys() | current.keys() if verified.get(path) != current.get(path)
    )


def differing_parts(verified: Fingerprint, current: Fingerprint) -> list[str]:
    """The parts that differ: ``source``, ``change`` and ``specs/<path>`` per changed file."""
    differences = [
        part
        for part in (SOURCE_PART, CHANGE_PART)
        if getattr(verified, part) != getattr(current, part)
    ]
    differences += [f"{SPECS_PART}/{path}" for path in changed_specs(verified.specs, current.specs)]
    return differences

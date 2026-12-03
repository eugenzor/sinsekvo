"""Atomic file replacement."""

import contextlib
import os
import tempfile
from pathlib import Path

_NEW_FILE_MODE = 0o666


def _current_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


def _sync_directory(directory: Path) -> None:
    # Directory handles cannot be opened for syncing on every platform; the
    # replacement itself is already atomic, so this is best effort.
    with contextlib.suppress(OSError):
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _write_temporary(directory: Path, name: str, data: bytes, mode: int) -> Path:
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=directory)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def create_exclusive_bytes(path: Path, data: bytes) -> None:
    """Create ``path`` with ``data`` only if it does not exist yet.

    The complete content is written to a temporary file first and then
    hard-linked to ``path``, so the file never exists half-written and two
    concurrent creations cannot both succeed. ``FileExistsError`` means the
    path was already taken; nothing is changed then.
    """
    directory = path.parent
    temporary = _write_temporary(directory, path.name, data, _NEW_FILE_MODE & ~_current_umask())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    _sync_directory(directory)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` so readers see old or new content, never a mix.

    The content is written to a temporary file in the same directory, flushed
    to disk and renamed over the target. An existing file keeps its mode. On
    failure the temporary file is removed and the target is left untouched.
    """
    directory = path.parent
    mode = path.stat().st_mode & 0o777 if path.exists() else _NEW_FILE_MODE & ~_current_umask()
    temporary = _write_temporary(directory, path.name, data, mode)
    try:
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _sync_directory(directory)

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


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` so readers see old or new content, never a mix.

    The content is written to a temporary file in the same directory, flushed
    to disk and renamed over the target. An existing file keeps its mode. On
    failure the temporary file is removed and the target is left untouched.
    """
    directory = path.parent
    mode = path.stat().st_mode & 0o777 if path.exists() else _NEW_FILE_MODE & ~_current_umask()
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=directory
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _sync_directory(directory)

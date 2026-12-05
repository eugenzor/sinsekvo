"""Snapshots of every file under a directory, with content and modification time."""

import os
from pathlib import Path

Snapshot = dict[str, tuple[bytes | str, int]]


def tree_snapshot(root: Path) -> Snapshot:
    """Map each entry below ``root`` to its bytes (or link target) and ``st_mtime_ns``."""
    snapshot: Snapshot = {}
    for current, directories, files in os.walk(root):
        base = Path(current)
        for name in sorted(directories + files):
            path = base / name
            info = path.lstat()
            key = path.relative_to(root).as_posix()
            if path.is_symlink():
                snapshot[key] = (f"<link:{path.readlink()}>", info.st_mtime_ns)
            elif path.is_dir():
                snapshot[key] = ("<dir>", info.st_mtime_ns)
            else:
                snapshot[key] = (path.read_bytes(), info.st_mtime_ns)
    return snapshot


def content_snapshot(root: Path) -> dict[str, bytes | str]:
    """Each entry below ``root`` with its bytes or link target; times are left out."""
    return {key: value for key, (value, _) in tree_snapshot(root).items()}
